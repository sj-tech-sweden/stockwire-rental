import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const m = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))

vi.mock('../../src/boot/axios', () => ({
  api: { get: (...a) => m.get(...a), post: (...a) => m.post(...a), put: vi.fn(), delete: vi.fn() },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => true,
  newChangeId: () => 'change-1',
  changeHeaders: id => ({ 'X-Change-Id': id }),
  queueMutation: vi.fn(async () => {}),
  listQueuedMutations: vi.fn(async () => []),
  cacheSnapshot: vi.fn(async () => {}),
  readSnapshot: vi.fn(async () => null),
}))

import { useInventoryStore } from '../../src/stores/inventory'
import { useJobsStore } from '../../src/stores/jobs'

const urls = () => m.get.mock.calls.map(([url, config]) => [url, config?.params || {}])
const flush = () => new Promise(resolve => setTimeout(resolve, 0))

beforeEach(() => {
  setActivePinia(createPinia())
  m.get.mockReset()
  m.post.mockReset()
})

describe('fast scan refresh', () => {
  it('returns the scan result without waiting for the refresh', async () => {
    m.post.mockResolvedValue({ data: { success: true, device_id: 4, job_id: 9, affected_device_ids: [4, 5] } })
    m.get.mockImplementation(() => new Promise(() => {}))
    const store = useInventoryStore()

    const result = await store.processScan({ scan_code: 'C-1', action: 'job_out', job_code: 'J' })

    expect(result.affected_device_ids).toEqual([4, 5])
  })

  it('refreshes only the devices the scan touched, not every product and device', async () => {
    m.post.mockResolvedValue({ data: { success: true, device_id: 4, job_id: 9, affected_device_ids: [4, 5] } })
    m.get.mockImplementation(async (url) => {
      if (url === '/api/v1/inventory/devices') return { data: { items: [{ id: 4, status: 'in_use' }, { id: 5, status: 'in_use' }] } }
      return { data: [] }
    })
    const store = useInventoryStore()
    store.devices = [{ id: 4, status: 'available' }, { id: 5, status: 'available' }, { id: 6, status: 'available' }]

    await store.processScan({ scan_code: 'C-1', action: 'job_out', job_code: 'J' })
    await flush()

    expect(urls()).toContainEqual(['/api/v1/inventory/devices', { ids: '4,5', limit: 2 }])
    expect(urls().map(([url]) => url)).not.toContain('/api/v1/inventory/products')
    expect(store.devices.map(d => d.status)).toEqual(['in_use', 'in_use', 'available'])
  })

  it('a lookup reloads nothing but the log', async () => {
    m.post.mockResolvedValue({ data: { success: true, device_id: 4 } })
    m.get.mockResolvedValue({ data: [] })
    const store = useInventoryStore()

    await store.processScan({ scan_code: 'D-1', action: 'lookup' })
    await flush()

    expect(urls().map(([url]) => url)).toEqual(['/api/v1/inventory/audit'])
  })

  it('fetches only audit rows newer than the ones already loaded', async () => {
    const store = useInventoryStore()
    store.auditLogs = [{ id: 10 }, { id: 9 }]
    m.get.mockResolvedValue({ data: [{ id: 12 }, { id: 11 }] })

    await store.fetchNewAuditLogs(100)

    expect(urls()).toEqual([['/api/v1/inventory/audit', { limit: 100, after_id: 10 }]])
    expect(store.auditLogs.map(row => row.id)).toEqual([12, 11, 10, 9])
  })

  it('also refreshes the products of the changed devices, for their in-store counts', async () => {
    m.post.mockResolvedValue({ data: { success: true, device_id: 4, job_id: 9, affected_device_ids: [4] } })
    m.get.mockImplementation(async (url) => {
      if (url === '/api/v1/inventory/devices') return { data: { items: [{ id: 4, product_id: 7, status: 'in_use' }] } }
      if (url === '/api/v1/inventory/products') return { data: { items: [{ id: 7, in_store_devices: 0 }] } }
      return { data: [] }
    })
    const store = useInventoryStore()
    store.products = [{ id: 7, in_store_devices: 1 }, { id: 8, in_store_devices: 3 }]
    store.devices = [{ id: 4, product_id: 7, status: 'available' }]

    await store.processScan({ scan_code: 'D-1', action: 'job_out', job_code: 'J' })
    await flush()
    await flush()

    expect(urls()).toContainEqual(['/api/v1/inventory/products', { ids: '7', limit: 1 }])
    expect(store.products).toEqual([{ id: 7, in_store_devices: 0 }, { id: 8, in_store_devices: 3 }])
  })

  it('keeps each audit row once when refreshes overlap', async () => {
    const store = useInventoryStore()
    store.auditLogs = [{ id: 10 }]
    m.get.mockResolvedValue({ data: [{ id: 11 }] })

    await Promise.all([store.fetchNewAuditLogs(100), store.fetchNewAuditLogs(80)])

    expect(store.auditLogs.map(row => row.id)).toEqual([11, 10])
  })

  it('refreshes the checked-out list a page last asked for', async () => {
    const store = useInventoryStore()
    m.get.mockResolvedValue({ data: [] })
    await store.refreshCheckedOutDevices()
    expect(m.get).not.toHaveBeenCalled()

    await store.fetchCheckedOutDevices('JOB-1')
    await store.refreshCheckedOutDevices()

    expect(urls()).toEqual([
      ['/api/v1/inventory/checked-out-devices', { job_code: 'JOB-1' }],
      ['/api/v1/inventory/checked-out-devices', { job_code: 'JOB-1' }],
    ])
  })

  it('reloads one job\'s requirements and keeps the others', async () => {
    const jobs = useJobsStore()
    jobs.requirements = [{ id: 1, job_id: 9, quantity_picked: 0 }, { id: 2, job_id: 3, quantity_picked: 1 }]
    m.get.mockResolvedValue({ data: [{ id: 1, job_id: 9, quantity_picked: 2 }] })

    await jobs.fetchRequirementsForJob(9)

    expect(urls()).toEqual([['/api/v1/jobs/requirements', { job_id: 9 }]])
    expect(jobs.requirements).toEqual([{ id: 2, job_id: 3, quantity_picked: 1 }, { id: 1, job_id: 9, quantity_picked: 2 }])
  })
})

describe('targeted realtime refresh helpers', () => {
  it('adds new devices, replaces changed ones and drops deleted ones with their product counts', async () => {
    const store = useInventoryStore()
    store.products = [{ id: 7, total_devices: 2 }]
    store.devices = [{ id: 4, product_id: 7 }, { id: 5, product_id: 7, status: 'available' }]
    m.get.mockImplementation(async (url) => {
      if (url === '/api/v1/inventory/devices') return { data: { items: [{ id: 5, product_id: 7, status: 'maintenance' }, { id: 9, product_id: 7 }] } }
      if (url === '/api/v1/inventory/products') return { data: { items: [{ id: 7, total_devices: 2 }] } }
      return { data: [] }
    })

    await store.refreshDevicesAndProducts([4, 5, 9])

    expect(store.devices).toEqual([{ id: 5, product_id: 7, status: 'maintenance' }, { id: 9, product_id: 7 }])
    // The deleted device's product is refreshed too.
    expect(urls()).toContainEqual(['/api/v1/inventory/products', { ids: '7', limit: 1 }])
  })

  it('removes a deleted product and its devices', async () => {
    const store = useInventoryStore()
    store.products = [{ id: 7 }, { id: 8 }]
    store.devices = [{ id: 4, product_id: 7 }, { id: 5, product_id: 8 }]
    m.get.mockResolvedValue({ data: { items: [] } })

    await store.refreshProductsByIds([7])

    expect(store.products).toEqual([{ id: 8 }])
    expect(store.devices).toEqual([{ id: 5, product_id: 8 }])
  })

  it('updates, adds or removes one job', async () => {
    const jobs = useJobsStore()
    jobs.jobs = [{ id: 1, name: 'old' }, { id: 2, name: 'b' }]
    jobs.requirements = [{ id: 10, job_id: 2 }, { id: 11, job_id: 1 }]
    m.get.mockImplementation(async (url) => {
      if (url === '/api/v1/jobs/1') return { data: { id: 1, name: 'new' } }
      if (url === '/api/v1/jobs/3') return { data: { id: 3, name: 'c' } }
      throw Object.assign(new Error('nf'), { response: { status: 404 } })
    })

    await jobs.refreshJob(1)
    await jobs.refreshJob(3)
    await jobs.refreshJob(2)

    expect(jobs.jobs).toEqual([{ id: 1, name: 'new' }, { id: 3, name: 'c' }])
    expect(jobs.requirements).toEqual([{ id: 11, job_id: 1 }])
  })
})

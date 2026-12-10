import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const m = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  del: vi.fn(),
  online: { value: true },
  queue: [],
  snapshots: new Map(),
  cacheFails: { value: false },
}))

vi.mock('../../src/boot/axios', () => ({
  api: { get: (...a) => m.get(...a), post: (...a) => m.post(...a), put: vi.fn(), delete: (...a) => m.del(...a) },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => m.online.value,
  queueMutation: vi.fn(async (row) => { m.queue.push(row); return row }),
  listQueuedMutations: vi.fn(async () => m.queue),
  cacheSnapshot: vi.fn(async (key, value) => {
    if (m.cacheFails.value) throw new Error('QuotaExceededError')
    m.snapshots.set(key, JSON.parse(JSON.stringify(value)))
  }),
  readSnapshot: vi.fn(async key => m.snapshots.get(key) ?? null),
}))

import { useInventoryStore } from '../../src/stores/inventory'
import { useJobsStore } from '../../src/stores/jobs'
import { useWarehouseStore } from '../../src/stores/warehouse'

const JOBS = [{ id: 1, name: 'Festival' }, { id: 2, name: 'Gala' }]
const PRODUCTS = [{ id: 1, name: 'Moving head' }, { id: 2, name: 'Fog machine' }]

beforeEach(() => {
  setActivePinia(createPinia())
  for (const fn of [m.get, m.post, m.del]) fn.mockReset()
  m.online.value = true
  m.queue.length = 0
  m.snapshots.clear()
  m.cacheFails.value = false
})

describe('jobs store snapshot', () => {
  function serveJobs() {
    m.get.mockImplementation(async (url) => {
      if (url === '/api/v1/jobs') return { data: { items: JOBS } }
      if (url === '/api/v1/jobs/requirements') return { data: [] }
      throw new Error(`unexpected ${url}`)
    })
  }

  it('keeps cached jobs when a job is created offline before the list loaded', async () => {
    m.snapshots.set('jobs.fetchAll', { jobs: JOBS, requirements: [] })
    m.online.value = false
    const store = useJobsStore()
    const created = await store.createJob({ name: 'Wedding' })

    expect(store.jobs.map(j => j.id)).toEqual([1, 2, created.id])
    expect(m.snapshots.get('jobs.fetchAll').jobs).toHaveLength(3)
  })

  it('applies an offline edit to the cached job instead of dropping it', async () => {
    m.snapshots.set('jobs.fetchAll', { jobs: JOBS, requirements: [] })
    m.online.value = false
    const store = useJobsStore()
    await store.updateJob(2, { name: 'Gala dinner' })

    expect(m.snapshots.get('jobs.fetchAll').jobs).toEqual([
      JOBS[0],
      expect.objectContaining({ id: 2, name: 'Gala dinner', _offline_queued: true }),
    ])
  })

  it('keeps loaded jobs and flags them as cached when a refresh fails', async () => {
    serveJobs()
    const store = useJobsStore()
    await store.fetchAll()
    m.snapshots.set('jobs.fetchAll', { jobs: [], requirements: [] })
    m.get.mockRejectedValue(new Error('Network Error'))

    await store.fetchAll()
    expect(store.jobs.map(j => j.id)).toEqual([1, 2])
    expect(store.fetchSource).toBe('snapshot')
  })

  it('keeps live jobs when writing the cache fails', async () => {
    serveJobs()
    m.snapshots.set('jobs.fetchAll', { jobs: [], requirements: [] })
    m.cacheFails.value = true
    const store = useJobsStore()
    await store.fetchAll()

    expect(store.jobs.map(j => j.id)).toEqual([1, 2])
    expect(store.fetchSource).toBe('live')
  })
})

describe('inventory store changes before the list loaded', () => {
  it('keeps cached products when a product is created offline', async () => {
    m.snapshots.set('inventory.fetchAll', { products: PRODUCTS })
    m.online.value = false
    const store = useInventoryStore()
    const created = await store.createProduct({ name: 'Hazer' })

    expect(m.snapshots.get('inventory.fetchAll').products.map(p => p.id)).toEqual([1, 2, created.id])
  })

  it('does not bring back a product deleted offline', async () => {
    m.snapshots.set('inventory.fetchAll', { products: PRODUCTS })
    m.online.value = false
    const store = useInventoryStore()
    await store.deleteProduct(1)

    expect(store.products.map(p => p.id)).toEqual([2])
    expect(m.snapshots.get('inventory.fetchAll').products.map(p => p.id)).toEqual([2])
  })
})

describe('warehouse dashboard snapshot', () => {
  it('keeps the dashboard on screen when a refresh fails', async () => {
    m.get.mockResolvedValueOnce({ data: { jobs: ['today'] } })
    const store = useWarehouseStore()
    await store.fetchDashboard({ today: '2026-12-10' })

    m.snapshots.set('warehouse.dashboard', { jobs: ['last week'] })
    m.get.mockRejectedValueOnce(new Error('Network Error'))
    await store.fetchDashboard()

    expect(store.dashboard).toEqual({ jobs: ['today'] })
    expect(store.fetchSource).toBe('snapshot')
  })

  it('keeps live data when writing the cache fails', async () => {
    m.snapshots.set('warehouse.dashboard', { jobs: ['last week'] })
    m.cacheFails.value = true
    m.get.mockResolvedValueOnce({ data: { jobs: ['today'] } })
    const store = useWarehouseStore()
    await store.fetchDashboard({ today: '2026-12-10' })

    expect(store.dashboard).toEqual({ jobs: ['today'] })
    expect(store.fetchSource).toBe('live')
  })

  it('falls back to the cached dashboard when nothing is loaded yet', async () => {
    m.snapshots.set('warehouse.dashboard', { jobs: ['cached'] })
    m.get.mockRejectedValueOnce(new Error('Network Error'))
    const store = useWarehouseStore()
    await store.fetchDashboard({ today: '2026-12-10' })

    expect(store.dashboard).toEqual({ jobs: ['cached'] })
    expect(store.fetchSource).toBe('snapshot')
  })
})

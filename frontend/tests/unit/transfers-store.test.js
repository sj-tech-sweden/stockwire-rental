import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const getMock = vi.fn()
const postMock = vi.fn()
const putMock = vi.fn()
const snapshots = new Map()
const online = { value: true }
const queueMutation = vi.fn().mockResolvedValue({})

vi.mock('../../src/boot/axios', () => ({
  api: { get: (...a) => getMock(...a), post: (...a) => postMock(...a), put: (...a) => putMock(...a) },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(async (key, value) => { snapshots.set(key, JSON.parse(JSON.stringify(value))) }),
  readSnapshot: vi.fn(async key => snapshots.get(key) ?? null),
  isOnline: () => online.value,
  queueMutation: (...a) => queueMutation(...a),
}))

import { useSitesStore } from '../../src/stores/sites'
import { useTransfersStore } from '../../src/stores/transfers'
import { totals, zonesAtSite } from '../../src/utils/transfers'

const transfer = {
  id: 5,
  code: 'TO-000005',
  status: 'draft',
  from_site_id: 1,
  from_site_name: 'Main',
  to_site_id: 2,
  to_site_name: 'North',
  notes: null,
  lines: [
    { product_id: 10, product_name: 'Cable', sku: 'C-1', quantity: 6, packed_quantity: 0, received_quantity: 0 },
    { product_id: 11, product_name: 'Mixer', sku: 'M-1', quantity: 1, packed_quantity: 0, received_quantity: 0 },
  ],
  items: [],
}

describe('transfers store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    snapshots.clear()
    online.value = true
    for (const mock of [getMock, postMock, putMock, queueMutation]) mock.mockReset()
    queueMutation.mockResolvedValue({})
    getMock.mockResolvedValue({ data: [transfer] })
  })

  it('loads the list, keeps the filter for the realtime refresh and caches it for offline', async () => {
    const store = useTransfersStore()
    await store.fetchAll({ status: 'packing' })
    getMock.mockClear()
    await store.refreshAll()
    expect(getMock).toHaveBeenCalledWith('/api/v1/transfers', { params: { status: 'packing' } })
    expect(store.byId('5').code).toBe('TO-000005')

    setActivePinia(createPinia())
    online.value = false
    getMock.mockRejectedValue(new Error('Network Error'))
    const fresh = useTransfersStore()
    await fresh.fetchAll()
    expect(fresh.transfers).toHaveLength(1)
  })

  it('replaces the transfer with the server answer after a pack, ship or receive', async () => {
    const store = useTransfersStore()
    await store.fetchAll()
    postMock.mockResolvedValue({ data: { ...transfer, status: 'packing' } })
    await store.pack(5, { code: 'T-1' })
    expect(postMock).toHaveBeenCalledWith('/api/v1/transfers/5/pack', { code: 'T-1' })
    expect(store.byId(5).status).toBe('packing')

    postMock.mockResolvedValue({ data: { ...transfer, status: 'in_transit' } })
    await store.ship(5)
    expect(store.byId(5).status).toBe('in_transit')
  })

  it('only sends product and quantity of each line, not the names kept for the screen', async () => {
    const store = useTransfersStore()
    postMock.mockResolvedValue({ data: transfer })
    await store.createTransfer({
      from_site_id: 1,
      to_site_id: 2,
      lines: [{ product_id: 10, quantity: 2, product_name: 'Cable', sku: 'C-1' }],
    })
    expect(postMock).toHaveBeenCalledWith('/api/v1/transfers', {
      from_site_id: 1,
      to_site_id: 2,
      lines: [{ product_id: 10, quantity: 2 }],
    })
  })

  it('queues a new transfer offline with its sites named and shows it at once', async () => {
    const sites = useSitesStore()
    sites.sites = [{ id: 1, name: 'Main', is_active: true }, { id: 2, name: 'North', is_active: true }]
    const store = useTransfersStore()
    online.value = false
    const created = await store.createTransfer({
      from_site_id: 1,
      to_site_id: 2,
      notes: 'rush',
      lines: [{ product_id: 10, quantity: 3, product_name: 'Cable', sku: 'C-1' }],
    })
    expect(created).toMatchObject({ status: 'draft', from_site_name: 'Main', to_site_name: 'North', _offline_queued: true })
    expect(created.id).toBeLessThan(0)
    expect(store.transfers[0].lines[0]).toMatchObject({ product_name: 'Cable', quantity: 3, packed_quantity: 0 })
    expect(queueMutation).toHaveBeenCalledWith({
      method: 'post',
      url: '/api/v1/transfers',
      data: { from_site_id: 1, to_site_id: 2, notes: 'rush', lines: [{ product_id: 10, quantity: 3 }] },
      clientTempId: created.id,
    })
    expect(postMock).not.toHaveBeenCalled()
  })

  it('queues pack, receive, ship and cancel offline and counts only what it can know', async () => {
    const store = useTransfersStore()
    await store.fetchAll()
    online.value = false

    await store.pack(5, { product_id: 10, quantity: 4, zone_id: 3 })
    expect(store.byId(5).status).toBe('packing')
    expect(store.byId(5).lines[0].packed_quantity).toBe(4)
    expect(queueMutation).toHaveBeenLastCalledWith({ method: 'post', url: '/api/v1/transfers/5/pack', data: { product_id: 10, quantity: 4, zone_id: 3 }, ordered: true })

    await store.pack(5, { code: 'T-9' }) // a device: the server decides which product it is
    expect(store.byId(5)._pending).toEqual([{ action: 'pack', code: 'T-9' }])
    expect(store.byId(5).lines.map(line => line.packed_quantity)).toEqual([4, 0])

    await store.ship(5)
    expect(store.byId(5).status).toBe('in_transit')
    await store.receive(5, { product_id: 10, quantity: 2, zone_id: 8 })
    expect(store.byId(5).lines[0].received_quantity).toBe(2)
    await store.cancel(5)
    expect(store.byId(5).status).toBe('cancelled')
    expect(queueMutation).toHaveBeenCalledTimes(5)
    expect(postMock).not.toHaveBeenCalled()
    expect(store.byId(5)._offline_queued).toBe(true)
  })

  it('queues a line edit offline and keeps what was packed on the lines', async () => {
    const store = useTransfersStore()
    await store.fetchAll()
    store.transfers = [{ ...transfer, lines: [{ ...transfer.lines[0], packed_quantity: 2 }, transfer.lines[1]] }]
    online.value = false
    await store.updateTransfer(5, { notes: 'x', lines: [{ product_id: 10, quantity: 9 }] })
    expect(store.byId(5).lines).toHaveLength(1)
    expect(store.byId(5).lines[0]).toMatchObject({ quantity: 9, packed_quantity: 2, product_name: 'Cable' })
    expect(queueMutation).toHaveBeenCalledWith({ method: 'put', url: '/api/v1/transfers/5', data: { notes: 'x', lines: [{ product_id: 10, quantity: 9 }] } })
  })
})

describe('transfer helpers', () => {
  it('totals the lines', () => {
    expect(totals({ lines: [{ quantity: 6, packed_quantity: 4, received_quantity: 1 }, { quantity: 1, packed_quantity: 1, received_quantity: 0 }] }))
      .toEqual({ quantity: 7, packed: 5, received: 1, lost: 0 })
  })

  it('finds the zones at a site, a zone with no site counting as the default site', () => {
    const zones = [
      { id: 1, effective_site_id: 1 },
      { id: 2, effective_site_id: 2 },
      { id: 3, effective_site_id: null },
      { id: 4, effective_site_id: 2, is_active: false },
    ]
    expect(zonesAtSite(zones, 2, 1).map(zone => zone.id)).toEqual([2])
    expect(zonesAtSite(zones, 1, 1).map(zone => zone.id)).toEqual([1, 3])
  })
})

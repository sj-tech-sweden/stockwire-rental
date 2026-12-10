import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const m = vi.hoisted(() => ({
  get: vi.fn(),
  failUrl: { value: null },
  snapshots: new Map(),
  cacheFails: { value: false },
}))

vi.mock('../../src/boot/axios', () => ({
  api: { get: (...a) => m.get(...a), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => true,
  queueMutation: vi.fn(),
  listQueuedMutations: vi.fn(async () => []),
  cacheSnapshot: vi.fn(async (key, value) => {
    if (m.cacheFails.value) throw new Error('QuotaExceededError')
    m.snapshots.set(key, JSON.parse(JSON.stringify(value)))
  }),
  readSnapshot: vi.fn(async key => m.snapshots.get(key) ?? null),
}))

import { useInventoryStore } from '../../src/stores/inventory'

const PRODUCTS = [{ id: 1, name: 'Moving head' }, { id: 2, name: 'Fog machine' }]

function serveInventory(url) {
  if (m.failUrl.value && url === m.failUrl.value) return Promise.reject(new Error('Network Error'))
  if (url === '/api/v1/inventory/products') return Promise.resolve({ data: { items: PRODUCTS, has_more: false } })
  if (url === '/api/v1/inventory/devices') return Promise.resolve({ data: { items: [], has_more: false } })
  if (url === '/api/v1/settings/location-types') return Promise.resolve({ data: { options: ['rack'] } })
  return Promise.resolve({ data: [] })
}

beforeEach(() => {
  setActivePinia(createPinia())
  m.get.mockReset()
  m.get.mockImplementation(serveInventory)
  m.failUrl.value = null
  m.cacheFails.value = false
  m.snapshots.clear()
})

describe('inventory snapshot safety', () => {
  it('keeps loaded products when a later refresh fails', async () => {
    const store = useInventoryStore()
    await store.fetchAll()
    expect(store.products).toHaveLength(2)

    // An older, emptier snapshot must not replace what is on screen.
    m.snapshots.set('inventory.fetchAll', { products: [] })
    m.failUrl.value = '/api/v1/inventory/maintenance'
    await store.fetchAll()

    expect(store.products.map(p => p.id)).toEqual([1, 2])
    // The cached-data banner shows that the list may be out of date.
    expect(store.fetchSource).toBe('snapshot')
  })

  it('does not overwrite cached products with an empty list before inventory is loaded', async () => {
    m.snapshots.set('inventory.fetchAll', { products: PRODUCTS, devices: [], locationTypes: ['rack'] })

    // Fresh page load on Maintenance: this saves the snapshot before fetchAll ran.
    const first = useInventoryStore()
    await first.fetchMaintenance()
    expect(m.snapshots.get('inventory.fetchAll').products).toHaveLength(2)

    // Later the Inventory page loads and one request fails: the cached products come back.
    m.failUrl.value = '/api/v1/inventory/zones'
    await first.fetchAll()
    expect(first.products.map(p => p.id)).toEqual([1, 2])
    expect(first.fetchSource).toBe('snapshot')
  })

  it('keeps live data when writing the cache fails', async () => {
    m.snapshots.set('inventory.fetchAll', { products: [] })
    m.cacheFails.value = true
    const store = useInventoryStore()
    await store.fetchAll()

    expect(store.products.map(p => p.id)).toEqual([1, 2])
    expect(store.fetchSource).toBe('live')
  })

  it('still falls back to the snapshot when nothing is loaded yet', async () => {
    m.snapshots.set('inventory.fetchAll', { products: PRODUCTS })
    m.failUrl.value = '/api/v1/inventory/products'
    const store = useInventoryStore()
    await store.fetchAll()
    expect(store.products).toHaveLength(2)
    expect(store.fetchSource).toBe('snapshot')
  })

  it('still throws when there is no data and no snapshot', async () => {
    m.failUrl.value = '/api/v1/inventory/products'
    const store = useInventoryStore()
    await expect(store.fetchAll()).rejects.toThrow('Network Error')
  })
})

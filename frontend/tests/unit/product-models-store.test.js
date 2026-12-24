import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const h = vi.hoisted(() => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() }, snapshots: new Map(), online: { value: true }, queueMutation: vi.fn(async () => ({})) }))
vi.mock('../../src/boot/axios', () => ({ api: h.api }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(async (key, value) => { h.snapshots.set(key, value instanceof ArrayBuffer ? value : JSON.parse(JSON.stringify(value))) }),
  readSnapshot: vi.fn(async key => h.snapshots.get(key) ?? null),
  removeSnapshot: vi.fn(async (key) => { h.snapshots.delete(key) }),
  isOnline: () => h.online.value,
  queueMutation: h.queueMutation,
}))

import { useProductModelsStore } from '../../src/stores/productModels'

const speaker = { scope: 'product', ref: '1', source: 'base', base_model: 'speaker', fit: 'contain', turn: 0, file_id: null }
const uploaded = { scope: 'product', ref: '2', source: 'file', base_model: null, file_id: 9, file_name: 'x.glb', triangles: 5, fit: 'contain', turn: 0 }
const settle = async () => { for (let i = 0; i < 20; i += 1) await Promise.resolve() }

describe('product models store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    h.snapshots.clear()
    h.online.value = true
    for (const mock of [...Object.values(h.api), h.queueMutation]) mock.mockReset()
    h.api.get.mockResolvedValue({ data: [speaker, uploaded] })
  })

  it('loads once for everyone who asks, and from the device when the server cannot be reached', async () => {
    const store = useProductModelsStore()
    await Promise.all([store.ensureLoaded(), store.ensureLoaded()])
    await store.ensureLoaded()
    expect(h.api.get).toHaveBeenCalledTimes(1)
    expect(store.find('product', 1).base_model).toBe('speaker')

    setActivePinia(createPinia())
    h.api.get.mockRejectedValue(new Error('down'))
    const again = useProductModelsStore()
    await again.ensureLoaded()
    expect(again.models).toHaveLength(2)

    // A later failed refresh keeps what is on screen.
    again.models = [speaker]
    await again.fetchAll()
    expect(again.models).toEqual([speaker])
  })

  it('asks the server again once connected after starting from the copy on the device', async () => {
    h.snapshots.set('productModels.fetchAll', [speaker])
    h.api.get.mockRejectedValueOnce(new Error('offline'))
    const store = useProductModelsStore()
    await store.ensureLoaded()
    expect(store.models).toEqual([speaker])
    await store.onConnected(false)
    expect(store.models).toHaveLength(2)
    expect(store.connections).toBe(1)
    await store.onConnected(false) // up to date: nothing to ask
    expect(h.api.get).toHaveBeenCalledTimes(2)
    await store.onConnected(true)
    expect(h.api.get).toHaveBeenCalledTimes(3)
  })

  it('shows one model chosen for many products as the server saves it', async () => {
    const store = useProductModelsStore()
    await store.choseForProducts([1], 'truss') // nothing on this client shows models yet
    expect(store.models).toEqual([])
    h.api.get.mockResolvedValue({ data: [{ ...speaker, turn: 90 }, uploaded, { ...speaker, scope: 'category' }] })
    await store.fetchAll()
    await store.choseForProducts([1, 2, 3], 'speaker')
    expect(store.find('product', 1).turn).toBe(90) // had it already
    expect(store.find('product', 2)).toMatchObject({ source: 'base', base_model: 'speaker', file_id: null })
    expect(store.find('product', 3)).toMatchObject({ source: 'base', base_model: 'speaker' })
    await store.choseForProducts([1, 2, 3], null)
    expect(store.models).toEqual([{ ...speaker, scope: 'category' }])
    expect(h.snapshots.get('productModels.fetchAll')).toHaveLength(1)
  })

  it('queues choosing, adjusting and removing while offline and shows them at once', async () => {
    const store = useProductModelsStore()
    await store.fetchAll()
    h.online.value = false
    await store.setModel('category', 4, { base_model: 'truss', fit: 'contain', turn: 0 })
    expect(store.find('category', 4)).toMatchObject({ source: 'base', base_model: 'truss' })
    await store.setModel('product', 2, { base_model: null, fit: 'stretch', turn: 90 })
    expect(store.find('product', 2)).toMatchObject({ source: 'file', file_id: 9, triangles: 5, fit: 'stretch', turn: 90 })
    await store.setModel('product', 2, { base_model: 'box', fit: 'contain', turn: 0 })
    expect(store.find('product', 2)).toMatchObject({ source: 'base', base_model: 'box', file_id: null })
    await store.removeModel('product', 1)
    expect(store.find('product', 1)).toBe(null)
    expect(h.queueMutation.mock.calls.map(([m]) => [m.method, m.url])).toEqual([
      ['put', '/api/v1/inventory/models/category/4'], ['put', '/api/v1/inventory/models/product/2'],
      ['put', '/api/v1/inventory/models/product/2'], ['delete', '/api/v1/inventory/models/product/1'],
    ])
    expect(h.api.put).not.toHaveBeenCalled()
    expect(h.snapshots.get('productModels.fetchAll')).toHaveLength(2)
  })

  it('downloads a model file once, keeps it, and drops it when nothing uses it', async () => {
    const store = useProductModelsStore()
    await store.fetchAll()
    h.api.get.mockResolvedValue({ data: new ArrayBuffer(4) })
    expect((await store.loadFile(9)).byteLength).toBe(4)
    await settle()
    h.api.get.mockClear()
    expect((await store.loadFile(9)).byteLength).toBe(4)
    expect(h.api.get).not.toHaveBeenCalled()

    h.api.get.mockResolvedValue({ data: [speaker] })
    await store.fetchAll()
    expect([...h.snapshots.keys()].filter(key => key.startsWith('productModels.file.'))).toEqual([])
    expect(h.snapshots.get('productModels.files')).toEqual([])
  })
})

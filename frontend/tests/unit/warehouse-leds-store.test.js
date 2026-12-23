import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const get = vi.fn()
vi.mock('../../src/boot/axios', () => ({ api: { get: (...a) => get(...a), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() } }))
const snapshot = { value: null }
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(async (_key, value) => { snapshot.value = value }),
  readSnapshot: vi.fn(async () => snapshot.value),
  isOnline: () => true,
  queueMutation: vi.fn(),
}))

const auth = { canScan: true }
vi.mock('../../src/stores/auth', () => ({ useAuthStore: () => auth }))

const CONTROLLERS = [{ id: 1, is_active: true }, { id: 2, is_active: false }]
const MAPPINGS = [
  { id: 1, controller_id: 1, zone_id: 100 },
  { id: 2, controller_id: 2, zone_id: 200 }, // on a controller that is switched off
]

const answer = (controllers, mappings) => get.mockImplementation(async url => (
  url.endsWith('/controllers') ? { data: controllers } : { data: mappings }
))

let useWarehouseLedsStore
beforeEach(async () => {
  get.mockReset()
  auth.canScan = true
  snapshot.value = null
  setActivePinia(createPinia())
  ;({ useWarehouseLedsStore } = await import('../../src/stores/warehouseLeds'))
})

describe('LED availability', () => {
  it('has no LEDs until a controller and a mapped location exist', async () => {
    answer([], [])
    const store = useWarehouseLedsStore()
    await store.ensureLoaded()
    expect(store.hasLeds).toBe(false)
    expect(store.zoneHasLed(100)).toBe(false)

    answer([{ id: 1, is_active: true }], []) // a controller with no bins mapped
    const other = useWarehouseLedsStore()
    other.controllers = [{ id: 1, is_active: true }]
    expect(other.hasLeds).toBe(false)
  })

  it('offers LED only for locations mapped on an active controller', async () => {
    answer(CONTROLLERS, MAPPINGS)
    const store = useWarehouseLedsStore()
    await store.ensureLoaded()
    expect(store.hasLeds).toBe(true)
    expect(store.zoneHasLed(100)).toBe(true)
    expect(store.zoneHasLed(200)).toBe(false)
    expect(store.zoneHasLed(300)).toBe(false)
    expect(store.zoneHasLed(null)).toBe(false)
  })

  it('offers nothing to a viewer, who may not light them', async () => {
    auth.canScan = false
    answer(CONTROLLERS, MAPPINGS)
    const store = useWarehouseLedsStore()
    await store.ensureLoaded()
    expect(store.hasLeds).toBe(false)
    expect(store.zoneHasLed(100)).toBe(false)
  })

  it('looks at the device\'s own location, which is what the server lights', async () => {
    answer(CONTROLLERS, MAPPINGS)
    const store = useWarehouseLedsStore()
    await store.ensureLoaded()
    expect(store.deviceHasLed({ location_zone_id: 100 })).toBe(true)
    expect(store.deviceHasLed({ location_zone_id: 300 })).toBe(false)
    expect(store.deviceHasLed({ location_zone_id: null })).toBe(false)
  })

  it('loads the setup once however many screens ask', async () => {
    answer(CONTROLLERS, MAPPINGS)
    const store = useWarehouseLedsStore()
    await Promise.all([store.ensureLoaded(), store.ensureLoaded()])
    await store.ensureLoaded()
    expect(get).toHaveBeenCalledTimes(2) // controllers and mappings, once
  })

  it('falls back to the saved copy when the setup cannot be loaded, and tries again later', async () => {
    answer(CONTROLLERS, MAPPINGS)
    await useWarehouseLedsStore().ensureLoaded() // saves a copy

    setActivePinia(createPinia())
    ;({ useWarehouseLedsStore } = await import('../../src/stores/warehouseLeds'))
    get.mockRejectedValue(new Error('offline'))
    const offline = useWarehouseLedsStore()
    await offline.ensureLoaded()
    expect(offline.zoneHasLed(100)).toBe(true)

    answer([{ id: 1, is_active: true }], [{ id: 5, controller_id: 1, zone_id: 400 }])
    await offline.ensureLoaded()
    expect(offline.zoneHasLed(400)).toBe(true)
  })
})

import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { createApp, h, nextTick, reactive } from 'vue'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/components/Warehouse3DView.vue', () => ({ default: { render: () => null } }))

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
let errors
beforeEach(() => {
  localStorage.clear()
  errors = []
  // jsdom has no layout: give the map a size, or it doesn't try to fit anything
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(900)
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(500)
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, right: 900, bottom: 500, width: 900, height: 500, x: 0, y: 0 })
})
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; vi.restoreAllMocks() })

async function flush() {
  for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() }
  await new Promise(resolve => setTimeout(resolve, 150))
}
async function mount(component, props, pinia = createPinia()) {
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(component, props) })
  app.config.errorHandler = (error) => errors.push(error)
  app.use(QuasarClient.Quasar, { plugins: {} })
  app.use(pinia)
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return el
}

const PLACED = { zone_type: 'room', rotation: 0, map_width: 1200, map_depth: 700, map_height: 200 }
const ROOM = { ...PLACED, id: 1, name: 'Room', parent_id: null, pos_x: 5000, pos_y: 4000, pos_z: 0 }
const UNPLACED = { id: 2, name: 'Van', zone_type: 'room', parent_id: null, pos_x: null, pos_y: null, pos_z: null }

// Where a point on the map ends up on the screen
function onScreen(x, y) {
  const [, panX, panY, scale] = document.querySelector('.warehouse-map-svg > g')
    .getAttribute('transform').match(/translate\((.+), (.+)\) scale\((.+)\)/).map(Number)
  return { x: panX + x * scale, y: panY + y * scale }
}
function expectVisible(rect) {
  const at = name => Number(rect.getAttribute(name))
  const start = onScreen(at('x'), at('y'))
  const end = onScreen(at('x') + at('width'), at('y') + at('height'))
  expect(start.x).toBeGreaterThanOrEqual(0)
  expect(start.y).toBeGreaterThanOrEqual(0)
  expect(end.x).toBeLessThanOrEqual(900)
  expect(end.y).toBeLessThanOrEqual(500)
}

describe('WarehouseMap view', () => {
  it('shows the outline of an opened location that has nothing in it', async () => {
    const { default: WarehouseMap } = await import('../../src/components/WarehouseMap.vue')
    await mount(WarehouseMap, { zones: [ROOM], focusZoneId: 1 })
    expect(errors).toEqual([])
    expectVisible(document.querySelector('.warehouse-map-svg > g > g > rect'))
  })

  it.each([['no locations', []], ['only locations without a place', [UNPLACED]]])('opens and resets with %s', async (_, zones) => {
    const { default: WarehouseMap } = await import('../../src/components/WarehouseMap.vue')
    const el = await mount(WarehouseMap, { zones })
    el.querySelector(`[aria-label="${en.inventory.zoomIn}"]`).click()
    el.querySelector(`[aria-label="${en.inventory.resetView}"]`).click()
    await flush()
    expect(errors).toEqual([])
    if (zones.length) expectVisible(document.querySelector('.warehouse-zone-rect.unmapped'))
    else expect(onScreen(0, 0)).toEqual({ x: 0, y: 0 })
  })
})

describe('what was pointed out last', () => {
  it('decides which address and floor are shown', async () => {
    const { ref } = await import('vue')
    const { useMapArea } = await import('../../src/composables/useMapArea')
    const { useMapLevel } = await import('../../src/composables/useMapLevel')
    const list = [
      { ...ROOM, zone_type: 'warehouse', address_line1: 'Storgatan 1' }, { ...ROOM, id: 3, address_line1: 'Hamnvägen 5' },
      { ...ROOM, id: 4, zone_type: 'floor', parent_id: 1, pos_z: 300 }, { ...ROOM, id: 5, zone_type: 'shelf', parent_id: 4, pos_z: 300 },
      { ...ROOM, id: 6, zone_type: 'rack', parent_id: 1 },
    ]
    const ids = ref([5])
    const one = ref(null)
    const map = useMapArea({ zones: () => list, highlightIds: () => ids.value, pointed: () => one.value })
    const floor = useMapLevel({ zones: () => map.areaZones.value, highlightIds: () => ids.value, pointed: () => one.value })
    expect(floor.level.value.key).toBe('4')
    // A highlight that comes with new data does not move the map; asking for one does.
    ids.value = [5, 6, 3]
    await nextTick()
    expect([map.area.value.roots[0].id, floor.level.value.key]).toEqual([1, '4'])
    one.value = { id: 6 }
    await nextTick()
    expect(floor.level.value.key).toBe('ground')
    one.value = { id: 3 }
    await nextTick()
    expect(map.area.value.roots.map(zone => zone.id)).toEqual([3])
  })
})

describe('WarehouseMap with several addresses', () => {
  const zones = [{ ...ROOM, address_line1: 'Storgatan 1' }, { ...ROOM, id: 3, name: 'South', address_line1: 'Hamnvägen 5' }]
  const drawn = () => [...document.querySelectorAll('.warehouse-zone-label')].map(node => node.textContent.trim())
  it('draws one address, that of what is highlighted, and offers the others', async () => {
    const { default: WarehouseMap } = await import('../../src/components/WarehouseMap.vue')
    await mount(WarehouseMap, { zones })
    expect(document.querySelector('[data-test="map-area"]')).not.toBeNull()
    expect(drawn().join()).toContain('Room')
    expect(drawn().join()).not.toContain('South')
    app.unmount()
    document.body.innerHTML = ''
    await mount(WarehouseMap, { zones, highlightZoneIds: [3] })
    expect(drawn().join()).toContain('South')
    expect(drawn().join()).not.toContain('Room')
    expect(errors).toEqual([])
  })
  it('has nothing to choose with one address', async () => {
    const { default: WarehouseMap } = await import('../../src/components/WarehouseMap.vue')
    await mount(WarehouseMap, { zones: [ROOM, zones[1]] })
    expect(document.querySelector('[data-test="map-area"]')).toBeNull()
    expect(drawn().join()).toContain('South')
  })
})

describe('WarehouseMap with several floors', () => {
  const zones = [
    { ...PLACED, id: 1, name: 'Hall', zone_type: 'warehouse', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0 },
    { ...PLACED, id: 2, name: 'Upper', zone_type: 'floor', parent_id: 1, pos_x: 0, pos_y: 0, pos_z: 300 },
    { ...PLACED, id: 3, name: 'Down', zone_type: 'rack', parent_id: 1, pos_x: 0, pos_y: 0, pos_z: 0, map_width: 100, map_depth: 100 },
    { ...PLACED, id: 4, name: 'Up', zone_type: 'rack', parent_id: 2, pos_x: 0, pos_y: 0, pos_z: 300, map_width: 100, map_depth: 100 },
  ]
  const count = () => document.querySelectorAll('.warehouse-zone-rect').length

  it('shows the ground floor first, and the floor of what is pointed out', async () => {
    const { default: WarehouseMap } = await import('../../src/components/WarehouseMap.vue')
    const props = reactive({ zones, highlightZoneIds: [] })
    const el = await mount(WarehouseMap, props)
    expect(errors).toEqual([])
    expect(el.querySelector('[data-test="floor-select"]')).not.toBeNull()
    expect(count()).toBe(2) // the hall and the rack in it
    props.highlightZoneIds = [1, 2, 4]
    await flush()
    expect(count()).toBe(3)
    expect(document.querySelectorAll('.warehouse-zone-rect.highlighted')).toHaveLength(3)
    props.highlightZoneIds = [1]
    await flush()
    expect(count()).toBe(3) // the hall is on this floor too: stay
  })

  it('goes to the ground when a location there is opened, and stays when the building is', async () => {
    const { default: WarehouseMap } = await import('../../src/components/WarehouseMap.vue')
    const props = reactive({ zones: [...zones, { ...zones[2], id: 5, name: 'Shelf', zone_type: 'shelf', parent_id: 3 }], highlightZoneIds: [4], focusZoneId: null })
    await mount(WarehouseMap, props)
    props.focusZoneId = 1
    await flush()
    expect(count()).toBe(2) // the upper floor and its rack
    props.focusZoneId = 3
    await flush()
    expect(count()).toBe(1)
  })

  it('has nothing to choose inside a floor, and shows all heights from the side', async () => {
    const { default: WarehouseMap } = await import('../../src/components/WarehouseMap.vue')
    const el = await mount(WarehouseMap, { zones, focusZoneId: 2 })
    expect(el.querySelector('[data-test="floor-select"]')).toBeNull()
    expect(count()).toBe(1)
    app.unmount()
    localStorage.setItem('warehouseMapViewMode', 'front')
    await mount(WarehouseMap, { zones })
    expect(count()).toBe(4)
  })
})

describe('LocateDeviceMapDialog', () => {
  it.each([['placed', ROOM], ['not placed', UNPLACED]])('marks a location that has no parent and nothing in it (%s)', async (_, zone) => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const device = { id: 9, asset_tag: 'A-9', location_zone_id: zone.id }
    const store = useInventoryStore()
    store.zones = [ROOM, UNPLACED]
    store.devices = [device]
    const { default: Dialog } = await import('../../src/components/LocateDeviceMapDialog.vue')
    await mount(Dialog, reactive({ modelValue: true, device }), pinia)
    expect(errors).toEqual([])
    const marked = document.querySelectorAll('.warehouse-zone-rect.highlighted')
    expect(marked).toHaveLength(1)
    expectVisible(marked[0])
  })

  it('goes to the case a device is packed in, and says when a device is out', async () => {
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const { default: Dialog } = await import('../../src/components/LocateDeviceMapDialog.vue')
    const show = async (device, others = []) => {
      const pinia = createPinia()
      setActivePinia(pinia)
      const store = useInventoryStore()
      store.zones = [ROOM, { ...ROOM, id: 77, name: 'Van', pos_x: 5000 }]
      store.devices = [device, ...others]
      await mount(Dialog, reactive({ modelValue: true, device }), pinia)
      return document.body.textContent
    }
    const packed = await show({ id: 1, asset_tag: 'A', location_zone_id: ROOM.id, case_device_id: 2, status: 'available' }, [{ id: 2, asset_tag: 'CASE-2', location_zone_id: 77, status: 'available' }])
    expect(packed).toContain('Van')
    expect(packed).toContain('in CASE-2')
    expect(document.querySelector('[data-test="not-in-store"]')).toBeNull()
    app.unmount()
    await show({ id: 1, asset_tag: 'A', location_zone_id: ROOM.id, status: 'in_use' })
    expect(document.querySelector('[data-test="not-in-store"]')).not.toBeNull()
  })

  it('gets the device, not its id, on every page that opens it', () => {
    for (const file of ['pages/ScanPage.vue', 'components/DeviceDialog.vue', 'components/DeviceInfoDialog.vue', 'components/ProductInfoDialog.vue']) {
      const source = readFileSync(resolve(process.cwd(), 'src', file), 'utf8')
      const uses = source.match(/<LocateDeviceMapDialog[^>]*>/g)
      expect(uses, file).not.toBeNull()
      for (const use of uses) expect(use, file).toMatch(/\s:device="/)
    }
  })
})

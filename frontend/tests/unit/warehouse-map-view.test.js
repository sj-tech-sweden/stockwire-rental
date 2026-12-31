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

  it('gets the device, not its id, on every page that opens it', () => {
    for (const file of ['pages/ScanPage.vue', 'components/DeviceDialog.vue', 'components/DeviceInfoDialog.vue', 'components/ProductInfoDialog.vue']) {
      const source = readFileSync(resolve(process.cwd(), 'src', file), 'utf8')
      const uses = source.match(/<LocateDeviceMapDialog[^>]*>/g)
      expect(uses, file).not.toBeNull()
      for (const use of uses) expect(use, file).toMatch(/\s:device="/)
    }
  })
})

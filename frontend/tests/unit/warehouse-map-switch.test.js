import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
const seen = []
let noWebgl = false
vi.mock('../../src/components/Warehouse3DView.vue', () => ({
  default: { name: 'Warehouse3DView', props: ['zones', 'devices', 'products', 'highlightZoneIds', 'selectedDeviceIds', 'siteId', 'level'], emits: ['unsupported'], setup(props, { emit }) { seen.push(props); if (noWebgl) Promise.resolve().then(() => emit('unsupported')); return () => h('div', { 'data-test': 'view-3d' }) } },
}))
vi.mock('../../src/components/WarehouseMap.vue', () => ({ default: { name: 'WarehouseMap', render: () => h('div', { 'data-test': 'map-2d' }) } }))

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { noWebgl = false; app?.unmount(); app = null; document.body.innerHTML = ''; localStorage.clear() })
beforeEach(() => localStorage.clear())

async function flush() {
  for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() }
}
async function mount(props = {}) {
  const { default: Switch } = await import('../../src/components/WarehouseMapSwitch.vue')
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(Switch, { zones: [], devices: [], products: [], ...props }) })
  app.use(QuasarClient.Quasar, { plugins: {} })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return el
}

describe('WarehouseMapSwitch', () => {
  it('shows the 2D map by default', async () => {
    const el = await mount()
    expect(el.querySelector('[data-test="map-2d"]')).not.toBeNull()
    expect(el.querySelector('[data-test="warehouse-3d-canvas"]')).toBeNull()
  })

  it('goes back to 2D with a notice where WebGL is missing, and remembers the choice', async () => {
    noWebgl = true // like an old browser
    localStorage.setItem('warehouseViewMode', '3d')
    const el = await mount()
    expect(el.querySelector('[data-test="map-2d"]')).not.toBeNull()
    expect(el.querySelector('[data-test="view-fallback"]')).not.toBeNull()
    expect(localStorage.getItem('warehouseViewMode')).toBe('3d')
  })

  it('gives the 3D view only what is at the address of the target', async () => {
    localStorage.setItem('warehouseViewMode', '3d')
    seen.length = 0
    const zones = [{ id: 1, parent_id: null, address_line1: 'A 1' }, { id: 2, parent_id: null, address_line1: 'B 2' }, { id: 3, parent_id: 2 }]
    const el = await mount({ zones, targetZoneIds: [3, 1] })
    expect(seen.at(-1).zones.map(zone => zone.id)).toEqual([1])
    expect(seen.at(-1).highlightZoneIds).toEqual([1])
    expect(el.querySelector('[data-test="map-area"]')).not.toBeNull()
  })

  it('shows the floor the target is on', async () => {
    localStorage.setItem('warehouseViewMode', '3d')
    seen.length = 0
    const zones = [{ id: 1, parent_id: null, zone_type: 'warehouse' }, { id: 2, parent_id: 1, zone_type: 'floor', pos_z: 300 }, { id: 3, parent_id: 2 }]
    const el = await mount({ zones, targetZoneIds: [3] })
    expect(seen.at(-1).level).toBe('2')
    expect(el.querySelector('[data-test="floor-select"]')).not.toBeNull()
  })

  it('points the 3D view at the target, not at the 2D highlight with its parents', async () => {
    localStorage.setItem('warehouseViewMode', '3d')
    seen.length = 0
    const el = await mount({ highlightZoneIds: [1, 2, 3], targetZoneIds: [3], targetDeviceIds: [9] })
    expect(el.querySelector('[data-test="view-3d"]')).not.toBeNull()
    expect(seen.at(-1).highlightZoneIds).toEqual([3])
    expect(seen.at(-1).selectedDeviceIds).toEqual([9])
  })

  it('falls back to the 2D highlight when no target is given', async () => {
    localStorage.setItem('warehouseViewMode', '3d')
    seen.length = 0
    await mount({ highlightZoneIds: [1, 2] })
    expect(seen.at(-1).highlightZoneIds).toEqual([1, 2])
  })

  it('has the same keys in English and Swedish', () => {
    expect(Object.keys(sv.inventory.warehouse3d).sort()).toEqual(Object.keys(en.inventory.warehouse3d).sort())
  })
})

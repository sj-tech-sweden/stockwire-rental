import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({ cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), isOnline: () => true, queueMutation: vi.fn() }))

globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }

// jsdom has no Web Animations, which the expansion panels use.
Element.prototype.animate ||= function animate() { return { onfinish: null, oncancel: null, cancel() {} } }

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
let tabRef
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; localStorage.clear() })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

const zone = (id, over = {}) => ({ id, name: `Zone ${id}`, zone_type: 'rack', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0, map_width: 100, map_depth: 50, map_height: 230, rotation: 0, ...over })

async function mountTab(handlers = {}, { role = null, extra = () => {} } = {}) {
  if (role) localStorage.setItem('sw_user', JSON.stringify({ id: 1, role }))
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const store = useInventoryStore()
  store.zones = [zone(1, { map_height: null }), zone(2, { pos_x: 300, rotation: 45 })]
  store.products = [{ id: 1, name: 'Mic' }, { id: 2, name: 'Cable' }]
  store.devices = [
    { id: 1, product_id: 1, location_zone_id: 1, status: 'available', asset_tag: 'M-1' },
    { id: 2, product_id: 2, location_zone_id: null, status: 'available' },
  ]
  extra(store)
  const { default: Tab } = await import('../../src/components/Warehouse3DTab.vue')
  const el = document.createElement('div')
  document.body.appendChild(el)
  tabRef = ref(null)
  app = createApp({ render: () => h(Tab, { ...handlers, ref: tabRef }) })
  app.use(pinia)
  app.use(QuasarClient.Quasar, { plugins: { Notify: QuasarClient.Notify } })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return el
}

describe('Warehouse3DTab device list', () => {
  const extra = (store) => {
    store.zones = [zone(1, { name: 'Rack', map_height: 200 }), zone(2, { name: 'Shelf 1', parent_id: 1 }), zone(3, { name: 'Shelf 2', parent_id: 1 })]
    store.devices = [
      { id: 1, product_id: 1, location_zone_id: 2, status: 'available', asset_tag: 'A' },
      { id: 2, product_id: 1, location_zone_id: 3, status: 'available', asset_tag: 'B' },
      { id: 3, product_id: 2, location_zone_id: 1, status: 'available', asset_tag: 'C' },
      { id: 4, product_id: 2, location_zone_id: null, case_device_id: 3, status: 'available', asset_tag: 'D' },
    ]
    store.bulkUpdateDevices = vi.fn(async () => ({}))
  }

  it('groups a whole rack by sub-location and moves the ticked devices', async () => {
    const el = await mountTab({}, { role: 'admin', extra })
    tabRef.value.$.setupState.selectZone(1)
    await flush()
    expect(el.querySelector('[data-test="group-1"]').textContent).toContain('This location')
    expect(el.querySelector('[data-test="group-2"]').textContent).toContain('Shelf 1')
    expect(el.querySelector('[data-test="group-3"]').textContent).toContain('Shelf 2')
    expect(el.querySelector('[data-test="check-4"]')).toBeNull() // packed in a case: moves with it
    el.querySelector('[data-test="check-1"]').click()
    el.querySelector('[data-test="check-2"]').click()
    await flush()
    expect(el.querySelector('[data-test="bulk-bar"]').textContent).toContain('2 selected')
    el.querySelector('[data-test="bulk-move"]').click()
    await flush()
    const state = tabRef.value.$.setupState
    state.moveTarget = 3
    await flush()
    state.confirmMove()
    await flush()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    expect(useInventoryStore().bulkUpdateDevices).toHaveBeenCalledWith([1, 2], { location_zone_id: 3 })
  })

  it('has one selection: a clicked row and ticked rows are the same set, and the editor acts on all of it', async () => {
    const el = await mountTab({}, { role: 'admin', extra })
    tabRef.value.$.setupState.selectZone(1)
    await flush()
    el.querySelector('[data-test="device-1"]').click()
    await flush()
    expect(el.querySelector('[data-test="position-editor"]').textContent).toContain('Position of A')
    el.querySelector('[data-test="check-2"]').click()
    await flush()
    expect(el.querySelector('[data-test="bulk-bar"]').textContent).toContain('2 selected')
    expect(el.querySelector('[data-test="position-editor"]').textContent).toContain('Position of 2 devices')
    el.querySelector('[data-test="device-2"]').click() // a plain click replaces the selection
    await flush()
    expect(el.querySelector('[data-test="bulk-bar"]').textContent).toContain('1 selected')
  })

  it('selects a range with shift-click and toggles with ctrl-click', async () => {
    const el = await mountTab({}, { role: 'admin', extra })
    tabRef.value.$.setupState.selectZone(1)
    await flush()
    const click = (id, init = {}) => el.querySelector(`[data-test="device-${id}"]`).dispatchEvent(new MouseEvent('click', { bubbles: true, ...init }))
    // shown in this order: A (Shelf 1), B (Shelf 2) after the rack's own C
    click(3)
    await flush()
    click(2, { shiftKey: true })
    await flush()
    const ids = () => [...tabRef.value.$.setupState.selectedDeviceIds].sort()
    expect(ids()).toEqual([1, 2, 3])
    click(1, { ctrlKey: true })
    await flush()
    expect(ids()).toEqual([2, 3])
    click(1) // a plain click starts over
    await flush()
    expect(ids()).toEqual([1])
  })

  it('has no tick boxes for a viewer', async () => {
    const el = await mountTab({}, { role: 'viewer', extra })
    tabRef.value.$.setupState.selectZone(1)
    await flush()
    expect(el.querySelector('[data-test="check-1"]')).toBeNull()
  })
})

describe('Warehouse3DTab', () => {
  it('says 3D is unavailable without WebGL but keeps the lists working', async () => {
    const el = await mountTab()
    expect(el.querySelector('[data-test="unsupported"]')).not.toBeNull()
    expect(el.querySelector('[data-test="pick-hint"]')).not.toBeNull()
  })

  it('shows the data check with a warning count and opens the location or product to fix', async () => {
    const onZone = vi.fn()
    const onProduct = vi.fn()
    const el = await mountTab({ onOpenZone: onZone, onOpenProduct: onProduct })
    el.querySelector('[data-test="tab-check"]').click()
    await flush()
    expect(el.querySelector('[data-test="coverage"]').textContent).toContain('0 of 2 products')
    const noLocation = el.querySelector('[data-test="check-devices_no_location"]')
    expect(noLocation).not.toBeNull()
    noLocation.querySelector('.q-expansion-item__container .q-item')?.click()
    await flush()
    el.querySelector('[data-test="row-p2"]')?.click()
    await flush()
    expect(onProduct).toHaveBeenCalledWith(2)
    el.querySelector('[data-test="check-zone_rotation_not_right_angle"] .q-item')?.click()
    await flush()
    el.querySelector('[data-test="check-zone_rotation_not_right_angle"] [data-test^="row-z2"]')?.click()
    await flush()
    expect(onZone).toHaveBeenCalledWith(2)
  })

  it('has the same check keys in English and Swedish', () => {
    expect(Object.keys(sv.inventory.warehouse3d.check).sort()).toEqual(Object.keys(en.inventory.warehouse3d.check).sort())
    expect(Object.keys(sv.inventory.warehouse3d).sort()).toEqual(Object.keys(en.inventory.warehouse3d).sort())
    expect(sv.inventory.tabs.map3d).toBeTruthy()
  })
})

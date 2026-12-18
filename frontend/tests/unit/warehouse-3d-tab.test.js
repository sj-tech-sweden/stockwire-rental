import { createApp, h, nextTick } from 'vue'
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
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = '' })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

const zone = (id, over = {}) => ({ id, name: `Zone ${id}`, zone_type: 'rack', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0, map_width: 100, map_depth: 50, map_height: 230, rotation: 0, ...over })

async function mountTab(handlers = {}) {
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
  const { default: Tab } = await import('../../src/components/Warehouse3DTab.vue')
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(Tab, handlers) })
  app.use(pinia)
  app.use(QuasarClient.Quasar, { plugins: {} })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return el
}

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

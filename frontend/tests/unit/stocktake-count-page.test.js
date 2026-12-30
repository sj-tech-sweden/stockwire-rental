import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('vue-router', () => ({ useRoute: () => ({ params: { id: '1' } }) }))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/boot/orbit-sync', () => ({ flushQueue: vi.fn() }))
vi.mock('../../src/components/FieldScanDialog.vue', () => ({ default: { name: 'FieldScanDialog', props: ['modelValue'], render: () => null } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), isOnline: () => true, queueMutation: vi.fn(), listQueuedMutations: vi.fn(async () => []),
}))
globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.animate ||= function animate() { return { onfinish: null, oncancel: null, cancel() {} } }

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; localStorage.clear() })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

const view = {
  id: 1, name: 'Rack count', status: 'open', scope_zone_id: 1, scope_zone_name: 'Rack', scope_product_ids: [],
  zones: [{ id: 1, name: 'Rack', parent_id: null }, { id: 2, name: 'Shelf', parent_id: 1 }, { id: 3, name: 'Bin', parent_id: 2 }],
  expected_devices: [
    { device_id: 1, label: 'RK-1', product_id: 5, product_name: 'Stage box', zone_id: 1, zone_name: 'Rack' },
    { device_id: 2, label: 'SH-1', product_id: 5, product_name: 'Stage box', zone_id: 3, zone_name: 'Bin' },
  ],
  expected_stock: [{ product_id: 9, zone_id: 2, on_hand: 4 }, { product_id: 9, zone_id: 3, on_hand: 6 }],
  bulk_products: [{ product_id: 9, product_name: 'Schuko 5m' }],
  counted_devices: [], lines: [],
}

async function mountPage() {
  localStorage.setItem('sw_user', JSON.stringify({ id: 1, role: 'admin' }))
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useAuthStore } = await import('../../src/stores/auth')
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const { useStocktakeStore } = await import('../../src/stores/stocktake')
  useAuthStore()
  const inventory = useInventoryStore()
  inventory.zones = view.zones
  inventory.products = [{ id: 9, name: 'Schuko 5m', tracking_mode: 'bulk' }, { id: 20, name: 'Rented mic', product_type: 'rental', tracking_mode: 'serialized' }]
  inventory.devices = []
  inventory.fetchAll = vi.fn()
  const stocktake = useStocktakeStore()
  stocktake.views = { 1: view }
  stocktake.fetchSession = vi.fn(async () => view)
  const { default: Page } = await import('../../src/pages/StocktakeCountPage.vue')
  const pageRef = ref(null)
  const el = document.createElement('div')
  document.body.appendChild(el)
  // A page needs the layout around it to render.
  app = createApp({ render: () => h(QuasarClient.QLayout, null, () => h(QuasarClient.QPageContainer, null, () => h(Page, { ref: pageRef }))) })
  app.use(pinia)
  app.use(QuasarClient.Quasar, { plugins: { Notify: QuasarClient.Notify, Dialog: QuasarClient.Dialog } })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return { el, stocktake, page: () => pageRef.value.$.setupState }
}

describe('StocktakeCountPage', () => {
  it('calls the scanner button Scan, since it is also NFC and text reading', async () => {
    const { el } = await mountPage()
    const button = el.querySelector('[data-test="scan-button"]') || document.querySelector('[data-test="scan-button"]')
    expect(button.textContent).toContain('Scan')
    expect(button.textContent).not.toContain('Camera')
  })

  it('lists the devices and quantities of the sub-locations too, and can be limited to one location', async () => {
    const { el, page } = await mountPage()
    // Standing at the rack, the sub-locations come along by default.
    page().zoneId = 1
    await flush()
    expect(page().activeIds).toEqual([1, 2, 3])
    expect(el.textContent).toContain('RK-1')
    expect(el.textContent).toContain('SH-1') // a device in the bin under the shelf
    expect(page().zoneQuantities.map(row => [row.zone_id, row.on_hand])).toEqual([[2, 4], [3, 6]]) // one row per location
    expect(el.querySelector('[data-test="include-sub"]')).not.toBeNull()

    page().includeSub = false
    await flush()
    expect(page().activeIds).toEqual([1])
    expect(el.textContent).toContain('RK-1')
    expect(el.textContent).not.toContain('SH-1')
    expect(page().zoneQuantities).toEqual([])
    expect(localStorage.getItem('stocktakeIncludeSubZones')).toBe('false')
  })

  it('counts a device in the location the system has it in when sub-locations are included', async () => {
    const { stocktake, page } = await mountPage()
    stocktake.countDevice = vi.fn(async () => ({ queued: false }))
    page().zoneId = 1
    await flush()
    await page().countDevice(view.expected_devices[1])
    expect(stocktake.countDevice).toHaveBeenCalledWith(1, view.expected_devices[1], 3)
  })

  it('saves a quantity against the location the row belongs to', async () => {
    const { stocktake, page } = await mountPage()
    stocktake.countQuantity = vi.fn(async () => ({ queued: false }))
    page().zoneId = 1
    await flush()
    const row = page().zoneQuantities.find(r => r.zone_id === 3)
    page().drafts[row.key] = '7'
    await page().saveQuantity(row)
    expect(stocktake.countQuantity).toHaveBeenCalledWith(1, 9, 3, 7, null)
  })

  it('shows the owner of a location, and asks whose the units found in an empty one are', async () => {
    const { el, stocktake, page } = await mountPage()
    stocktake.countQuantity = vi.fn(async () => ({ queued: false }))
    stocktake.views = { 1: {
      ...view,
      bulk_products: [{ product_id: 9, product_name: 'Schuko 5m' }],
      expected_stock: [{ product_id: 9, zone_id: 2, on_hand: 4, owner_crew_id: 7, owner_name: 'Ann' }],
      lines: [{ kind: 'bulk', product_id: 9, zone_id: 3, owner_crew_id: 8, owner_name: 'Bo', counted_quantity: 3 }],
    } }
    page().zoneId = 2
    await flush()
    expect(el.textContent).toContain('Schuko 5m · Ann')
    const [here, found] = page().zoneQuantities
    page().drafts[here.key] = '5'
    await page().saveQuantity(here)
    expect(stocktake.countQuantity).toHaveBeenLastCalledWith(1, 9, 2, 5, null)
    // Chosen with the first count, so a new count doesn't ask again.
    page().drafts[found.key] = '4'
    await page().saveQuantity(found)
    expect(stocktake.countQuantity).toHaveBeenLastCalledWith(1, 9, 3, 4, 8)
    expect(found.owner_name).toBe('Bo')
  })

  it('keeps rentals out of what can be added', async () => {
    const { page } = await mountPage()
    expect(page().addableProducts.map(p => p.id)).toEqual([9])
  })
})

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

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = '' })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

const products = [
  { id: 1, name: 'Schuko cable 5m', sku: 'SCH-5', tracking_mode: 'bulk' },
  { id: 2, name: 'Stage box', sku: 'SB-1', tracking_mode: 'serialized' },
]
const devices = [
  { id: 10, product_id: 2, location_zone_id: 100, status: 'available', asset_tag: 'SB-001' },
  { id: 11, product_id: 2, location_zone_id: 200, status: 'available', asset_tag: 'SB-002' },
  { id: 12, product_id: 2, location_zone_id: 200, status: 'in_use', asset_tag: 'SB-003' },
]
const zones = [{ id: 100, name: 'Bin A', parent_id: null }, { id: 200, name: 'Bin B', parent_id: null }]

async function mountDialog() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const store = useInventoryStore()
  store.fetchProductStock = vi.fn(async () => ({ levels: [{ zone_id: 100, on_hand: 12 }, { zone_id: 200, on_hand: 0 }] }))
  const { default: Dialog } = await import('../../src/components/StocktakeAddDialog.vue')
  const events = { quantity: [], devices: [] }
  const refDialog = ref(null)
  const open = ref(true)
  app = createApp({
    render: () => h(Dialog, {
      ref: refDialog,
      modelValue: open.value,
      'onUpdate:modelValue': (v) => { open.value = v },
      zoneId: 200,
      zoneLabel: 'Bin B',
      products,
      devices,
      zones,
      countedHereIds: [],
      'onCount-quantity': payload => events.quantity.push(payload),
      'onCount-devices': payload => events.devices.push(payload),
    }),
  })
  app.use(pinia)
  app.use(QuasarClient.Quasar, { plugins: {} })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  const el = document.createElement('div')
  document.body.appendChild(el)
  app.mount(el)
  await flush()
  return { events, open, state: () => refDialog.value.$.setupState }
}

describe('StocktakeAddDialog', () => {
  it('adds a quantity of a product found here, and says where the system has it', async () => {
    const { events, open, state } = await mountDialog()
    expect(document.body.textContent).toContain('Add to Bin B')
    state().productId = 1
    await flush()
    expect(document.querySelector('[data-test="stock-elsewhere"]').textContent).toContain('The system has 12 in Bin A')
    state().quantity = 5
    await flush()
    document.querySelector('[data-test="save-quantity"]').click()
    await flush()
    expect(events.quantity).toHaveLength(1)
    expect(events.quantity[0]).toMatchObject({ quantity: 5, product: { id: 1 } })
    expect(open.value).toBe(false)
  })

  it('takes a sum as the quantity', async () => {
    const { events, state } = await mountDialog()
    state().productId = 1
    await flush()
    const input = document.querySelector('input[inputmode="decimal"]')
    input.value = '2x6+3'
    input.dispatchEvent(new Event('input'))
    input.focus()
    input.blur()
    await new Promise(resolve => setTimeout(resolve, 60))
    await flush()
    document.querySelector('[data-test="save-quantity"]').click()
    await flush()
    expect(events.quantity[0]).toMatchObject({ quantity: 15 })
  })

  it('will not save a quantity before one is entered', async () => {
    const { state } = await mountDialog()
    state().productId = 1
    await flush()
    expect(document.querySelector('[data-test="save-quantity"]').disabled || document.querySelector('[data-test="save-quantity"]').classList.contains('disabled')).toBe(true)
  })

  it('lists the devices of a serialized product, not the ones out on a job, and counts the ticked ones here', async () => {
    const { events, state } = await mountDialog()
    state().productId = 2
    await flush()
    expect(document.querySelector('[data-test="device-10"]')).not.toBeNull()
    expect(document.querySelector('[data-test="device-11"]')).not.toBeNull()
    expect(document.querySelector('[data-test="device-12"]')).toBeNull()
    expect(document.querySelector('[data-test="device-10"]').textContent).toContain('Now in Bin A')
    state().picked = [10]
    await flush()
    document.querySelector('[data-test="save-devices"]').click()
    await flush()
    expect(events.devices).toEqual([[{ device_id: 10, label: 'SB-001', product_id: 2, product_name: 'Stage box' }]])
  })
})

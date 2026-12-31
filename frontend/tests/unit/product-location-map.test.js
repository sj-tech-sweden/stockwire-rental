import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
const levels = [{ product_id: 1, zone_id: 2, on_hand: 40 }, { product_id: 1, zone_id: 3, on_hand: 6 }, { product_id: 9, zone_id: 3, on_hand: 1 }]
const get = vi.fn(async url => ({ data: url.endsWith('/stock-levels') ? levels : [] }))
const post = vi.fn(async () => ({ data: { on_hand: 10, out: 0, levels: [{ zone_id: 3, on_hand: 10 }] } }))
let online = true
const cache = {}
vi.mock('../../src/boot/axios', () => ({ api: { get, post, put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(async (key, value) => { cache[key] = value }), readSnapshot: vi.fn(async key => cache[key] ?? null), isOnline: () => online, queueMutation: vi.fn(),
}))
const seen = []
vi.mock('../../src/components/WarehouseMapSwitch.vue', () => ({ default: { name: 'WarehouseMapSwitch', props: ['targetZoneIds'], setup: props => () => { seen.push([...props.targetZoneIds]); return h('div') } } }))

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; online = true; for (const key of Object.keys(cache)) delete cache[key] })
async function flush() { for (let i = 0; i < 20; i += 1) { await Promise.resolve(); await nextTick() } }

async function setup() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const store = useInventoryStore()
  store.zones = [{ id: 1, name: 'Hall', parent_id: null }, { id: 2, name: 'Rack', parent_id: 1 }, { id: 3, name: 'Shelf', parent_id: 2 }]
  store.products = [{ id: 1, name: 'Cable', tracking_mode: 'bulk', on_hand_quantity: 46, out_quantity: 2 }]
  return { store, pinia }
}

describe('where a product counted by quantity is', () => {
  it('shows and highlights each location with its quantity', async () => {
    const { store, pinia } = await setup()
    const { default: Dialog } = await import('../../src/components/ProductLocationMapDialog.vue')
    const el = document.createElement('div')
    document.body.appendChild(el)
    app = createApp({ render: () => h(Dialog, { modelValue: true, product: store.products[0] }) })
    app.use(pinia).use(QuasarClient.Quasar, { plugins: {} }).use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
    for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
    app.mount(el)
    await flush()
    expect([...seen.at(-1)].sort()).toEqual([2, 3])
    expect(document.querySelector('[data-test="stock-chips"]').textContent).toContain('On the shelf: 46')
    expect(document.body.textContent).toContain('Hall / Rack / Shelf')
    expect(document.body.textContent).toContain('40')
  })

  it('follows a change made here, also offline', async () => {
    const { store } = await setup()
    await store.fetchStockLevels()
    await store.countBulkStock(1, { zone_id: 3, counted: 10 })
    expect(store.stockLevels).toEqual([levels[2], { product_id: 1, zone_id: 3, on_hand: 10 }])
    online = false
    await store.moveBulkStock(1, { from_zone_id: 3, to_zone_id: 2, quantity: 4 })
    expect(store.stockLevels.filter(l => l.product_id === 1)).toEqual([{ product_id: 1, zone_id: 3, on_hand: 6 }, { product_id: 1, zone_id: 2, on_hand: 4 }])
    expect(cache['inventory.stockLevels']).toEqual(store.stockLevels)
  })

  it('does not pass one product for all of them when they were never read', async () => {
    const { store } = await setup()
    await store.countBulkStock(1, { zone_id: 3, counted: 10 })
    expect(store.stockLevels).toEqual([])
    expect(cache['inventory.stockLevels']).toBeUndefined()
  })
})

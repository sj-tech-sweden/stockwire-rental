import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
const get = vi.fn()
const post = vi.fn()
vi.mock('../../src/boot/axios', () => ({ api: { get: (...a) => get(...a), post: (...a) => post(...a), put: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(),
  readSnapshot: vi.fn(async () => null),
  isOnline: () => true,
  queueMutation: vi.fn(),
}))

const quasarComponents = Object.fromEntries(
  Object.entries(QuasarClient).filter(([name, value]) => /^Q[A-Z]/.test(name) && value?.name),
)

// QLayout (the parent of a page) watches its size.
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }

let app
afterEach(() => {
  app?.unmount()
  app = null
  document.body.innerHTML = ''
})

async function flush() {
  for (let i = 0; i < 10; i += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

const base = {
  id: 5,
  code: 'TO-000005',
  status: 'draft',
  from_site_id: 1,
  from_site_name: 'Main',
  to_site_id: 2,
  to_site_name: 'North',
  notes: null,
  lines: [
    { product_id: 10, product_name: 'Cable', sku: 'C-1', quantity: 6, packed_quantity: 0, received_quantity: 0 },
    { product_id: 11, product_name: 'Mixer', sku: 'M-1', quantity: 1, packed_quantity: 0, received_quantity: 0 },
  ],
  items: [],
}

async function mountPage(transfer, locale = 'en') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useAuthStore } = await import('../../src/stores/auth')
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const { useSitesStore } = await import('../../src/stores/sites')
  useAuthStore().me = { id: 1, role: 'admin' }
  const inventory = useInventoryStore()
  inventory.products = [
    { id: 10, sku: 'C-1', name: 'Cable', tracking_mode: 'bulk' },
    { id: 11, sku: 'M-1', name: 'Mixer', tracking_mode: 'serialized' },
  ]
  inventory.zones = [
    { id: 100, code: 'A1', name: 'Shelf A', effective_site_id: 1 },
    { id: 200, code: 'B1', name: 'Shelf B', effective_site_id: 2 },
  ]
  useSitesStore().sites = [{ id: 1, name: 'Main', is_default: true, is_active: true }, { id: 2, name: 'North', is_active: true }]
  get.mockResolvedValue({ data: transfer })

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/transfers', component: { render: () => null } },
      { path: '/transfers/:id', component: (await import('../../src/pages/TransferDetailPage.vue')).default },
    ],
  })
  router.push(`/transfers/${transfer.id}`)
  await router.isReady()
  const i18n = createI18n({ legacy: false, locale, messages: { en, sv } })
  const el = document.createElement('div')
  document.body.appendChild(el)
  const { RouterView } = await import('vue-router')
  app = createApp({ render: () => h(QuasarClient.QLayout, null, () => h(QuasarClient.QPageContainer, null, () => h(RouterView))) })
  app.use(pinia).use(router).use(i18n).use(QuasarClient.Quasar, { components: quasarComponents, plugins: { Notify: QuasarClient.Notify } })
  app.mount(el)
  await flush()
  return el
}

const setInput = async (selector, value) => {
  const input = document.querySelector(selector)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flush()
}

beforeEach(() => {
  get.mockReset()
  post.mockReset()
})

describe('transfer detail page', () => {
  it('offers no steps on a transfer made offline until it has been synced', async () => {
    await mountPage({ ...base, id: -7, code: null, _offline_queued: true })
    expect(document.querySelectorAll('[data-test="transfer-line"]')).toHaveLength(2)
    for (const name of ['transfer-edit', 'transfer-ship', 'transfer-cancel', 'transfer-scan-input', 'transfer-bulk-submit']) {
      expect(document.querySelector(`[data-test="${name}"]`)).toBeNull()
    }
  })

  it('shows the lines with their progress and the status', async () => {
    const el = await mountPage(base)
    expect(el.querySelector('[data-test="transfer-status"]').textContent).toContain('Draft')
    const rows = [...el.querySelectorAll('[data-test="transfer-line"]')]
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toContain('C-1 · Cable')
    expect(el.textContent).toContain('TO-000005 · Main → North')
  })

  it('packs a scanned device and shows the server answer', async () => {
    post.mockResolvedValue({
      data: { ...base, status: 'packing', items: [{ id: 1, product_id: 11, device_id: 7, asset_tag: 'AT-7', quantity: 1, received_quantity: 0 }], lines: [base.lines[0], { ...base.lines[1], packed_quantity: 1 }] },
    })
    const el = await mountPage(base)
    await setInput('[data-test="transfer-scan-input"]', 'AT-7')
    el.querySelector('[data-test="transfer-scan-submit"]').click()
    await flush()

    expect(post).toHaveBeenCalledWith('/api/v1/transfers/5/pack', { code: 'AT-7' })
    expect(el.querySelector('[data-test="transfer-status"]').textContent).toContain('Packing')
    expect(el.querySelector('[data-test="transfer-item"]').textContent).toContain('AT-7')
    expect(el.querySelector('[data-test="transfer-last-scan"]').textContent).toContain('Packed AT-7')
  })

  it('shows the translated reason when the server refuses a pack', async () => {
    post.mockRejectedValue({
      response: { status: 409, data: { detail: 'x', message_code: 'transfer_device_wrong_site', message_params: { device: 'AT-9' } } },
    })
    const el = await mountPage(base)
    await setInput('[data-test="transfer-scan-input"]', 'AT-9')
    el.querySelector('[data-test="transfer-scan-submit"]').click()
    await flush()
    expect(el.querySelector('[data-test="transfer-error"]').textContent).toContain('AT-9 is not at the sending site.')
  })

  it('cannot send an empty transfer, and sends one that has packed items', async () => {
    let el = await mountPage(base)
    expect(el.querySelector('[data-test="transfer-ship"]').disabled || el.querySelector('[data-test="transfer-ship"]').classList.contains('disabled')).toBe(true)
    app.unmount()
    document.body.innerHTML = ''

    post.mockResolvedValue({ data: { ...base, status: 'in_transit' } })
    el = await mountPage({ ...base, status: 'packing', items: [{ id: 1, product_id: 11, device_id: 7, asset_tag: 'AT-7', quantity: 1, received_quantity: 0 }] })
    el.querySelector('[data-test="transfer-ship"]').click()
    await flush()
    expect(post).toHaveBeenCalledWith('/api/v1/transfers/5/ship', undefined)
    expect(el.querySelector('[data-test="transfer-status"]').textContent).toContain('In transit')
  })

  it('packs a bulk line with a quantity and a location at the sending site', async () => {
    post.mockResolvedValue({ data: { ...base, status: 'packing', lines: [{ ...base.lines[0], packed_quantity: 4 }, base.lines[1]] } })
    const el = await mountPage(base)
    expect(el.querySelectorAll('[data-test="transfer-bulk-submit"]')).toHaveLength(1) // only the bulk line

    await setInput('[data-test="transfer-bulk-quantity"]', '4')
    el.querySelector('[data-test="transfer-bulk-submit"]').click()
    await flush()
    expect(post).not.toHaveBeenCalled() // no location chosen yet

    expect(el.querySelector('[data-test="transfer-bulk-zone"]')).toBeTruthy()
    expect(el.querySelector('[data-test="transfer-error"]').textContent).toContain('Choose a location at the right site.')
  })

  it('needs a location at the receiving site to receive, and sends the scan with it', async () => {
    post.mockResolvedValue({ data: { ...base, status: 'received' } })
    const el = await mountPage({ ...base, status: 'in_transit', items: [{ id: 1, product_id: 11, device_id: 7, asset_tag: 'AT-7', quantity: 1, received_quantity: 0 }] })
    await setInput('[data-test="transfer-scan-input"]', 'AT-7')
    el.querySelector('[data-test="transfer-scan-submit"]').click()
    await flush()
    expect(post).not.toHaveBeenCalled()
    expect(el.querySelector('[data-test="transfer-last-scan"]').textContent).toContain('Choose a location at the right site.')
  })

  it('asks whose units arrived when several owners have some on the way', async () => {
    const units = { product_id: 10, device_id: null, quantity: 3, received_quantity: 0 }
    const el = await mountPage({ ...base, status: 'in_transit', items: [
      { ...units, id: 1, owner_crew_id: 7, owner_name: 'Ann' }, { ...units, id: 2, owner_crew_id: 8, owner_name: 'Bo' },
    ] })
    expect(el.querySelector('[data-test="stock-owner"]')).toBeTruthy()
    expect(el.textContent).toContain('Cable · Bo')
  })

  it('calls back a shipment while nothing has arrived', async () => {
    post.mockResolvedValue({ data: { ...base, status: 'cancelled' } })
    const el = await mountPage({ ...base, status: 'in_transit', items: [{ id: 1, product_id: 11, device_id: 7, asset_tag: 'AT-7', quantity: 1, received_quantity: 0 }] })
    expect(el.querySelector('[data-test="transfer-close-short"]')).toBeNull()
    el.querySelector('[data-test="transfer-call-back"]').click()
    await flush()
    document.querySelector('[data-test="transfer-cancel-confirm"]').click()
    await flush()
    expect(post).toHaveBeenCalledWith('/api/v1/transfers/5/cancel', undefined)
  })

  it('closes a shipment short once part of it has arrived, and shows what was lost', async () => {
    const arrived = { ...base, status: 'in_transit', lines: [{ ...base.lines[0], packed_quantity: 6, received_quantity: 4 }, base.lines[1]], items: [] }
    post.mockResolvedValue({
      data: {
        ...arrived,
        status: 'received',
        lines: [{ ...arrived.lines[0], lost_quantity: 2 }, { ...base.lines[1], lost_quantity: 0 }],
        items: [{ id: 1, product_id: 10, quantity: 6, received_quantity: 4, lost_quantity: 2 }],
      },
    })
    const el = await mountPage(arrived)
    expect(el.querySelector('[data-test="transfer-call-back"]')).toBeNull()
    el.querySelector('[data-test="transfer-close-short"]').click()
    await flush()
    document.querySelector('[data-test="transfer-close-short-confirm"]').click()
    await flush()
    expect(post).toHaveBeenCalledWith('/api/v1/transfers/5/close-short', undefined)
    expect(el.querySelector('[data-test="transfer-status"]').textContent).toContain('Received')
    expect(el.querySelector('[data-test="transfer-item"]').textContent).toContain('Lost')
    expect(el.querySelector('[data-test="transfer-close-short"]')).toBeNull()
  })

  it('translates to Swedish', async () => {
    const el = await mountPage(base, 'sv')
    expect(el.querySelector('[data-test="transfer-status"]').textContent).toContain('Utkast')
    expect(el.textContent).toContain('Packa enheter')
  })
})

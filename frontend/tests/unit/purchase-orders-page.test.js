import { createApp, h, nextTick, reactive } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

const m = vi.hoisted(() => ({ store: null }))
const order = (id, number) => ({ id, po_number: number, supplier_name: 'Thomann', status: 'draft', report_currency: 'SEK', lines: [] })

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }), useRoute: () => ({ query: {} }) }))
vi.mock('../../src/stores/auth', () => ({ useAuthStore: () => ({ canEdit: true, canSeeFinances: true }) }))
vi.mock('../../src/stores/purchasing', () => ({ usePurchasingStore: () => m.store }))
vi.mock('../../src/utils/fetch-all-pages', () => ({ fetchAllPages: async () => [] }))
vi.mock('../../src/composables/useAutoSaveForm', () => ({ useAutoSaveForm: () => ({ key: { value: 'x' }, flush: async () => {} }) }))
for (const name of ['PurchaseOrderBuilderDialog', 'EditPOLineDialog', 'AutoSaveStatus', 'UndoRedoBar', 'HistoryPanel']) {
  vi.doMock(`../../src/components/${name}.vue`, () => ({ default: { name, render: () => null } }))
}

globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }

let app
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

it('lists the orders once they are loaded, and again after a refresh', async () => {
  // The real store puts a new array in place on every load.
  m.store = reactive({
    purchaseOrders: [],
    async fetchPurchaseOrders() { this.purchaseOrders = [order(1, 'PO-000001')] },
  })
  const { default: PurchaseOrdersPage } = await import('../../src/pages/PurchaseOrdersPage.vue')
  const el = document.body.appendChild(document.createElement('div'))
  app = createApp({ render: () => h(QuasarClient.QLayout, null, () => h(QuasarClient.QPageContainer, null, () => h(PurchaseOrdersPage))) })
  app.use(QuasarClient.Quasar, { components: QuasarClient, plugins: { Notify: QuasarClient.Notify, Dialog: QuasarClient.Dialog } })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.mount(el)
  await flush()
  expect(document.body.textContent).toContain('PO-000001')

  m.store.purchaseOrders = [order(2, 'PO-000002')]
  await flush()
  expect(document.body.textContent).toContain('PO-000002')
  expect(document.body.textContent).not.toContain('PO-000001')
})

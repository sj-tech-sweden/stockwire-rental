import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(async () => ({ data: [] })), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({ cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), isOnline: () => true, queueMutation: vi.fn() }))

const quasarComponents = Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name)
const cable = { id: 1, name: 'Cable', sku: 'C', product_type: 'equipment', tracking_mode: 'bulk', total_devices: 0, on_hand_quantity: 30, out_quantity: 10 }
let app
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })

async function mountDialog(props = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const { useJobsStore } = await import('../../src/stores/jobs')
  useInventoryStore().products = [cable]
  const jobs = useJobsStore()
  jobs.jobs = [{ id: 7, status: 'confirmed', start_date: '2027-02-01', end_date: '2027-02-03' }]
  jobs.requirements = [{ id: 1, job_id: 7, product_id: 1, quantity_required: 12, quantity_picked: 0 }]
  const { default: Dialog } = await import('../../src/components/JobProductRequirementDialog.vue')
  const el = document.createElement('div')
  document.body.appendChild(el)
  const dialog = ref(null)
  app = createApp({ render: () => h(Dialog, { modelValue: false, rows: [], products: [cable], ...props, ref: dialog }) })
  app.use(pinia)
  app.use(QuasarClient.Quasar, {})
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, component] of quasarComponents) app.component(name, component)
  app.mount(el)
  await nextTick()
  return dialog.value.$.setupState
}

describe('how many of a product counted by quantity a job can get', () => {
  it('is what is on the shelf when the job has no dates', async () => {
    const state = await mountDialog()
    expect(state.productTotalCount(cable)).toBe(40)
    expect(state.productAvailableConfirmedOnly(cable)).toBe(30)
  })

  it('is all units except those other jobs need on the same dates', async () => {
    const same = await mountDialog({ startDate: '2027-02-02', endDate: '2027-02-04' })
    expect(same.productAvailableConfirmedOnly(cable)).toBe(28)
    app.unmount()
    const later = await mountDialog({ startDate: '2027-03-02', endDate: '2027-03-04' })
    expect(later.productAvailableConfirmedOnly(cable)).toBe(40)
  })
})

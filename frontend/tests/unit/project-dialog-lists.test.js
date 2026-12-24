import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import { useCompaniesStore } from '../../src/stores/companies'
import { useVenuesStore } from '../../src/stores/venues'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(async () => ({ data: [] })), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({ cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), isOnline: () => true, queueMutation: vi.fn() }))
globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.scrollTo ||= () => {}

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })
const settle = async () => { await new Promise(resolve => setTimeout(resolve, 60)); await nextTick() }

it('the customer and venue lists of a project show what matches the typed text', async () => {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { default: ProjectDialog } = await import('../../src/components/ProjectDialog.vue')
  app = createApp({ render: () => h(ProjectDialog, { modelValue: true }) })
  app.use(pinia)
  app.use(QuasarClient.Quasar, { plugins: {} })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, component] of Object.entries(quasarComponents)) app.component(name, component)
  app.mount(document.body.appendChild(document.createElement('div')))
  await settle()
  useCompaniesStore().companies = [{ id: 1, name: 'Malmö Live' }, { id: 2, name: 'Nordic Sound' }]
  useVenuesStore().venues = [{ id: 3, name: 'Arena North' }, { id: 4, name: 'City Hall' }]
  await settle()

  for (const [label, typed, found] of [['Customer', 'malmo', 'Malmö Live'], ['Venue', 'hall', 'City Hall']]) {
    const input = [...document.querySelectorAll('.q-field')].find(one => one.querySelector('.q-field__label')?.textContent === label).querySelector('input')
    input.focus()
    input.value = typed
    input.dispatchEvent(new Event('input'))
    await vi.waitFor(() => expect([...document.querySelectorAll('[role="option"]')].map(one => one.textContent.trim())).toEqual([found]))
    document.querySelector('[role="option"]').click()
    await settle()
    expect(input.value || input.closest('.q-field').textContent).toContain(found)
  }
})

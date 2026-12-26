import { createPinia, setActivePinia } from 'pinia'
import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), put: vi.fn() } }))

import { api } from '../../src/boot/axios'
import SettingsModulesTab from '../../src/components/settings/SettingsModulesTab.vue'
import en from '../../src/i18n/locales/en'
import { useAuthStore } from '../../src/stores/auth'

Element.prototype.scrollTo ??= () => {}

const USERS = [
  { id: 1, full_name: 'Alex', role: 'admin' },
  { id: 2, full_name: 'Erik', role: 'warehouse' },
]
const RULES = { disabled: ['displays'], roles: { warehouse: { crew: false, displays: true } }, users: { 2: { crew: true } } }

let app
let el
function mount(props) {
  el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(SettingsModulesTab, props) })
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().me = USERS[0]
  app.use(pinia)
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.use(QuasarClient.Quasar, { components: Object.fromEntries(Object.entries(QuasarClient).filter(([name]) => /^Q[A-Z]/.test(name))) })
  app.mount(el)
}
const row = key => el.querySelector(`[data-test="module-${key}"]`)
const button = (parent, text) => [...parent.querySelectorAll('button')].find(item => item.textContent.trim() === text)
const chosen = key => row(key).querySelector('[aria-pressed="true"]').textContent.trim()

beforeEach(() => {
  localStorage.clear()
  api.get.mockImplementation(async url => ({ data: url.endsWith('/rules') ? RULES : USERS }))
  api.put.mockResolvedValue({ data: RULES })
})
afterEach(() => {
  app?.unmount()
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

it('tells which roles and users differ from the setting for everyone', async () => {
  mount()
  await vi.waitFor(() => expect(el.textContent).toContain('On for: Erik'))
  const item = key => row(key).closest('.q-item').textContent
  expect(item('crew')).toContain('Off for: Warehouse')
  expect(item('displays')).toContain('On for: Warehouse')
  expect(item('finance')).not.toContain(' for: ')
})

it('saves a setting for the chosen role, and shows what counts without one', async () => {
  mount()
  await vi.waitFor(() => expect(row('crew')).toBeTruthy())
  button(el, 'Role').click()
  await nextTick()
  expect(chosen('crew')).toBe('Off')
  expect(chosen('finance')).toBe('Standard (on)')
  expect(button(row('displays'), 'Standard (off)')).toBeTruthy()
  button(row('crew'), 'Standard (on)').click()
  expect(api.put).toHaveBeenCalledWith('/api/v1/settings/modules/roles/warehouse/crew', { enabled: null })
})

it('saves a setting for the chosen user, who follows the role without one', async () => {
  mount()
  await vi.waitFor(() => expect(el.textContent).toContain('On for: Erik'))
  button(el, 'User').click()
  await nextTick()
  expect(row('crew')).toBe(null)
  document.querySelector('.q-select input').click()
  await vi.waitFor(() => expect(document.querySelectorAll('.q-menu .q-item').length).toBe(2))
  document.querySelectorAll('.q-menu .q-item')[1].click()
  await vi.waitFor(() => expect(row('crew')).toBeTruthy())
  expect(chosen('crew')).toBe('On')
  expect(chosen('displays')).toBe('Standard (on)')
  button(row('finance'), 'Off').click()
  expect(api.put).toHaveBeenCalledWith('/api/v1/settings/modules/users/2/finance', { enabled: false })
})

it('has only the choice for everyone in the first start guide', async () => {
  mount({ guide: true })
  await vi.waitFor(() => expect(row('crew')).toBeTruthy())
  expect(button(el, 'Role')).toBe(undefined)
})

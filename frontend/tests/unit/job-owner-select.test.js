import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import JobOwnerSelect from '../../src/components/JobOwnerSelect.vue'
import en from '../../src/i18n/locales/en'
import { useAuthStore } from '../../src/stores/auth'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
const get = vi.fn()
vi.mock('../../src/boot/axios', () => ({ api: { get: (...a) => get(...a) }, publicApi: {} }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(),
  readSnapshot: vi.fn(async () => null),
  isOnline: () => true,
  queueMutation: vi.fn(),
}))

const USERS = [
  { id: 1, full_name: 'Zoe', email: 'zoe@example.com', is_active: true },
  { id: 2, full_name: '', email: 'adam@example.com', is_active: true },
  { id: 3, full_name: 'Left Last Year', email: 'left@example.com', is_active: false },
]

// jsdom has no scrolling, which the opened list uses.
Element.prototype.scrollTo ??= () => {}

let app
beforeEach(() => {
  get.mockReset()
  get.mockResolvedValue({ data: USERS })
  setActivePinia(createPinia())
})
afterEach(() => {
  app?.unmount()
  document.body.innerHTML = ''
})

async function settle() {
  for (let i = 0; i < 10; i += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

async function mount(props = {}) {
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(JobOwnerSelect, props) })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.use(QuasarClient.Quasar, { components: { QSelect: QuasarClient.QSelect } })
  app.mount(el)
  await settle()
  return el
}

async function optionLabels(el) {
  el.querySelector('input').click()
  await settle()
  await vi.waitFor(() => expect(document.querySelector('[role="option"]')).not.toBeNull())
  return [...document.querySelectorAll('[role="option"]')].map(option => option.textContent.trim())
}

it('offers the active users by name', async () => {
  const el = await mount()
  expect(await optionLabels(el)).toEqual(['adam@example.com', 'Zoe'])
})

it('still names an owner who has left', async () => {
  const el = await mount({ modelValue: 3 })
  expect(el.querySelector('input').value).toBe('Left Last Year')
})

it('uses the list that is already loaded', async () => {
  useAuthStore().users = USERS
  await mount()
  expect(get).not.toHaveBeenCalled()
})

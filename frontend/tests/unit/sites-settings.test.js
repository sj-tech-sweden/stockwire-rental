import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
const get = vi.fn()
const post = vi.fn()
const put = vi.fn()
const del = vi.fn()
vi.mock('../../src/boot/axios', () => ({
  api: { get: (...a) => get(...a), post: (...a) => post(...a), put: (...a) => put(...a), delete: (...a) => del(...a) },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(),
  readSnapshot: vi.fn(async () => null),
  isOnline: () => true,
  queueMutation: vi.fn(),
}))

const quasarComponents = Object.fromEntries(
  Object.entries(QuasarClient).filter(([name, value]) => /^Q[A-Z]/.test(name) && value?.name),
)

let app
afterEach(() => {
  app?.unmount()
  app = null
  document.body.innerHTML = ''
})

async function flush() {
  for (let i = 0; i < 8; i += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

async function mountSettings(locale = 'en') {
  const SitesSettings = (await import('../../src/components/SitesSettings.vue')).default
  const i18n = createI18n({ legacy: false, locale, messages: { en, sv } })
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(SitesSettings) })
  app.use(createPinia()).use(i18n).use(QuasarClient.Quasar, { components: quasarComponents })
  app.mount(el)
  await flush()
  return el
}

const sites = [
  { id: 1, code: 'MAIN', name: 'Main warehouse', is_default: true, is_active: true, zone_count: 4, mqtt_warehouse_id: null },
  { id: 2, code: 'N', name: 'North', is_default: false, is_active: true, zone_count: 1, mqtt_warehouse_id: 'north' },
]

beforeEach(() => {
  setActivePinia(createPinia())
  for (const mock of [get, post, put, del]) mock.mockReset()
  get.mockResolvedValue({ data: sites })
})

describe('sites settings', () => {
  it('lists the sites with their default badge, LED id and location count', async () => {
    const el = await mountSettings()
    const rows = [...el.querySelectorAll('tbody tr')]
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toContain('Main warehouse')
    expect(rows[0].textContent).toContain('Default')
    expect(rows[1].textContent).toContain('north')
    expect(get).toHaveBeenCalledWith('/api/v1/sites')
  })

  it('does not let the default site be deleted', async () => {
    const el = await mountSettings()
    const buttons = el.querySelectorAll('[data-test="site-delete"]')
    expect(buttons[0].disabled || buttons[0].classList.contains('disabled')).toBe(true)
    expect(buttons[1].disabled || buttons[1].classList.contains('disabled')).toBe(false)
  })

  it('creates a site from the dialog and reloads the list', async () => {
    post.mockResolvedValue({ data: {} })
    const el = await mountSettings()
    el.querySelector('[data-test="site-new"]').click()
    await flush()

    const inputs = [...document.querySelectorAll('.q-dialog input[type="text"]')]
    inputs[0].value = 'South'
    inputs[0].dispatchEvent(new Event('input'))
    inputs[1].value = 'S'
    inputs[1].dispatchEvent(new Event('input'))
    await flush()
    document.querySelector('[data-test="site-save"]').click()
    await flush()

    expect(post).toHaveBeenCalledWith('/api/v1/sites', expect.objectContaining({ name: 'South', code: 'S', is_default: false, mqtt_warehouse_id: null }))
    expect(get).toHaveBeenCalledTimes(2)
  })

  it('asks before deleting and then deletes the site', async () => {
    del.mockResolvedValue({})
    const el = await mountSettings()
    el.querySelectorAll('[data-test="site-delete"]')[1].click()
    await flush()
    expect(document.body.textContent).toContain('Delete the site North?')
    expect(del).not.toHaveBeenCalled()

    document.querySelector('[data-test="site-delete-confirm"]').click()
    await flush()
    expect(del).toHaveBeenCalledWith('/api/v1/sites/2')
  })

  it('translates to Swedish', async () => {
    const el = await mountSettings('sv')
    expect(el.textContent).toContain('Ett lagerställe är ett fysiskt lager')
    expect(el.textContent).toContain('Standard')
  })
})

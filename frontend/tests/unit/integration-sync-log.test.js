import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { createPinia } from 'pinia'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
const get = vi.fn()
vi.mock('../../src/boot/axios', () => ({ api: { get: (...args) => get(...args) } }))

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

async function mountLog(locale = 'en') {
  const IntegrationSyncLog = (await import('../../src/components/IntegrationSyncLog.vue')).default
  const i18n = createI18n({ legacy: false, locale, messages: { en, sv } })
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(IntegrationSyncLog) })
  app.use(createPinia())
  app.use(i18n).use(QuasarClient.Quasar, { components: quasarComponents })
  app.mount(el)
  await flush()
  return el
}

const items = [
  { id: 3, system: 'fx', direction: 'inbound', entity_type: 'rates', operation: 'update', status: 'failed', error_message: 'Could not fetch FX rates from the provider', created_at: '2026-12-28T10:00:00Z' },
  { id: 2, system: 'vendor_catalog', direction: 'inbound', entity_type: 'catalog', operation: 'update', status: 'success', error_message: null, created_at: '2026-12-28T09:00:00Z' },
  { id: 1, system: 'twenty', direction: 'outbound', entity_type: 'job', operation: 'create', status: 'success', error_message: null, created_at: '2026-12-28T08:00:00Z' },
]
const systems = [
  { system: 'fx', success: 4, failed: 1, last_success_at: '2026-12-27T10:00:00Z', last_failure_at: '2026-12-28T10:00:00Z' },
  { system: 'twenty', success: 9, failed: 0, last_success_at: '2026-12-28T08:00:00Z', last_failure_at: null },
]

beforeEach(() => {
  get.mockReset()
  get.mockImplementation(async url =>
    url.endsWith('/systems') ? { data: systems } : { data: { items, total: 3, skip: 0, limit: 25, has_more: false } },
  )
})

describe('integration sync log', () => {
  it('lists the attempts of every system with their status and error, and a card per system', async () => {
    const el = await mountLog()

    const text = el.textContent
    expect(text).toContain('Vendor catalog')
    expect(text).toContain('FX rates')
    expect(text).toContain('Outbound')
    expect(text).toContain('Inbound')
    expect(text).toContain('Could not fetch FX rates from the provider')
    expect(text).toContain('Success')
    expect(text).toContain('Last failure')
    expect(el.querySelectorAll('tbody tr')).toHaveLength(3)
    expect(get).toHaveBeenCalledWith('/api/v1/integrations/sync-log', { params: { skip: 0, limit: 25 } })
  })

  it('asks for one system when its card is clicked', async () => {
    const el = await mountLog()
    get.mockClear()

    const card = [...el.querySelectorAll('.q-card')].find(node => node.textContent.includes('Twenty'))
    card.click()
    await flush()

    expect(get).toHaveBeenCalledWith('/api/v1/integrations/sync-log', { params: { skip: 0, limit: 25, system: 'twenty' } })
  })

  it('shows a message when the log cannot be loaded', async () => {
    get.mockRejectedValue(new Error('403'))
    const el = await mountLog()

    expect(el.querySelector('[data-testid="sync-log-error"]').textContent).toContain('Could not load the sync log.')
  })

  it('shows an empty state and translates to Swedish', async () => {
    get.mockImplementation(async url =>
      url.endsWith('/systems') ? { data: [] } : { data: { items: [], total: 0, skip: 0, limit: 25, has_more: false } },
    )
    const el = await mountLog('sv')

    expect(el.textContent).toContain('Inga synkförsök ännu.')
    expect(el.textContent).toContain('Varje synkförsök för varje integration')
  })

  it('shows a pending attempt as pending, not as a success', async () => {
    get.mockImplementation(async url =>
      url.endsWith('/systems')
        ? { data: [] }
        : { data: { items: [{ ...items[2], id: 9, status: 'pending' }], total: 1, skip: 0, limit: 25, has_more: false } },
    )
    const el = await mountLog()

    const badge = el.querySelector('tbody .ec-chip')
    expect(badge.textContent).toContain('Pending')
    expect(badge.className).not.toContain('ec-chip--success')
  })

  it('keeps the newest answer when an older request finishes later', async () => {
    const el = await mountLog()
    let releaseSlow
    let logCalls = 0
    get.mockImplementation(url => {
      if (url.endsWith('/systems')) return Promise.resolve({ data: [] })
      logCalls += 1
      if (logCalls === 1) return new Promise(resolve => { releaseSlow = () => resolve({ data: { items: [items[0]], total: 1 } }) })
      return Promise.resolve({ data: { items: [items[2]], total: 1 } })
    })

    const toggle = label => [...el.querySelectorAll('[data-testid="sync-log-status"] button')].find(node => node.textContent.trim() === label)
    toggle('Failed').click() // slow
    await flush()
    toggle('Success').click() // newer, answers first
    await flush()
    releaseSlow()
    await flush()

    expect(el.querySelectorAll('tbody tr')).toHaveLength(1)
    expect(el.querySelector('tbody').textContent).toContain('Twenty')
    expect(el.querySelector('tbody').textContent).not.toContain('FX rates')
  })
})

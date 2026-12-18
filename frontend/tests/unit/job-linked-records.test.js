import { createApp, h, nextTick } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

// The client build of Quasar for jsdom, for the component too.
vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), post: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => true,
  cacheSnapshot: async () => {},
  readSnapshot: async () => null,
  queueMutation: async () => {},
  listQueuedMutations: async () => [],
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
  for (let i = 0; i < 6; i += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

async function mountPanel(props, locale = 'en') {
  const JobLinkedRecords = (await import('../../src/components/JobLinkedRecords.vue')).default
  const i18n = createI18n({ legacy: false, locale, messages: { en, sv } })
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(JobLinkedRecords, props) })
  app.use(createPinia()).use(i18n).use(QuasarClient.Quasar, { components: quasarComponents, plugins: { Notify: QuasarClient.Notify } })
  app.mount(el)
  await flush()
  return el
}

const records = [
  { system: 'twenty', instance_id: '', external_id: 'opp-1', last_synced_at: '2026-12-20T10:00:00Z', origin: 'sync' },
  { system: 'productionplanner', instance_id: '', external_id: 'pp-9', last_synced_at: null, origin: 'sync' },
  { system: 'eventory', instance_id: 'inst-a', external_id: 'ev-1', last_synced_at: null, origin: 'sync' },
  { system: 'stagewire', instance_id: '', external_id: 'sw-5', last_synced_at: null, origin: 'app' },
]

describe('job linked records', () => {
  it('lists every system with its id, the instance name and an app badge', async () => {
    const el = await mountPanel({ records, twentyBaseUrl: 'https://crm.example.com', instanceLabels: { 'inst-a': 'Main warehouse' } })

    const text = el.textContent
    expect(text).toContain('Linked records')
    expect(text).toContain('Twenty')
    expect(text).toContain('opp-1')
    expect(text).toContain('ProductionPlanner')
    expect(text).toContain('Eventory · Main warehouse')
    expect(text).toContain('Stagewire')
    expect(text).toContain('Other app')
  })

  it('links only the records that have a page to open', async () => {
    const el = await mountPanel({ records, twentyBaseUrl: 'https://crm.example.com' })

    const hrefs = [...el.querySelectorAll('a[href]')].map(node => node.getAttribute('href'))
    expect(hrefs).toContain('https://crm.example.com/object/opportunity/opp-1')
    expect(hrefs).toContain('https://app.productionplanner.io/projects/pp-9')
    expect(hrefs).toHaveLength(2)
  })

  it('does not guess the Twenty host before its base URL is known', async () => {
    const el = await mountPanel({ records: records.slice(0, 1), twentyBaseUrl: '' })
    expect(el.querySelectorAll('a[href]')).toHaveLength(0)
    expect(el.textContent).toContain('opp-1')
  })

  it('renders nothing when the job has no links', async () => {
    const el = await mountPanel({ records: [] })
    expect(el.querySelector('[data-testid="job-linked-records"]')).toBeNull()
  })

  it('names the Twenty rental instance and translates to Swedish', async () => {
    const el = await mountPanel(
      { records: [{ system: 'twenty', instance_id: 'rental', external_id: 'r-1', last_synced_at: null, origin: 'sync' }] },
      'sv',
    )
    expect(el.textContent).toContain('Kopplade poster')
    expect(el.textContent).toContain('Twenty · Uthyrning')
  })
})

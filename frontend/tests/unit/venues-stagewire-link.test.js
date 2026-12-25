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
vi.mock('../../src/boot/axios', () => ({ api: { get: (...a) => get(...a) } }))
let online = true
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(),
  readSnapshot: vi.fn(async () => null),
  isOnline: () => online,
  queueMutation: vi.fn(),
}))
let grid = false
vi.mock('../../src/composables/useCompactGrid', async () => {
  const { computed } = await import('vue')
  return { useCompactGrid: () => computed(() => grid) }
})
vi.mock('../../src/components/VenueDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('../../src/components/VenueDeleteDialog.vue', () => ({ default: { render: () => null } }))

const quasarComponents = Object.fromEntries(
  Object.entries(QuasarClient).filter(([name, value]) => /^Q[A-Z]/.test(name) && value?.name),
)
// QLayout (the parent of a page) watches its size.
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }

const LINKS = '/api/v1/settings/integrations/stagewire/venue-links'
const URL = 'https://stagewire.example.com/venues/abc/base-rig'
const venues = [{ id: 7, name: 'Arena' }, { id: 8, name: 'Club' }]

let app
beforeEach(() => {
  online = true
  grid = false
  get.mockReset()
  get.mockImplementation(async (url) => ({
    data: url === LINKS
      ? [{ venue_id: 7, name: 'Arena', url: URL }]
      : { items: venues, total: 2, has_more: false },
  }))
})
afterEach(() => {
  app?.unmount()
  app = null
  document.body.innerHTML = ''
})

async function mountPage(role) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useAuthStore } = await import('../../src/stores/auth')
  useAuthStore().me = { id: 1, role }
  const { default: Page } = await import('../../src/pages/VenuesPage.vue')
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: Page }] })
  await router.push('/venues')
  app = createApp({ render: () => h(QuasarClient.QLayout, () => h(QuasarClient.QPageContainer, () => h(Page))) })
  app.use(pinia).use(router)
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  app.use(QuasarClient.Quasar, { components: quasarComponents })
  app.mount(document.body.appendChild(document.createElement('div')))
  await vi.waitFor(() => expect(document.body.textContent).toContain('Club'))
  for (let i = 0; i < 10; i += 1) await nextTick()
}

const links = () => [...document.querySelectorAll('a')].filter(a => a.textContent.includes(en.jobs.openInStagewire))

describe('Open in Stagewire on venues', () => {
  it.each([
    ['admin', false], ['admin', true], ['viewer', false], ['viewer', true],
  ])('shows it on the linked venue only (%s, cards: %s)', async (role, cards) => {
    grid = cards
    await mountPage(role)
    expect(links().map(a => a.getAttribute('href'))).toEqual([URL])
    // Only someone who can edit gets the edit buttons, one per venue.
    expect(document.querySelectorAll(`[aria-label="${en.app.actions.edit}"]`).length).toBe(role === 'admin' ? 2 : 0)
  })

  it('still shows the venues when the links fail', async () => {
    const answer = get.getMockImplementation()
    get.mockImplementation(async (url) => { if (url === LINKS) throw new Error('no'); return answer(url) })
    await mountPage('admin')
    expect(links()).toEqual([])
  })

  it('does not ask for links offline', async () => {
    online = false
    setActivePinia(createPinia())
    const { useVenuesStore } = await import('../../src/stores/venues')
    await useVenuesStore().fetchStagewireUrls()
    expect(get).not.toHaveBeenCalled()
  })
})

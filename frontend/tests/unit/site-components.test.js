import { createApp, h, nextTick, reactive } from 'vue'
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
vi.mock('../../src/boot/axios', () => ({ api: { get: (...a) => get(...a), post: (...a) => post(...a), put: (...a) => put(...a), delete: vi.fn() } }))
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
  for (let i = 0; i < 10; i += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

async function mountComponent(component, props, { sites = [], locale = 'en', notify = false } = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useSitesStore } = await import('../../src/stores/sites')
  useSitesStore().sites = sites
  get.mockResolvedValue({ data: sites })
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(component, props) })
  app.use(pinia).use(createI18n({ legacy: false, locale, messages: { en, sv } })).use(QuasarClient.Quasar, { components: quasarComponents, directives: { Ripple: QuasarClient.Ripple }, plugins: notify ? { Notify: QuasarClient.Notify } : {} })
  app.mount(el)
  await flush()
  return el
}

const ONE = [{ id: 1, name: 'Main', is_default: true, is_active: true }]
const TWO = [...ONE, { id: 2, name: 'North', is_active: true }]

beforeEach(() => {
  get.mockReset()
  post.mockReset()
  put.mockReset()
  put.mockResolvedValue({ data: {} })
})

describe('shortage site hints', () => {
  it('names the other sites that have some free', async () => {
    const { default: ShortageSiteHints } = await import('../../src/components/ShortageSiteHints.vue')
    const el = await mountComponent(ShortageSiteHints, { hints: [{ site_id: 2, site_name: 'North', available_quantity: 3 }, { site_id: 3, site_name: 'South', available_quantity: 1 }] })
    const chips = [...el.querySelectorAll('[data-test="shortage-site-chip"]')]
    expect(chips).toHaveLength(2)
    expect(chips[0].textContent).toContain('North: 3 free')
    expect(chips[1].textContent).toContain('South: 1 free')
  })

  it('shows nothing when no other site has any', async () => {
    const { default: ShortageSiteHints } = await import('../../src/components/ShortageSiteHints.vue')
    const el = await mountComponent(ShortageSiteHints, { hints: [] })
    expect(el.querySelector('[data-test="shortage-other-sites"]')).toBeNull()
  })
})

describe('zone dialog site choice', () => {
  // The dialog fills its form when it opens, so mount it closed and then open it.
  const open = async (zone, sites, extra = {}) => {
    const { default: ZoneDialog } = await import('../../src/components/ZoneDialog.vue')
    const state = reactive({ open: false })
    const el = await mountComponent({ render: () => h(ZoneDialog, { modelValue: state.open, zone }) }, {}, { sites, ...extra })
    state.open = true
    await flush()
    return el
  }

  it('lets a top-level location pick its site when there are several', async () => {
    await open({ id: 9, code: 'A', name: 'Shelf', parent_id: null, site_id: 2, is_active: true }, TWO)
    expect(document.querySelector('[data-test="zone-site"]')).toBeTruthy()
  })

  it('hides the choice with a single site and for a sub-location', async () => {
    await open({ id: 9, code: 'A', name: 'Shelf', parent_id: null, site_id: 1, is_active: true }, ONE)
    expect(document.querySelector('[data-test="zone-site"]')).toBeNull()
    app.unmount()
    document.body.innerHTML = ''
    await open({ id: 9, code: 'A', name: 'Shelf', parent_id: 4, site_id: null, is_active: true }, TWO)
    expect(document.querySelector('[data-test="zone-site"]')).toBeNull()
  })

  it('sends the chosen site when it saves a top-level location', async () => {
    const zone = { id: 9, code: 'A', name: 'Shelf', parent_id: null, site_id: 2, is_active: true }
    await open(zone, TWO, { notify: true })
    const save = [...document.querySelectorAll('button')].find(button => button.textContent.includes('Save'))
    save.click()
    await new Promise(resolve => setTimeout(resolve, 100))
    await flush()
    expect(put).toHaveBeenCalledTimes(1)
    expect(put.mock.calls[0][0]).toBe('/api/v1/inventory/zones/9')
    expect(put.mock.calls[0][1].site_id).toBe(2)
  })
})

describe('zone dialog position of a new location', () => {
  const room = (id, over = {}) => ({ id, code: `W${id}`, name: `W${id}`, zone_type: 'warehouse', parent_id: null, site_id: 1, effective_site_id: 1, pos_x: 0, pos_y: 0, pos_z: 0, map_width: 1000, map_depth: 800, map_height: 300, rotation: 0, ...over })
  const open = async () => {
    const { default: ZoneDialog } = await import('../../src/components/ZoneDialog.vue')
    const state = reactive({ open: false })
    let dialog
    await mountComponent({ render: () => h(ZoneDialog, { ref: (el) => { dialog = el }, modelValue: state.open, zone: null }) }, {}, { sites: ONE })
    const { useInventoryStore } = await import('../../src/stores/inventory')
    useInventoryStore().zones = [room(1), room(2, { pos_x: 1200, pos_y: 40 })]
    state.open = true
    await flush()
    return dialog.$.setupState.form
  }

  it('is beside the others, or in the parent once one is chosen', async () => {
    const form = await open()
    expect([form.pos_x, form.pos_y]).toEqual([2400, 0])
    form.parent_id = 2
    await flush()
    expect([form.pos_x, form.pos_y]).toEqual([1200, 40])
    form.parent_id = null
    await flush()
    expect([form.pos_x, form.pos_y]).toEqual([2400, 0])
  })

  it('fits a floor, stairs and an elevator to the building', async () => {
    const form = await open()
    const usual = [form.map_width, form.map_depth, form.map_height]
    form.parent_id = 2
    form.zone_type = 'floor'
    await flush()
    expect([form.pos_x, form.pos_z]).toEqual([1200, 300])
    form.zone_type = 'stairs'
    await flush()
    expect([form.pos_z, form.map_width, form.map_height]).toEqual([0, 120, 300])
    form.zone_type = 'rack'
    await flush()
    expect([form.map_width, form.map_depth, form.map_height]).toEqual(usual)
  })

  it('keeps a number that was typed', async () => {
    const form = await open()
    form.pos_x = 5000
    form.parent_id = 2
    await flush()
    expect([form.pos_x, form.pos_y]).toEqual([5000, 40])
  })
})

describe('job site picker', () => {
  const pick = async (modelValue, sites, onUpdate = vi.fn()) => {
    const { default: JobSiteSelect } = await import('../../src/components/JobSiteSelect.vue')
    return mountComponent(JobSiteSelect, { modelValue, 'onUpdate:modelValue': onUpdate }, { sites })
  }

  it('is hidden until there is more than one site', async () => {
    const el = await pick(null, ONE)
    expect(el.querySelector('[data-test="job-site"]')).toBeNull()
  })

  it('shows the job\'s site, or the default when it has none', async () => {
    let el = await pick(2, TWO)
    expect(el.textContent).toContain('North')
    app.unmount()
    document.body.innerHTML = ''
    el = await pick(null, TWO)
    expect(el.textContent).toContain('Default site')
  })
})

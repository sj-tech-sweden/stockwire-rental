import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import { Quasar } from 'quasar/dist/quasar.client.js'
import { createI18n } from 'vue-i18n'
import { createRouter, createMemoryHistory } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import en from '../../src/i18n/locales/en'

let state
let meFails = false
const dashboard = {
  packing_today: [], this_week: [], case_alerts: [], returns_due: [], shortages: [], live_activity: [],
  system_health: 'ok',
  inventory_counts: { products: 4, devices: 9, checkedOut: 2, available: 5, inUse: 2, maintenance: 1 },
  jobs_overview: { draft: 0, confirmed: 1, inProgress: 0, completed: 0, active: 1 },
  low_availability: [],
  crew: { total: 1, members: [{ id: 1, name: 'Ada Crew', skills: [] }] },
  led: { onlineControllers: 0, highlights: [] },
}

vi.mock('../../src/boot/axios', () => ({
  api: {
    get: vi.fn(async (url) => {
      if (url === '/api/v1/displays/me') {
        if (meFails) throw Object.assign(new Error('Network Error'), { response: undefined })
        return { data: state }
      }
      if (url === '/api/v1/displays/me/dashboard') return { data: dashboard }
      if (url === '/api/v1/displays/me/packing') return { data: null }
      throw new Error('unexpected ' + url)
    }),
    post: vi.fn(async () => ({ data: {} })),
  },
}))
vi.mock('../../src/services/realtime/client', () => ({
  isRealtimeOpen: () => true,
  reconnectRealtime: () => {},
  subscribeRealtime: () => () => {},
  subscribeRoom: () => () => {},
}))
vi.mock('qrcode', () => ({ default: { toDataURL: async () => 'data:x' } }))

async function render() {
  window.localStorage.setItem('sw_display_token', 'dsp_test')
  const DisplayPage = (await import('../../src/pages/DisplayPage.vue')).default
  const i18n = createI18n({ legacy: false, locale: 'en', messages: { en } })
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { render: () => null } }] })
  const el = document.createElement('div')
  document.body.appendChild(el)
  const app = createApp({ render: () => h(DisplayPage) })
  app.use(createPinia()).use(i18n).use(router).use(Quasar)
  app.mount(el)
  await new Promise(resolve => setTimeout(resolve, 300))
  return { el, app }
}

afterEach(() => {
  window.localStorage.clear()
  document.body.innerHTML = ''
})

describe('display page', () => {
  it('shows the assigned preset, including widgets that come from server data', async () => {
    state = {
      display: {
        id: 1, name: 'Lager TV', mode: 'general', job_id: null, preset_name: 'Floor', options: {},
        layout: [
          { id: 'inventory_counts', visible: true, span: 'wide' },
          { id: 'jobs_overview', visible: true, span: 'compact' },
          { id: 'packing_today', visible: false, span: 'full' },
        ],
      },
      job_code: null,
      packing_session_id: null,
    }
    const { el, app } = await render()
    expect(el.textContent).toContain('Lager TV')
    expect(el.textContent).toContain('Floor')
    expect(el.textContent).toContain('Inventory overview')
    expect(el.textContent).toContain('Jobs overview')
    expect(el.textContent).not.toContain('Packing today')
    app.unmount()
  })

  it('says so when the server cannot be reached, instead of an empty screen', async () => {
    meFails = true
    state = null
    const { el, app } = await render()
    expect(el.textContent).toContain('Cannot reach the server. Retrying…')
    meFails = false
    app.unmount()
  })

  it('keeps crew names off screens that have not opted in', async () => {
    state = {
      display: {
        id: 3, name: 'Hall TV', mode: 'general', job_id: null, options: { show_crew: false },
        layout: [{ id: 'crew_availability', visible: true, span: 'compact' }, { id: 'system_health', visible: true, span: 'compact' }],
      },
      job_code: null,
      packing_session_id: null,
    }
    const { el, app } = await render()
    expect(el.textContent).not.toContain('Ada Crew')
    expect(el.textContent).toContain('Backend health')
    app.unmount()
  })

  it('shows crew on a screen that opted in', async () => {
    state = {
      display: {
        id: 4, name: 'Office TV', mode: 'general', job_id: null, options: { show_crew: true },
        layout: [{ id: 'crew_availability', visible: true, span: 'compact' }],
      },
      job_code: null,
      packing_session_id: null,
    }
    const { el, app } = await render()
    expect(el.textContent).toContain('Ada Crew')
    app.unmount()
  })

  it('explains an empty preset instead of showing a blank screen', async () => {
    state = { display: { id: 2, name: 'Empty', mode: 'general', job_id: null, options: {}, layout: [] }, job_code: null, packing_session_id: null }
    const { el, app } = await render()
    expect(el.textContent).toContain('No widgets are assigned to this screen.')
    app.unmount()
  })
})

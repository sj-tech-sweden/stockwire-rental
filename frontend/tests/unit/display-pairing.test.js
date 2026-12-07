import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createRouter, createMemoryHistory } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import en from '../../src/i18n/locales/en'

const calls = []
vi.mock('../../src/boot/axios', () => ({
  api: {
    get: vi.fn(async (url) => {
      calls.push(['get', url])
      if (url.startsWith('/api/v1/displays/pairings/')) {
        return { data: { status: 'claimed', token: 'dsp_new', display_id: 7 } }
      }
      if (url === '/api/v1/displays/me') {
        return { data: { display: { id: 7, name: 'Paired', mode: 'general', job_id: null, options: {}, layout: [] }, job_code: null, packing_session_id: null } }
      }
      if (url === '/api/v1/displays/me/dashboard') {
        return { data: { packing_today: [], this_week: [], case_alerts: [], returns_due: [], shortages: [], live_activity: [], system_health: 'ok', inventory_counts: {}, jobs_overview: {}, low_availability: [], crew: { total: 0, members: [] }, led: {} } }
      }
      throw new Error('unexpected ' + url)
    }),
    post: vi.fn(async (url) => {
      calls.push(['post', url])
      if (url === '/api/v1/displays/pairings') {
        return { data: { pairing_id: 'p1', secret: 'sec-secret', code: '123456', expires_in: 600 } }
      }
      return { data: {} }
    }),
  },
}))
vi.mock('../../src/services/realtime/client', () => ({
  isRealtimeOpen: () => false,
  reconnectRealtime: () => {},
  subscribeRealtime: () => () => {},
  subscribeRoom: () => () => {},
}))
vi.mock('qrcode', () => ({ default: { toDataURL: async () => 'data:x' } }))

let app
afterEach(() => {
  app?.unmount()
  app = null
  window.localStorage.clear()
  document.body.innerHTML = ''
  calls.length = 0
  vi.useRealTimers()
})

describe('display pairing', () => {
  it('starts heartbeats once the screen is paired, without a reload', async () => {
    vi.useFakeTimers()
    const DisplayPage = (await import('../../src/pages/DisplayPage.vue')).default
    const i18n = createI18n({ legacy: false, locale: 'en', messages: { en } })
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { render: () => null } }] })
    const el = document.createElement('div')
    document.body.appendChild(el)
    app = createApp({ render: () => h(DisplayPage) })
    app.use(createPinia()).use(i18n).use(router)
    app.mount(el)

    await vi.advanceTimersByTimeAsync(10)
    expect(calls).toContainEqual(['post', '/api/v1/displays/pairings'])
    expect(calls.some(([, url]) => url === '/api/v1/displays/me/heartbeat')).toBe(false)

    await vi.advanceTimersByTimeAsync(3100)
    expect(window.localStorage.getItem('sw_display_token')).toBe('dsp_new')
    expect(calls.some(([, url]) => url === '/api/v1/displays/me/heartbeat')).toBe(true)
  })
})

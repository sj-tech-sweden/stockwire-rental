import { createApp, h, nextTick } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'

import en from '../../src/i18n/locales/en'
import { zonePaths, zoneSelectOptions, zoneSelectOptionsWithCode } from '../../src/utils/inventory-helpers'

// Two racks that both have a shelf called "2".
const zones = [
  { id: 4, name: '2', code: 'B2', parent_id: 2 },
  { id: 1, name: 'Rack A', code: 'A', parent_id: 9 },
  { id: 2, name: 'Rack B', code: 'B', parent_id: 9 },
  { id: 3, name: '2', code: 'A2', parent_id: 1 },
  { id: 9, name: 'Hall', code: 'H', parent_id: null },
]

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({
  api: {
    get: vi.fn(async url => {
      if (url.endsWith('/stock')) {
        return { data: { product_id: 5, on_hand: 7, out: 0, levels: [{ zone_id: 3, zone_name: '2', on_hand: 4 }, { zone_id: 4, zone_name: '2', on_hand: 3 }] } }
      }
      if (url.startsWith('/api/v1/inventory/zones')) return { data: zones }
      return { data: [] }
    }),
  },
}))
vi.mock('../../src/services/realtime/client', () => ({ subscribeRealtime: () => () => {} }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => true,
  cacheSnapshot: async () => {},
  readSnapshot: async () => null,
  queueMutation: async () => {},
  listQueuedMutations: async () => [],
}))

const components = Object.fromEntries(Object.entries(QuasarClient).filter(([name, value]) => /^Q[A-Z]/.test(name) && value?.name))
let app
afterEach(() => {
  app?.unmount()
  document.body.innerHTML = ''
})

describe('full location paths', () => {
  it('follow the location tree', () => {
    expect([...zonePaths(zones).values()]).toEqual(['Hall', 'Hall / Rack A', 'Hall / Rack A / 2', 'Hall / Rack B', 'Hall / Rack B / 2'])
    expect(zonePaths([zones[0]]).get(4)).toBe('2') // the locations above it are not known
    expect(zonePaths(undefined).size).toBe(0)
  })

  it('are the options, with the code to search for, also when only some can be chosen', () => {
    expect(zoneSelectOptions(zones, [zones[0]])).toEqual([{ label: 'Hall / Rack B / 2', caption: 'B2', value: 4 }])
    expect(zoneSelectOptions(zones)).toHaveLength(5)
    expect(zoneSelectOptionsWithCode(zones, [zones[0]])).toEqual([{ label: 'Hall / Rack B / 2 (B2)', value: 4 }])
  })

  it('tell shelves with the same name apart in the stock of a product and its count dialog', async () => {
    const BulkStockPanel = (await import('../../src/components/BulkStockPanel.vue')).default
    const el = document.body.appendChild(document.createElement('div'))
    app = createApp({ render: () => h(BulkStockPanel, { productId: 5 }) })
    app.use(createPinia()).use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
      .use(QuasarClient.Quasar, { components, plugins: { Notify: QuasarClient.Notify } })
    app.mount(el)
    await vi.waitFor(() => {
      expect(document.body.textContent).toContain('Hall / Rack A / 2')
      expect(document.body.textContent).toContain('Hall / Rack B / 2')
    })
    ;[...document.querySelectorAll('button')].find(node => node.textContent.includes(en.bulkStock.count)).click()
    await nextTick()
    await vi.waitFor(() => {
      expect([...document.querySelectorAll('input')].map(node => node.value)).toContain('Hall / Rack A / 2')
    })
  })
})

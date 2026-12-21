import { createApp, h, nextTick } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'

import en from '../../src/i18n/locales/en'

const posts = []
const lines = [
  { product_id: 5, product_name: 'Gaffer tape', sku: 'TAPE', consumable: true, out_quantity: 10, consumed_quantity: 0, last_zone_id: 3 },
  { product_id: 6, product_name: 'XLR 10 m', sku: 'XLR', consumable: false, out_quantity: 4, consumed_quantity: 0, last_zone_id: 3 },
]
// The client build of Quasar for jsdom, for the component too.
vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({
  api: {
    get: vi.fn(async url => {
      if (url === '/api/v1/inventory/jobs/42/bulk-stock') return { data: lines }
      if (url.startsWith('/api/v1/inventory/zones')) return { data: [{ id: 3, name: 'Shelf C', code: 'C' }] }
      throw new Error('unexpected ' + url)
    }),
    post: vi.fn(async (url, data) => {
      posts.push([url, data])
      return { data: { job_id: 42, lines: [] } }
    }),
  },
}))
vi.mock('../../src/services/realtime/client', () => ({
  subscribeRealtime: () => () => {},
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => true,
  cacheSnapshot: async () => {},
  readSnapshot: async () => null,
  queueMutation: async () => {},
  listQueuedMutations: async () => [],
}))

// The app registers Quasar components at build time; register them all here.
const quasarComponents = Object.fromEntries(
  Object.entries(QuasarClient).filter(([name, value]) => /^Q[A-Z]/.test(name) && value?.name),
)

let app
afterEach(() => {
  app?.unmount()
  app = null
  document.body.innerHTML = ''
  posts.length = 0
})

async function flush() {
  for (let i = 0; i < 6; i += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

describe('job bulk stock card', () => {
  it('lists counted items and books a consumable return', async () => {
    const JobBulkStockCard = (await import('../../src/components/JobBulkStockCard.vue')).default
    const i18n = createI18n({ legacy: false, locale: 'en', messages: { en } })
    const el = document.createElement('div')
    document.body.appendChild(el)
    app = createApp({ render: () => h(JobBulkStockCard, { jobId: 42 }) })
    app.use(createPinia()).use(i18n).use(QuasarClient.Quasar, { components: quasarComponents, plugins: { Notify: QuasarClient.Notify } })
    app.mount(el)
    await flush()

    expect(document.body.textContent).toContain('Gaffer tape')
    expect(document.body.textContent).toContain('10 still out')

    const button = [...document.querySelectorAll('button')].find(node => node.textContent.includes('Return consumables'))
    expect(button).toBeTruthy()
    button.click()
    await flush()

    const input = document.querySelector('input[inputmode="decimal"]')
    input.value = '1+2' // a sum is accepted
    input.dispatchEvent(new Event('input'))
    input.focus()
    input.blur()
    await new Promise(resolve => setTimeout(resolve, 60))
    await flush()
    expect(document.body.textContent).toContain('7 will be booked as used')

    const book = [...document.querySelectorAll('button')].find(node => node.textContent.includes('Book return'))
    book.click()
    await flush()
    expect(posts).toEqual([
      ['/api/v1/inventory/jobs/42/consumables/return', { items: [{ product_id: 5, returned_quantity: 3, zone_id: 3 }] }],
    ])
  })
})

describe('bulk quantity prompt', () => {
  it('asks how many and resolves with the quantity and shelf', async () => {
    const BulkQuantityDialog = (await import('../../src/components/BulkQuantityDialog.vue')).default
    const { useBulkQuantityPrompt } = await import('../../src/composables/useBulkQuantityPrompt')
    const i18n = createI18n({ legacy: false, locale: 'en', messages: { en } })
    const el = document.createElement('div')
    document.body.appendChild(el)
    let ask
    app = createApp({
      setup() {
        const bulk = useBulkQuantityPrompt()
        ask = bulk.ask
        return () => h(BulkQuantityDialog, {
          modelValue: bulk.prompt.open,
          'onUpdate:modelValue': value => { bulk.prompt.open = value },
          ...bulk.prompt.props,
          onSubmit: bulk.prompt.answer,
          onCancel: bulk.prompt.cancel,
        })
      },
    })
    app.use(createPinia()).use(i18n).use(QuasarClient.Quasar, { components: quasarComponents, plugins: { Notify: QuasarClient.Notify } })
    app.mount(el)

    const answer = ask(
      {
        product_name: 'XLR 10 m',
        suggested_quantity: 12,
        on_hand: 30,
        stock_levels: [{ zone_id: 1, zone_name: 'A', on_hand: 20 }, { zone_id: 2, zone_name: 'B', on_hand: 10 }],
      },
      { action: 'job_out' },
    )
    await flush()
    expect(document.body.textContent).toContain('How many XLR 10 m?')
    expect(document.querySelector('input[inputmode="decimal"]').value).toBe('12')

    const save = [...document.querySelectorAll('button')].find(node => node.textContent.includes('Save'))
    save.click()
    await flush()
    await expect(answer).resolves.toEqual({ quantity: 12, from_zone_id: null, zone_id: null })
  })
})

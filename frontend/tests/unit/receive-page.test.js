import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

const m = vi.hoisted(() => ({ receive: vi.fn(async () => {}), canSeeFinances: false }))
const line = {
  id: 5, name: 'Speaker', product_id: 1, qty: 3, received_qty: 1, creates_device: true, unit_cost: 7775, currency: 'SEK',
}

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('vue-router', () => ({ useRoute: () => ({ query: { po: '9' } }) }))
vi.mock('../../src/components/FieldScanDialog.vue', () => ({ default: { name: 'FieldScanDialog', props: ['modelValue', 'fieldLabel'], render: () => null } }))
vi.mock('../../src/stores/auth', () => ({ useAuthStore: () => ({ canSeeFinances: m.canSeeFinances }) }))
vi.mock('../../src/stores/crew', () => ({ useCrewStore: () => ({ members: [], fetchMembers: async () => {} }) }))
vi.mock('../../src/stores/inventory', () => ({
  useInventoryStore: () => ({
    zones: [{ id: 1, name: 'A' }],
    listPurchaseOrders: async () => [],
    getPurchaseOrder: async () => ({ id: 9, status: 'ordered', lines: [line] }),
    receivePurchaseOrder: m.receive,
  }),
}))

import ReceivePage from '../../src/pages/ReceivePage.vue'

globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.animate ||= function animate() { return { onfinish: null, oncancel: null, cancel() {} } }

let app
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

async function openPage() {
  app?.unmount()
  document.body.innerHTML = ''
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(QuasarClient.QLayout, null, () => h(QuasarClient.QPageContainer, null, () => h(ReceivePage))) })
  app.use(QuasarClient.Quasar, { plugins: { Notify: QuasarClient.Notify } })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, c] of Object.entries(QuasarClient)) if (/^Q[A-Z]/.test(name) && c?.name) app.component(name, c)
  app.mount(el)
  await flush()
}

async function click(target) {
  const button = target.startsWith('[')
    ? document.querySelector(target)
    : [...document.querySelectorAll('button')].filter(b => b.textContent.includes(target)).at(-1)
  button.click()
  await flush()
}

async function addUnit(tag, serial) {
  for (const [name, value] of [['unit-asset-tag', tag], ['unit-serial', serial]]) {
    const input = document.querySelector(`input[data-test="${name}"], [data-test="${name}"] input`)
    input.value = value
    input.dispatchEvent(new Event('input'))
  }
  await flush()
  await click('[data-test="unit-add"]')
}

describe('receiving units with their own asset tag', () => {
  beforeEach(() => {
    m.receive.mockClear()
    m.canSeeFinances = false
  })
  afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = '' })

  it('sends the units with the receipt, and no more than are left on the line', async () => {
    await openPage()
    await click('Receive')
    await addUnit('T-1', 'S-1')
    await addUnit('T-1', 'S-1') // the same tag twice is ignored
    await addUnit('T-9', 'S-1') // so is the same serial number
    await addUnit('', 'S-2')
    await addUnit('T-3', 'S-3') // only two are left
    await click('Finish receiving')
    expect(m.receive).toHaveBeenCalledWith(9, [{
      line_id: 5,
      received_qty: 3,
      devices: [
        { asset_tag: 'T-1', serial_number: 'S-1', condition: 'good' },
        { asset_tag: null, serial_number: 'S-2', condition: 'good' },
      ],
    }])
  })

  it('shows the price only to those who may see it', async () => {
    await openPage()
    expect(document.body.textContent).toContain('Speaker')
    expect(document.body.textContent).not.toContain('7775')
    m.canSeeFinances = true
    await openPage()
    expect(document.body.textContent).toContain('7775')
  })
})

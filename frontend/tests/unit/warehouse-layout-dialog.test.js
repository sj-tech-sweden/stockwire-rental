import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/stores/modules', () => ({ useModulesStore: () => ({ isOn: key => key !== 'crew' }) }))

import WarehouseLayoutDialog from '../../src/components/warehouse/WarehouseLayoutDialog.vue'

globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.animate ||= function animate() { return { onfinish: null, oncancel: null, cancel() {} } }

let app
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

it('moves a widget past one that is hidden with its module', async () => {
  const onSave = vi.fn()
  const layout = ['shortages', 'crew_availability', 'offline_queue'].map(id => ({ id, visible: true, span: 'compact' }))
  const el = document.body.appendChild(document.createElement('div'))
  app = createApp({ render: () => h(WarehouseLayoutDialog, { modelValue: true, layout, onSave }) })
  app.use(QuasarClient.Quasar, {})
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, c] of Object.entries(QuasarClient)) if (/^Q[A-Z]/.test(name) && c?.name) app.component(name, c)
  app.mount(el)
  await flush()

  const buttons = label => [...document.querySelectorAll(`button[aria-label="${label}"]`)]
  expect(buttons(en.warehouse.layout.moveUp)[0].disabled).toBe(true)
  buttons(en.warehouse.layout.moveUp)[2].click()
  await flush()
  ;[...document.querySelectorAll('button')].find(b => b.textContent.trim() === en.warehouse.layout.save).click()
  expect(onSave.mock.calls[0][0].map(item => item.id).filter(id => id !== 'crew_availability')).toEqual(['offline_queue', 'shortages'])
  expect(onSave.mock.calls[0][0]).toHaveLength(3)
})

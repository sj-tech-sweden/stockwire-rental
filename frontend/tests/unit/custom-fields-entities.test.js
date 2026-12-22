import { createApp, h, nextTick, ref } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

const get = vi.hoisted(() => vi.fn())
vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(async () => {}),
  isOnline: () => true,
  queueMutation: vi.fn(),
  readSnapshot: vi.fn(async () => null),
}))

import CompanyCreateInline from '../../src/components/CompanyCreateInline.vue'
import CompanyCustomFieldsDialog from '../../src/components/CompanyCustomFieldsDialog.vue'
import JobCustomFieldsDialog from '../../src/components/JobCustomFieldsDialog.vue'
import VenueCreateInline from '../../src/components/VenueCreateInline.vue'
import { CUSTOM_FIELD_ENTITY_TYPES } from '../../src/stores/customFields'

globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.animate ||= function animate() { return { onfinish: null, oncancel: null, cancel() {} } }

// The types that the server accepts (CustomFieldEntityTypes); it answers 400 to others.
const FIELDS = { product: 'Colour', job: 'Load-in', customer: 'Segment', venue: 'Dock', device: 'Case' }
const definition = type => ({ id: 1, field_definition_id: 1, entity_type: type, key: type, label: FIELDS[type], value_type: 'text', options: [], is_active: true })

function serve(url, { params } = {}) {
  const type = params?.entity_type ?? url.match(/values\/(\w+)\//)?.[1]
  if (!FIELDS[type]) return Promise.reject(new Error(`Invalid entity_type ${type}`))
  return Promise.resolve({ data: url.includes('/values/') ? { values: [definition(type)] } : [definition(type)] })
}

let app
function mount(render) {
  app = createApp({ render })
  app.use(createPinia())
  app.use(QuasarClient.Quasar, { plugins: { Notify: QuasarClient.Notify } })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, c] of Object.entries(QuasarClient)) if (/^Q[A-Z]/.test(name) && c?.name) app.component(name, c)
  app.mount(document.body.appendChild(document.createElement('div')))
}
async function flush() { for (let i = 0; i < 20; i += 1) { await Promise.resolve(); await nextTick() } }
const labels = () => [...document.querySelectorAll('.q-field__label')].map(node => node.textContent)

beforeEach(() => { get.mockReset().mockImplementation(serve) })
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })

it('uses entity types that the server accepts and that have a name in both languages', () => {
  for (const { value } of CUSTOM_FIELD_ENTITY_TYPES) {
    expect(FIELDS).toHaveProperty(value)
    for (const messages of [en, sv]) expect(messages.settings.customFields).toHaveProperty(`entityType_${value}`)
  }
})

it('shows company and venue fields side by side, as in the project dialog', async () => {
  mount(() => h('div', [h(CompanyCreateInline), h(VenueCreateInline)]))
  await flush()
  expect(labels()).toEqual(expect.arrayContaining(['Segment', 'Dock']))
})

it.each([
  ['company', CompanyCustomFieldsDialog, { companyId: 3 }, 'Segment'],
  ['job', JobCustomFieldsDialog, { jobId: 3 }, 'Load-in'],
])('opens the fields of a %s when no definitions were loaded before', async (name, dialog, props, label) => {
  const open = ref(false)
  mount(() => h(dialog, { modelValue: open.value, ...props }))
  open.value = true
  await flush()
  expect(labels()).toContain(label)
})

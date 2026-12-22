import { createApp, h, nextTick, ref } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

const { get, post, put } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }))
vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get, post, put } }))
const offline = vi.hoisted(() => ({ online: true, snapshots: new Map(), queue: [] }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: async (key, value) => { offline.snapshots.set(key, JSON.parse(JSON.stringify(value))) },
  isOnline: () => offline.online,
  queueMutation: async (mutation) => { offline.queue.push(mutation) },
  readSnapshot: async key => offline.snapshots.get(key) ?? null,
}))

import CompanyCreateInline from '../../src/components/CompanyCreateInline.vue'
import CustomFieldsDialog from '../../src/components/CustomFieldsDialog.vue'
import VenueCreateInline from '../../src/components/VenueCreateInline.vue'
import { CUSTOM_FIELD_ENTITY_TYPES } from '../../src/stores/customFields'

globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.animate ||= function animate() { return { onfinish: null, oncancel: null, cancel() {} } }

// The types that the server accepts (CustomFieldEntityTypes); it answers 400 to others.
const FIELDS = { product: 'Colour', job: 'Load-in', customer: 'Segment', venue: 'Dock', device: 'Case' }
const definition = type => ({ id: 1, field_definition_id: 1, entity_type: type, key: type, label: FIELDS[type], value_type: 'text', options: [], is_active: true })

function serve(url) {
  if (url.endsWith('/definitions')) return Promise.resolve({ data: Object.keys(FIELDS).map(definition) })
  const type = url.match(/values\/(\w+)\//)[1]
  if (!FIELDS[type]) return Promise.reject(new Error(`Invalid entity_type ${type}`))
  return Promise.resolve({ data: { values: [{ ...definition(type), value: 'Stored' }] } })
}

let app
const fill = async (label, value) => {
  const input = document.querySelector(`input[aria-label="${label}"]`)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flush()
}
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

beforeEach(() => {
  Object.assign(offline, { online: true, snapshots: new Map(), queue: [] })
  get.mockReset().mockImplementation(serve)
  post.mockReset()
  put.mockReset().mockResolvedValue({ data: {} })
})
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

async function openDialog(props) {
  const open = ref(false)
  mount(() => h(CustomFieldsDialog, { modelValue: open.value, title: 'Fields', emptyText: 'None', entityId: 3, 'onUpdate:modelValue': (value) => { open.value = value }, ...props }))
  open.value = true
  await flush()
  return open
}
const clickSave = async () => {
  ;[...document.querySelectorAll('button')].find(button => button.textContent.includes('Save')).click()
  await flush()
}

it.each(['customer', 'job', 'device'])('opens the fields of a %s', async (entityType) => {
  await openDialog({ entityType })
  expect(labels()).toContain(FIELDS[entityType])
})

it('sends numbers as text and stays open with a message when saving fails', async () => {
  get.mockResolvedValue({ data: { values: [{ field_definition_id: 1, label: 'Discount', value_type: 'number', value: 15 }] } })
  put.mockRejectedValueOnce({ response: { data: { detail: 'Refused' } } })
  const open = await openDialog({ entityType: 'customer' })
  const notify = vi.spyOn(app.config.globalProperties.$q, 'notify')
  await clickSave()
  expect(put.mock.calls[0]).toEqual(['/api/v1/custom-fields/values/customer/3', { values: [{ field_definition_id: 1, value: '15' }] }])
  expect(open.value).toBe(true)
  expect(notify).toHaveBeenCalledWith({ type: 'negative', message: 'Refused' })
  await clickSave()
  expect(open.value).toBe(false)
})

it('closes instead of showing empty fields when the values cannot be loaded', async () => {
  get.mockRejectedValue(new Error('timeout'))
  const open = await openDialog({ entityType: 'customer' })
  expect(open.value).toBe(false)
})

it('asks for a required field before it creates the company, and creates it only once', async () => {
  get.mockImplementation(url => Promise.resolve({ data: url.includes('custom-fields') ? [{ ...definition('customer'), is_required: true }] : [] }))
  post.mockResolvedValue({ data: { id: 9, name: 'Acme' } })
  put.mockRejectedValue(new Error('offline'))
  const onCreated = vi.fn()
  mount(() => h(CompanyCreateInline, { onCreated }))
  await flush()
  await fill(en.jobs.customerName, 'Acme')
  const button = [...document.querySelectorAll('button')].at(-1)
  button.click()
  await flush()
  expect(post).not.toHaveBeenCalled()
  await fill('Segment', 'Theatre')
  button.click()
  await flush()
  expect(post).toHaveBeenCalledTimes(1)
  expect(onCreated).toHaveBeenCalledWith({ id: 9, name: 'Acme' })
})

it('does not create a company while its fields are unknown', async () => {
  get.mockRejectedValue(new Error('timeout'))
  mount(() => h(CompanyCreateInline))
  await flush()
  await fill(en.jobs.customerName, 'Acme')
  ;[...document.querySelectorAll('button')].at(-1).click()
  await flush()
  expect(post).not.toHaveBeenCalled()
})

it('works offline with fields that were opened before, and shows what was entered', async () => {
  const open = await openDialog({ entityType: 'customer' })
  open.value = false
  offline.online = false
  get.mockRejectedValue(new Error('Network Error'))
  open.value = true
  await flush()
  const value = () => document.querySelector('input[aria-label="Segment"]').value
  expect(value()).toBe('Stored')
  await fill('Segment', 'Theatre')
  await clickSave()
  expect(offline.queue[0].data.values).toEqual([{ field_definition_id: 1, value: 'Theatre' }])
  open.value = true
  await flush()
  expect(value()).toBe('Theatre')
})

it('ignores the late answer for a record that is no longer open', async () => {
  let answerFirst
  get.mockImplementationOnce(() => new Promise((resolve) => { answerFirst = resolve }))
  const entityId = ref(1)
  const open = ref(false)
  mount(() => h(CustomFieldsDialog, { modelValue: open.value, entityType: 'device', entityId: entityId.value, title: 'Fields', emptyText: 'None' }))
  open.value = true
  await flush()
  open.value = false
  await flush()
  entityId.value = 2
  open.value = true
  await flush()
  answerFirst({ data: { values: [{ ...definition('device'), value: 'Of device 1' }] } })
  await flush()
  expect(document.querySelector('input[aria-label="Case"]').value).toBe('Stored')
})

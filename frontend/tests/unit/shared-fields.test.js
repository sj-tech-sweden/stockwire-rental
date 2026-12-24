import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, expect, it, vi } from 'vitest'

import FileField from '../../src/components/FileField.vue'
import SearchSelect from '../../src/components/SearchSelect.vue'
import en from '../../src/i18n/locales/en'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))

// jsdom has no scrolling, which the opened list uses.
Element.prototype.scrollTo ??= () => {}

let app
afterEach(() => {
  app?.unmount()
  document.body.innerHTML = ''
})

function mount(component, props = {}) {
  const value = ref(props.modelValue ?? null)
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({
    render: () => h(component, { ...props, modelValue: value.value, 'onUpdate:modelValue': next => { value.value = next } }),
  })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.use(QuasarClient.Quasar)
  app.mount(el)
  return { el, value }
}

async function type(el, text) {
  const input = el.querySelector('input')
  input.click()
  await nextTick()
  input.value = text
  input.dispatchEvent(new Event('input', { bubbles: true }))
}
const list = () => [...document.querySelectorAll('.q-menu .q-item')].map(item => item.textContent.trim())

const VENUES = [{ label: 'Malmö Arena', caption: 'Malmö', value: 1 }, { label: 'Globen', caption: 'Stockholm', value: 2 }]

it('searches the names and the captions, and gives the value', async () => {
  const { el, value } = mount(SearchSelect, { options: VENUES })
  await type(el, 'stock')
  await vi.waitFor(() => expect(list()).toEqual(['GlobenStockholm']))
  document.querySelector('.q-menu .q-item').click()
  expect(value.value).toBe(2)
})

it('says that nothing fits in the language of the app', async () => {
  const { el } = mount(SearchSelect, { options: VENUES })
  await type(el, 'zzz')
  await vi.waitFor(() => expect(list()).toEqual([en.common.noMatches]))
})

it('takes a new text only when the field allows it', async () => {
  const { el, value } = mount(SearchSelect, { options: ['Shure'], allowNew: true })
  await type(el, 'Sennheiser')
  await vi.waitFor(() => expect(list()).toEqual(['Use “Sennheiser”']))
  document.querySelector('.q-menu .q-item').click()
  expect(value.value).toBe('Sennheiser')
})

it('refuses a file of the wrong type with a message', async () => {
  const { el, value } = mount(FileField, { accept: '.pdf', label: 'File' })
  const input = el.querySelector('input[type="file"]')
  Object.defineProperty(input, 'files', { value: [new File(['x'], 'photo.png', { type: 'image/png' })] })
  input.dispatchEvent(new Event('change', { bubbles: true }))
  await vi.waitFor(() => expect(el.textContent).toContain(en.common.wrongFileType))
  expect(value.value).toBeNull()
})

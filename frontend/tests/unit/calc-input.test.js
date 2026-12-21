import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import CalcInput from '../../src/components/CalcInput.vue'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))

let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = '' })
const wait = (ms = 60) => new Promise(resolve => setTimeout(resolve, ms))

async function mount(initial, props = {}) {
  const value = ref(initial)
  const commits = []
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(CalcInput, { modelValue: value.value, 'onUpdate:modelValue': v => { value.value = v }, onCommit: v => commits.push(v), label: 'X', ...props }) })
  app.use(QuasarClient.Quasar)
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, c] of Object.entries(QuasarClient)) if (/^Q[A-Z]/.test(name) && c?.name) app.component(name, c)
  app.mount(el)
  await nextTick()
  return { el, value, commits, input: el.querySelector('input') }
}
const type = async (input, text) => { input.value = text; input.dispatchEvent(new Event('input')); await nextTick() }

describe('CalcInput', () => {
  it('works out a sum when the field is left and shows the result', async () => {
    const { input, value, commits } = await mount(100)
    await type(input, '120+30')
    input.focus()
    input.blur()
    await wait()
    expect(value.value).toBe(150)
    expect(commits).toEqual([150])
    expect(input.value).toBe('150')
  })
  it('adds to the current value with a leading operator, and rounds when asked', async () => {
    const { input, value } = await mount(100, { integer: true })
    await type(input, '+25/2')
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter' }))
    await wait()
    expect(value.value).toBe(113) // 100 + 25 / 2 = 112.5
  })
  it('keeps the value and says so when the entry is not a number', async () => {
    const { input, value, commits, el } = await mount(100)
    await type(input, '12+')
    input.focus()
    input.blur()
    await wait()
    expect(value.value).toBe(100)
    expect(commits).toEqual([])
    expect(el.textContent).toContain('Not a number')
  })
  it('shows that it takes a sum, and refuses a result outside min and max', async () => {
    const { input, value, el } = await mount(5, { min: 1, max: 20 })
    expect(el.querySelector('[data-test="calc-icon"]')).not.toBeNull()
    await type(input, '10*3')
    input.focus()
    input.blur()
    await wait()
    expect(value.value).toBe(5)
    expect(el.textContent).toContain('between 1 and 20')
  })
  it('passes on a plain number as it is typed when live', async () => {
    const { input, value } = await mount(10, { live: true })
    await type(input, '45')
    expect(value.value).toBe(45)
    await type(input, '45+5')
    expect(value.value).toBe(45) // a sum waits for the field to be left
  })
})

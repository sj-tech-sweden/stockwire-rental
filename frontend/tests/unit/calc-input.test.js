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
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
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

  it('does not rewrite what is typed while live (1.05 stays 1.05)', async () => {
    const { input, value } = await mount(2, { live: true })
    for (const text of ['1', '1.', '1.0', '1.05']) await type(input, text)
    expect(input.value).toBe('1.05')
    expect(value.value).toBe(1.05)
  })
  it('puts null in the model when a nullable field is emptied, and the old value back otherwise', async () => {
    const empty = await mount(5, { nullable: true })
    await type(empty.input, '')
    empty.input.focus()
    empty.input.blur()
    await wait()
    expect(empty.value.value).toBeNull()
    expect(empty.commits).toEqual([null])
    app.unmount()
    document.body.innerHTML = ''
    const plain = await mount(5)
    await type(plain.input, '')
    plain.input.focus()
    plain.input.blur()
    await wait()
    expect(plain.value.value).toBe(5)
    expect(plain.input.value).toBe('5')
  })
  it('shows its own hint, and what a sum comes to while one is typed', async () => {
    const { el, input } = await mount(5, { hint: 'On hand: 5' })
    expect(el.textContent).toContain('On hand: 5')
    await type(input, '2+3')
    expect(el.textContent).toContain('= 5')
    expect(el.textContent).not.toContain('On hand: 5')
  })
  it('live typing does not pass a value outside min and max to the model', async () => {
    const { input, value } = await mount(5, { live: true, min: 1, max: 20 })
    await type(input, '50')
    expect(value.value).toBe(5)
    await type(input, '12')
    expect(value.value).toBe(12)
  })
  it('live: emptying a nullable field clears the model at once', async () => {
    const { input, value } = await mount(5, { live: true, nullable: true })
    await type(input, '')
    expect(value.value).toBeNull()
  })
  it('live: emptying a plain field keeps the model', async () => {
    const { input, value } = await mount(5, { live: true })
    await type(input, '')
    expect(value.value).toBe(5)
  })
})

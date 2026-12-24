import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
let app
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })
const settle = async (ms = 0) => { await new Promise(resolve => setTimeout(resolve, ms)); await nextTick() }

async function mountField(initial, props = {}, locale = 'en') {
  const { default: DateField } = await import('../../src/components/DateField.vue')
  const value = ref(initial)
  const calls = []
  const el = document.body.appendChild(document.createElement('div'))
  app = createApp({
    render: () => h(DateField, {
      modelValue: value.value,
      'onUpdate:modelValue': (next) => { value.value = next; calls.push(next) },
      onBlur: () => calls.push('blur'),
      ...props,
    }),
  })
  app.use(QuasarClient.Quasar, {})
  app.use(createI18n({ legacy: false, locale, messages: { en, sv } }))
  app.mount(el)
  await settle()
  return { el, input: el.querySelector('input'), value, calls }
}

describe('DateField', () => {
  it('has its texts in both languages', async () => {
    const { el } = await mountField('2026-12-24', {}, 'sv')
    expect(el.querySelector('button').getAttribute('aria-label')).toBe('Välj ett datum')
    for (const key of ['pickDate', 'invalidDate']) expect(sv.common[key]).not.toBe(en.common[key])
  })

  it('takes a typed date, and tells that it is left only when it is', async () => {
    const { input, calls } = await mountField(null)
    input.focus()
    input.value = '2026-12-31'
    input.dispatchEvent(new Event('input'))
    await settle()
    expect(calls).toEqual(['2026-12-31'])
    input.blur()
    await settle(50)
    expect(calls).toEqual(['2026-12-31', 'blur'])
  })

  it('tells that a date from the calendar is finished at once, so auto-save saves it', async () => {
    const { el, calls } = await mountField('2026-12-24')
    el.querySelector('button').click()
    await settle(50)
    const day = [...document.querySelectorAll('.q-date__calendar-item button')].find(one => one.textContent.trim() === '15')
    day.focus()
    day.click()
    await settle()
    expect(calls.slice(0, 2)).toEqual(['2026-12-15', 'blur'])
  })
})

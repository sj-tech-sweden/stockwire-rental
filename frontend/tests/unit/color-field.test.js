import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'
import { isHexColor, normalizeHex, textColorOn, DEFAULT_PALETTE } from '../../src/utils/color'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = '' })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

describe('colour helpers', () => {
  it('normalises hex colours to lowercase #rrggbb', () => {
    expect(normalizeHex('#FF6600')).toBe('#ff6600')
    expect(normalizeHex('f60')).toBe('#ff6600')
    expect(normalizeHex(' #ABC ')).toBe('#aabbcc')
    for (const bad of ['', null, undefined, '#12', '#12345', '#ggg', 'red', '#1234567']) expect(normalizeHex(bad)).toBeNull()
    expect(isHexColor('#000')).toBe(true)
    expect(isHexColor('nope')).toBe(false)
  })
  it('picks black or white text for a background', () => {
    expect(textColorOn('#ffffff')).toBe('#000000')
    expect(textColorOn('#000000')).toBe('#ffffff')
    expect(textColorOn('#fdd835')).toBe('#000000')
    expect(textColorOn('#2d4a3e')).toBe('#ffffff')
    expect(textColorOn('bad')).toBe('#000000')
  })
  it('has a palette of valid, distinct colours', () => {
    expect(DEFAULT_PALETTE.every(isHexColor)).toBe(true)
    expect(new Set(DEFAULT_PALETTE).size).toBe(DEFAULT_PALETTE.length)
  })
})

async function mountField(initial, props = {}) {
  const { default: ColorField } = await import('../../src/components/ColorField.vue')
  const value = ref(initial)
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(ColorField, { modelValue: value.value, 'onUpdate:modelValue': (v) => { value.value = v }, label: 'Color', ...props }) })
  app.use(QuasarClient.Quasar, { plugins: {} })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return { el, value }
}
async function type(el, text) {
  const input = el.querySelector('input')
  input.value = text
  input.dispatchEvent(new Event('input'))
  await flush()
}

describe('ColorField', () => {
  it('shows the colour in the box and in the swatch', async () => {
    const { el } = await mountField('#ff6600')
    expect(el.querySelector('input').value).toBe('#ff6600')
    expect(el.querySelector('.ec-color-field__swatch').style.background).toContain('rgb(255, 102, 0)')
  })

  it('emits a normalised colour once what is typed is valid, and nothing before', async () => {
    const { el, value } = await mountField('#112233')
    await type(el, '#12')
    expect(value.value).toBe('#112233') // half-typed: the form still has the last good colour
    await type(el, 'FF6600')
    expect(value.value).toBe('#ff6600')
    expect(el.querySelector('input').value).toBe('FF6600') // what was typed stays in the box
    await type(el, '0AF')
    expect(value.value).toBe('#ff6600') // three digits can be the start of six
    el.querySelector('input').dispatchEvent(new Event('change'))
    await flush()
    expect(value.value).toBe('#00aaff')
  })

  it('clears to null only when clearable', async () => {
    const clearable = await mountField('#112233', { clearable: true })
    await type(clearable.el, '')
    expect(clearable.value.value).toBeNull()
    app.unmount(); document.body.innerHTML = ''
    const fixed = await mountField('#112233')
    await type(fixed.el, '')
    expect(fixed.value.value).toBe('#112233')
  })

  it('follows a change made from outside', async () => {
    const { el, value } = await mountField('#112233')
    value.value = '#abcdef'
    await flush()
    expect(el.querySelector('input').value).toBe('#abcdef')
    value.value = null
    await flush()
    expect(el.querySelector('input').value).toBe('')
  })

  it('warns about a value that is not a colour', async () => {
    const { el } = await mountField('')
    const input = el.querySelector('input')
    input.focus()
    await type(el, 'red')
    input.blur()
    await new Promise(resolve => setTimeout(resolve, 100)) // validation is timer-based
    await flush()
    expect(el.textContent).toContain('Enter a color like #FF6600')
  })

  it('has a labelled button for the picker, and the same keys in English and Swedish', async () => {
    const { el } = await mountField('#ff6600')
    expect(el.querySelector('button').getAttribute('aria-label')).toBe('Pick a color')
    expect(sv.common.pickColor).toBeTruthy()
    expect(sv.common.invalidColor).toBeTruthy()
  })
})

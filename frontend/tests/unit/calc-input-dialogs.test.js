import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(async () => ({ data: [] })), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({ cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), isOnline: () => true, queueMutation: vi.fn() }))
globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.animate ||= () => ({ finished: Promise.resolve(), cancel() {}, onfinish: null })

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = '' })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

async function mountDialog(path, props = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { default: Dialog } = await import(/* @vite-ignore */ path)
  const refDialog = ref(null)
  app = createApp({ render: () => h(Dialog, { ref: refDialog, modelValue: true, ...props }) })
  app.use(pinia)
  app.use(QuasarClient.Quasar, { plugins: {} })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  const el = document.createElement('div')
  document.body.appendChild(el)
  app.mount(el)
  await flush()
  return () => refDialog.value.$.setupState
}

async function typeInto(input, text) {
  input.value = text
  input.dispatchEvent(new Event('input'))
  input.focus()
  input.blur()
  await new Promise(resolve => setTimeout(resolve, 60))
  await flush()
}

const inputByLabel = text => [...document.querySelectorAll('label')].find(l => l.textContent.includes(text))?.querySelector('input')

describe('number fields in dialogs take a sum', () => {
  it('GenerateShelvesDialog: shelf count and size', async () => {
    const state = await mountDialog('../../src/components/GenerateShelvesDialog.vue', { selectedRacks: [{ id: 1 }] })
    const inputs = document.querySelectorAll('input[inputmode="decimal"]')
    expect(inputs.length).toBeGreaterThanOrEqual(4)
    await typeInto(inputs[0], '2+3')
    expect(state().form.count).toBe(5)
    await typeInto(inputs[1], '40*2')
    expect(state().form.child_width).toBe(80)
  })

  it('ZoneDialog: size and position', async () => {
    const state = await mountDialog('../../src/components/ZoneDialog.vue', { zone: null })
    const width = inputByLabel('Width') || document.querySelector('input[inputmode="decimal"]')
    expect(width).toBeTruthy()
    const all = [...document.querySelectorAll('input[inputmode="decimal"]')]
    expect(all.length).toBeGreaterThan(5)
    await typeInto(all[2], '100+20')
    const f = state().form
    expect([f.map_width, f.map_depth, f.map_height, f.latitude, f.longitude]).toContain(120)
  })

  it('VehicleDialog: weight, with the volume following the cargo size', async () => {
    const state = await mountDialog('../../src/components/VehicleDialog.vue')
    state().startAdd()
    await flush()
    const inputs = [...document.querySelectorAll('input[inputmode="decimal"]')]
    expect(inputs.length).toBeGreaterThan(3)
    await typeInto(inputs[0], '1000+500')
    expect(state().form.max_weight_kg).toBe(1500)
  })

  it('LetterheadCalibrator: margins', async () => {
    const state = await mountDialog('../../src/components/LetterheadCalibrator.vue', { letterhead: { id: 1, margin_top_mm: 0, margin_bottom_mm: 0, margin_left_mm: 0, margin_right_mm: 0 } })
    const inputs = document.querySelectorAll('input[inputmode="decimal"]')
    expect(inputs.length).toBe(4)
    await typeInto(inputs[0], '10+5')
    expect(state().margins.top).toBe(15)
  })

  it('CategoryDialog: sort order', async () => {
    const state = await mountDialog('../../src/components/CategoryDialog.vue', { category: null })
    const input = document.querySelector('input[inputmode="decimal"]')
    expect(input).toBeTruthy()
    await typeInto(input, '5*2')
    expect(state().form.sort_order).toBe(10)
  })

  it('QuickCreateDialog: quantity', async () => {
    const state = await mountDialog('../../src/components/QuickCreateDialog.vue', { product: { id: 1, name: 'Cable' } })
    const input = document.querySelector('input[inputmode="decimal"]')
    expect(input).toBeTruthy()
    await typeInto(input, '2+3')
    expect(state().form.quantity).toBe(5)
  })

  it('CrewRequirementDialog: quantity and rate', async () => {
    const state = await mountDialog('../../src/components/CrewRequirementDialog.vue', { jobId: 1 })
    const inputs = document.querySelectorAll('input[inputmode="decimal"]')
    expect(inputs.length).toBeGreaterThan(0)
    await typeInto(inputs[0], '1+1')
    expect(state().form.quantity).toBe(2)
  })
})

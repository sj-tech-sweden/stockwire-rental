import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

const dialogs = vi.hoisted(() => [])
const notices = vi.hoisted(() => [])
vi.mock('quasar', async () => ({
  ...(await import('quasar/dist/quasar.client.js')),
  useQuasar: () => ({ notify: n => notices.push(n), dialog: () => ({ onOk: (fn) => { dialogs.push(fn) } }) }),
}))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(async () => ({ data: [] })), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({ cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), removeSnapshot: vi.fn(), isOnline: () => true, queueMutation: vi.fn() }))
vi.mock('../../src/components/ProductModelPreview.vue', () => ({ default: { render: () => null } }))

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; localStorage.clear(); dialogs.length = 0; notices.length = 0 })
const flush = async () => { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

async function mount(props, { role = 'admin', models = [] } = {}) {
  localStorage.setItem('sw_user', JSON.stringify({ id: 1, role }))
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useProductModelsStore } = await import('../../src/stores/productModels')
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const store = useProductModelsStore()
  store.models = models
  store.loaded = true
  useInventoryStore().categories = [{ id: 1, parent_id: null }, { id: 2, parent_id: 1 }]
  for (const name of ['setModel', 'removeModel', 'uploadModel']) store[name] = vi.fn(async () => {})
  const { default: Field } = await import('../../src/components/ProductModelField.vue')
  const el = document.createElement('div')
  document.body.appendChild(el)
  let vm
  app = createApp({ render: () => h(Field, { ...props, ref: (r) => { vm = r } }) })
  app.use(pinia).use(QuasarClient.Quasar).use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return { el, store, state: vm.$.setupState }
}
const base = (scope, ref, model) => ({ scope, ref: String(ref), source: 'base', base_model: model, fit: 'contain', turn: 0 })
const file = { scope: 'product', ref: '5', source: 'file', file_id: 3, file_name: 'amp.glb', triangles: 1200, fit: 'contain', turn: 270 }
const product = { category_id: 2, product_type: 'equipment', width_cm: 10, depth_cm: 10, height_cm: 10 }

describe('ProductModelField', () => {
  it('says what a product, a category and a type get when nothing is chosen', async () => {
    const models = [base('category', 1, 'truss'), base('category', 2, 'mixer')]
    const first = async (props) => { const { state } = await mount(props, { models }); const label = state.options[0].label; app.unmount(); app = null; return label }
    expect(await first({ scope: 'product', refId: 5, product })).toContain('Mixing desk')
    expect(await first({ scope: 'category', refId: 2 })).toContain('Truss')
    expect(await first({ scope: 'product_type', refId: 'case' })).toContain('Flight case')
    expect(await first({ scope: 'product_type', refId: 'equipment' })).toContain('Plain box')
  })

  it('chooses, turns and goes back, asking before an uploaded file is lost', async () => {
    const { store, state } = await mount({ scope: 'product', refId: 5, product }, { models: [file] })
    state.adjust({ turn: 0 })
    await flush()
    expect(store.setModel).toHaveBeenLastCalledWith('product', 5, { base_model: null, fit: 'contain', turn: 0, color: null })
    state.choose('speaker')
    await flush()
    expect(store.setModel).toHaveBeenCalledTimes(1)
    dialogs[0]()
    await flush()
    expect(store.setModel).toHaveBeenLastCalledWith('product', 5, { base_model: 'speaker', fit: 'contain', turn: 0, color: null })
    store.models = [base('product', 5, 'speaker')]
    await flush()
    state.choose('')
    await flush()
    expect(store.removeModel).toHaveBeenCalledWith('product', 5)
  })

  it('has a colour for cloth and lacquer only, and goes back to the usual one', async () => {
    const { el, store, state } = await mount({ scope: 'product', refId: 5, product }, { models: [{ ...base('category', 2, 'sofa'), turn: 90 }] })
    const field = () => el.querySelector('[data-test="model-color"]')
    expect(field()).not.toBe(null)
    const usual = state.color
    // the model of its category becomes its own, with the colour
    state.paint('#7a2633')
    await flush()
    expect(store.setModel).toHaveBeenLastCalledWith('product', 5, { base_model: 'sofa', fit: 'contain', turn: 90, color: '#7a2633' })
    store.models = [{ ...base('product', 5, 'sofa'), color: '#7a2633' }]
    await flush()
    expect(state.color).toBe('#7a2633')
    state.paint(null)
    await flush()
    expect(store.setModel).toHaveBeenLastCalledWith('product', 5, { base_model: 'sofa', fit: 'contain', turn: 0, color: null })
    store.models = [base('product', 5, 'sofa')]
    await flush()
    state.paint(usual) // it has that already
    await flush()
    expect(store.setModel).toHaveBeenCalledTimes(2)
    store.models = [base('product', 5, 'speaker')]
    await flush()
    expect(field()).toBe(null)
  })

  it('explains why the server refused a file', async () => {
    const { store, state } = await mount({ scope: 'product', refId: 5, product })
    store.uploadModel.mockRejectedValue({ response: { data: { detail: { code: 'triangles', message: 'x' } } } })
    state.onFile({ target: { files: [new File(['x'], 'a.glb')], value: '' } })
    await flush()
    expect(notices.at(-1).message).toBe(en.inventory.models.problem_triangles)
    state.onFile({ target: { files: [new File(['x'], 'a.obj')], value: '' } })
    expect(notices.at(-1).message).toBe(en.inventory.models.problem_invalid)
    expect(store.uploadModel).toHaveBeenCalledTimes(1)
  })

  it('lets managers choose for products only', async () => {
    expect((await mount({ scope: 'product', refId: 5, product }, { role: 'manager' })).state.canEdit).toBe(true)
    app.unmount()
    expect((await mount({ scope: 'category', refId: 2 }, { role: 'manager' })).state.canEdit).toBe(false)
  })
})

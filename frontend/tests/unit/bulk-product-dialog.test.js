import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

const notices = vi.hoisted(() => [])
vi.mock('quasar', async () => ({
  ...(await import('quasar/dist/quasar.client.js')),
  useQuasar: () => ({ notify: n => notices.push(n), dialog: () => ({ onOk: () => {} }) }),
}))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(async () => ({ data: [] })), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({ cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), removeSnapshot: vi.fn(), isOnline: () => true, queueMutation: vi.fn() }))

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; localStorage.clear(); notices.length = 0 })
const flush = async () => { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

async function mount(load, props, prepare) {
  localStorage.setItem('sw_user', JSON.stringify({ id: 1, role: 'admin' }))
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useProductModelsStore } = await import('../../src/stores/productModels')
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const models = useProductModelsStore()
  models.loaded = true
  const inventory = useInventoryStore()
  prepare({ models, inventory })
  const { default: Component } = await load()
  const el = document.createElement('div')
  document.body.appendChild(el)
  let vm
  app = createApp({ render: () => h(Component, { ...props, ref: (r) => { vm = r } }) })
  app.use(pinia).use(QuasarClient.Quasar).use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return { el, models, inventory, state: vm.$.setupState }
}

describe('BulkProductDialog', () => {
  const open = () => mount(() => import('../../src/components/BulkProductDialog.vue'), { modelValue: true, selectedProducts: [{ id: 1 }, { id: 2 }] }, ({ models, inventory }) => {
    models.models = [{ scope: 'product', ref: '2', source: 'file', file_id: 3 }, { scope: 'product', ref: '9', source: 'file', file_id: 4 }]
    inventory.bulkUpdateProducts = vi.fn(async () => ({ updated: 2 }))
  })

  it('sends only what was filled in', async () => {
    const { inventory, state } = await open()
    await state.save()
    expect(state.error).toBe(en.inventory.bulkNothingChosen)
    expect(inventory.bulkUpdateProducts).not.toHaveBeenCalled()

    Object.assign(state.form, { weight_kg: 0, height_cm: 40, supplier_name: ' Thomann ', tracking_mode: 'bulk', inspect_on_return: false })
    await state.save()
    expect(inventory.bulkUpdateProducts).toHaveBeenLastCalledWith([1, 2], { supplier_name: 'Thomann', tracking_mode: 'bulk', weight_kg: 0, height_cm: 40, inspect_on_return: false }, {})
    expect(notices.at(-1).message).toBe('Products updated: 2')
  })

  it('chooses a 3D model or the default, and says how many uploaded models go', async () => {
    const { inventory, state } = await open()
    expect(state.removedFiles).toBe(0)
    state.form.product_model = 'speaker'
    expect(state.removedFiles).toBe(1)
    await state.save()
    expect(inventory.bulkUpdateProducts).toHaveBeenLastCalledWith([1, 2], {}, { productModel: 'speaker' })
    state.form.product_model = ''
    await state.save()
    expect(inventory.bulkUpdateProducts).toHaveBeenLastCalledWith([1, 2], {}, { productModel: null })
  })

  it('leaves tracking to the server for consumables', async () => {
    const { inventory, state } = await open()
    Object.assign(state.form, { tracking_mode: 'serialized', product_type: 'consumable' })
    await state.save()
    expect(inventory.bulkUpdateProducts).toHaveBeenLastCalledWith([1, 2], { product_type: 'consumable' }, {})
  })
})

describe('CategoryModelsCard', () => {
  it('lists every category with what it gets now', async () => {
    const { el } = await mount(() => import('../../src/components/settings/CategoryModelsCard.vue'), {}, ({ models, inventory }) => {
      models.models = [{ scope: 'category', ref: '1', source: 'base', base_model: 'speaker', fit: 'contain', turn: 0 }]
      inventory.categories = [{ id: 1, name: 'Sound things', parent_id: null }, { id: 2, name: 'Tops', parent_id: 1 }]
      inventory.categoryTree = [{ id: 1, name: 'Sound things', children: [{ id: 2, name: 'Tops', children: [] }] }]
    })
    const rows = [...el.querySelectorAll('.q-item')].map(row => row.querySelector('input').value)
    expect(rows).toHaveLength(2)
    expect(rows[0]).toContain('Speaker')
    expect(rows[1]).toContain('Not chosen here (Speaker)')
    expect(el.querySelector('[aria-label="3D model: Sound things / Tops"]')).toBeTruthy()
  })
})

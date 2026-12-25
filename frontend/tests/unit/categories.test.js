import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: vi.fn(() => true),
  queueMutation: vi.fn(),
  cacheSnapshot: vi.fn(),
  readSnapshot: vi.fn(async () => null),
}))
globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }

import { api } from '../../src/boot/axios'
import CategoryDialog from '../../src/components/CategoryDialog.vue'
import DeleteCategoryDialog from '../../src/components/DeleteCategoryDialog.vue'
import InventoryCategoriesTab from '../../src/components/InventoryCategoriesTab.vue'
import { i18n, setLocale } from '../../src/i18n'
import { isOnline, queueMutation } from '../../src/services/offline/orbitSync'
import { useAuthStore } from '../../src/stores/auth'
import { useInventoryStore } from '../../src/stores/inventory'
import {
  buildCategoryTree, categoryNameForm, categoryOptions, dropMove, moveInList, nextSortOrder, planCategoryNames, searchTree, stepMove, withDescendants,
} from '../../src/utils/categories'
import { addable, buildTree, flatten, leafPaths, removeNode } from '../../src/utils/category-choice'
import { productCategoryName, translateCategory } from '../../src/utils/translate-helpers'

const URL_ = '/api/v1/inventory/categories'
const { t } = i18n.global
const cat = (id, name, parent_id = null, changes = {}) => ({ id, name, parent_id, sort_order: 0, is_active: true, translations: {}, ...changes })
const list = () => [cat(1, 'Audio'), cat(2, 'Lighting'), cat(3, 'Video'), cat(4, 'Speakers', 1), cat(5, 'Cables', 1), cat(6, 'XLR', 5)]
const names = nodes => nodes.map(node => (node.children.length ? [node.name, names(node.children)] : node.name))

const flush = async () => { for (let i = 0; i < 20; i += 1) { await Promise.resolve(); await nextTick() } }
const components = Object.fromEntries(Object.entries(QuasarClient).filter(([name, value]) => /^Q[A-Z]/.test(name) && value?.name))
let app
let pinia

beforeEach(() => {
  vi.clearAllMocks()
  isOnline.mockReturnValue(true)
  setLocale('en')
  pinia = createPinia()
  setActivePinia(pinia)
})
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; setLocale('en') })

async function mount(component, props) {
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(component, props) })
  app.use(pinia).use(i18n).use(QuasarClient.Quasar, { components, plugins: { Notify: QuasarClient.Notify } })
  app.mount(el)
  await flush()
}

function fillStore(categories, products = []) {
  const store = useInventoryStore()
  store.categories = categories
  store.categoryTree = buildCategoryTree(categories)
  store.products = products
  return store
}

const button = text => [...document.querySelectorAll('button')].find(item => item.textContent.includes(text))
async function type(test, value) {
  const input = document.querySelector(`input[data-test="${test}"], [data-test="${test}"] input`)
  input.value = value
  input.dispatchEvent(new Event('input', { bubbles: true }))
  await flush()
}

describe('the category tree', () => {
  it('moves before, after and into another category, but not into itself', () => {
    const move = (id, target, place) => names(buildCategoryTree(moveInList(list(), id, dropMove(list(), id, target, place)))).map(item => [item].flat()[0])
    expect(move(3, 2, 'before')).toEqual(['Audio', 'Video', 'Lighting'])
    expect(move(1, 2, 'after')).toEqual(['Lighting', 'Audio', 'Video'])
    expect(move(1, 3, 'after')).toEqual(['Lighting', 'Video', 'Audio'])
    expect(names(buildCategoryTree(moveInList(list(), 2, dropMove(list(), 2, 1, 'inside'))))).toEqual([
      ['Audio', ['Speakers', ['Cables', ['XLR']], 'Lighting']], 'Video',
    ])
    expect(dropMove(list(), 1, 6, 'inside')).toBeNull()
    expect(dropMove(list(), 1, 1, 'after')).toBeNull()
  })

  it('steps up and down, and stops at the ends', () => {
    expect(stepMove(list(), 1, -1)).toBeNull()
    expect(stepMove(list(), 3, 1)).toBeNull()
    expect(stepMove(list(), 2, -1)).toEqual({ parent_id: null, before_id: 1 })
    expect(stepMove(list(), 1, 1)).toEqual({ parent_id: null, before_id: 3 })
    expect(stepMove(list(), 2, 1)).toEqual({ parent_id: null, before_id: null })
  })

  it('puts a new category by name among untouched ones, and last once they have an order', () => {
    expect(nextSortOrder(list(), 1)).toBe(0)
    expect(nextSortOrder(moveInList(list(), 3, { parent_id: null, before_id: 1 }), null)).toBe(3)
    expect(nextSortOrder(list(), 2)).toBe(0)
  })

  it('leaves inactive categories out of the choice, except the one a product has', () => {
    const tree = buildCategoryTree([cat(1, 'Audio', null, { is_active: false }), cat(2, 'Speakers', 1)])
    expect(categoryOptions(tree, t, { activeOnly: true })).toEqual([{ label: 'Audio / Speakers', value: 2 }])
    expect(categoryOptions(tree, t, { activeOnly: true, keep: 1 })).toHaveLength(2)
  })

  it('finds a category with everything in it, and the way to it', () => {
    const label = nodes => nodes.map(node => ({ ...node, label: node.name, children: label(node.children) }))
    const nodes = label(buildCategoryTree(list()))
    expect(names(searchTree(nodes, 'cabl'))).toEqual([['Audio', [['Cables', ['XLR']]]]])
    expect(searchTree(nodes, 'nothing')).toEqual([])
    expect([...withDescendants(list(), 5)]).toEqual([5, 6])
  })
})

describe('names per language', () => {
  const plan = (category, name, others, locale) => planCategoryNames(category, { name, others }, locale)

  it('renames a suggested category in Swedish without touching the English name', () => {
    const speakers = cat(4, 'Speakers')
    const form = categoryNameForm(speakers, 'sv')
    expect(form).toEqual({ name: 'Högtalare', others: { en: 'Speakers' } })
    expect(plan(speakers, form.name, form.others, 'sv')).toEqual({ name: 'Speakers', translations: {} })
    expect(plan(speakers, 'PA', form.others, 'sv')).toEqual({ name: 'Speakers', translations: { sv: 'PA' } })
    expect(categoryNameForm(cat(4, 'Speakers', null, { translations: { sv: 'PA' } }), 'sv').name).toBe('PA')
  })

  it('keeps the Swedish name when a suggested category is renamed in English', () => {
    const speakers = cat(4, 'Speakers')
    expect(plan(speakers, 'PA', { sv: 'Högtalare' }, 'en')).toEqual({ name: 'PA', translations: { sv: 'Högtalare' } })
  })

  it('keeps the English name of one that is called the same in both languages', () => {
    const xlr = cat(6, 'XLR')
    expect(plan(xlr, 'XLR-kablage', { en: '' }, 'sv')).toEqual({ name: 'XLR', translations: { sv: 'XLR-kablage' } })
  })

  it('keeps the order of the server for names it sorts in its own way', () => {
    const own = [cat(1, 'Audio'), cat(2, 'Video'), cat(3, 'Övrigt')]
    expect(stepMove(own, 1, 1)).toEqual({ parent_id: null, before_id: 3 })
    expect(stepMove(own, 3, 1)).toBeNull()
  })

  it('follows the name when the other field is empty, also after a translation was cleared', () => {
    const own = cat(9, 'Tält')
    expect(categoryNameForm(own, 'sv')).toEqual({ name: 'Tält', others: { en: '' } })
    expect(plan(own, 'Partytält', { en: '' }, 'sv')).toEqual({ name: 'Partytält', translations: {} })
    const translated = cat(9, 'Tält', null, { translations: { en: 'Tents' } })
    expect(plan(translated, 'Tält', { en: '' }, 'sv')).toEqual({ name: 'Tält', translations: { en: 'Tält' } })
    expect(plan(null, 'Speakers', { sv: '' }, 'en')).toEqual({ name: 'Speakers', translations: {} })
  })

  it('shows the chosen name, also for a product with an old copy of it', () => {
    setLocale('sv')
    const speakers = cat(4, 'Speakers', null, { translations: { sv: 'PA' } })
    expect(translateCategory(speakers, t)).toBe('PA')
    expect(productCategoryName({ category_id: 4, category: 'Old' }, new Map([[4, speakers]]), t)).toBe('PA')
    expect(productCategoryName({ category_id: null, category: 'Audio' }, new Map(), t)).toBe('Ljud')
    expect(productCategoryName({ category: '' }, new Map(), t)).toBe('')
  })
})

describe('changing categories offline', () => {
  it('keeps the tree and queues every change', async () => {
    isOnline.mockReturnValue(false)
    const store = fillStore(list(), [{ id: 1, category_id: 5, category: 'Cables' }])
    await store.updateCategory(5, { name: 'Leads', parent_id: 1, sort_order: 0, is_active: true })
    await store.saveCategoryTranslations(5, { sv: 'Sladdar' })
    await store.moveCategory(3, { parent_id: null, before_id: 1 })
    await store.deleteCategory(2)
    expect(names(store.categoryTree)).toEqual(['Video', ['Audio', ['Speakers', ['Leads', ['XLR']]]]])
    expect(store.products[0].category).toBe('Leads')
    expect(store.categoryById.get(5).translations).toEqual({ sv: 'Sladdar' })
    expect(queueMutation.mock.calls.map(([request]) => [request.method, request.url])).toEqual([
      ['put', `${URL_}/5`], ['post', `${URL_}/5/translations`], ['post', `${URL_}/3/move`], ['delete', `${URL_}/2`],
    ])
    expect(queueMutation.mock.calls[3][0].params).toEqual({ include_children: true })
    expect(api.post).not.toHaveBeenCalled()
  })
})

it('moves a location offline, in the list and in the tree, and queues it', async () => {
  isOnline.mockReturnValue(false)
  const store = useInventoryStore()
  await store.moveZone(0, {}).catch(() => {}) // the first use reads the saved copy
  queueMutation.mockClear()
  store.zones = [
    cat(1, 'Hall', null, { site_id: 1, effective_site_id: 1 }), cat(2, 'Rack A', 1, { effective_site_id: 1 }),
    cat(3, 'Rack B', 1, { effective_site_id: 1 }), cat(4, 'Yard', null, { site_id: 2, effective_site_id: 2 }), cat(5, 'Shelf', 3, { effective_site_id: 1 }),
  ]
  await store.moveZone(2, dropMove(store.zones, 2, 3, 'after'))
  expect(names(store.zoneTree)).toEqual([['Hall', [['Rack B', ['Shelf']], 'Rack A']], 'Yard'])
  await store.moveZone(3, dropMove(store.zones, 3, 4, 'inside'))
  expect(names(store.zoneTree)).toEqual([['Hall', ['Rack A']], ['Yard', [['Rack B', ['Shelf']]]]])
  expect(store.zones.map(zone => zone.effective_site_id)).toEqual([1, 1, 2, 2, 2])
  expect(queueMutation.mock.calls.map(([request]) => [request.url, request.data])).toEqual([
    ['/api/v1/inventory/zones/2/move', { parent_id: 1, before_id: null }],
    ['/api/v1/inventory/zones/3/move', { parent_id: 4, before_id: null }],
  ])
  expect(api.post).not.toHaveBeenCalled()
})

it('offers only the suggestions that are missing', () => {
  const existing = [{ name: 'Audio', children: [{ name: 'Speakers', children: [] }] }, { name: 'Video', children: [] }]
  const tree = buildTree([['Audio', 'Speakers'], ['Audio', 'Mixers'], ['Video'], ['Power']], existing, t)
  expect(flatten(addable(tree)).map(node => node.path.join('>'))).toEqual(['Audio', 'Audio>Mixers', 'Power'])
})

it('does not suggest a renamed category again, and keeps two that look alike apart', () => {
  setLocale('sv')
  const renamed = [{ name: 'PA', translations: { sv: 'Högtalare' }, children: [] }]
  expect(addable(buildTree([['Speakers']], renamed, t))).toEqual([])
  const alike = [{ name: 'Speakers', translations: { sv: 'PA' }, children: [] }, { name: 'PA', children: [] }]
  expect(buildTree([], alike, t)).toHaveLength(2)
})

it('removes a suggestion and keeps the one it was in', () => {
  const tree = buildTree([['Audio', 'Cables', 'XLR'], ['Video']], [], t)
  expect(leafPaths(removeNode(tree, '/audio/cables/xlr'))).toEqual([['Audio', 'Cables'], ['Video']])
  expect(leafPaths(removeNode(tree, '/audio'))).toEqual([['Video']])
})

describe('the category screens', () => {
  it('saves a Swedish rename as a Swedish name', async () => {
    setLocale('sv')
    const store = fillStore(list())
    api.get.mockResolvedValue({ data: list() })
    api.put.mockResolvedValue({ data: cat(4, 'Speakers', 1) })
    await mount(CategoryDialog, { modelValue: true, category: store.categoryById.get(4) })
    await type('category-name', 'PA')
    button('Spara').click()
    await flush()
    expect(api.put).toHaveBeenCalledWith(`${URL_}/4`, { name: 'Speakers', parent_id: 1, is_active: true, sort_order: 0 })
    expect(api.post.mock.calls).toEqual([[`${URL_}/4/translations`, { locale: 'sv', name: 'PA' }]])
  })

  it('explains why a used category stays, and names what goes along with an unused one', async () => {
    const products = [{ id: 1, category_id: 6 }]
    const store = fillStore(list(), products)
    await mount(DeleteCategoryDialog, { modelValue: true, category: store.categoryById.get(1) })
    expect(document.body.textContent).toContain(t('inventory.categoryTools.deleteUsed', { name: 'Audio', count: 1 }))
    expect(button('Delete')).toBeUndefined()
    store.products = []
    await flush()
    expect(document.body.textContent).toContain('Speakers, Cables, XLR')
    expect(button('Delete')).toBeTruthy()
  })

  it('lets only an admin change them, and counts the products in a category and below it', async () => {
    fillStore(list(), [{ id: 1, category_id: 6 }, { id: 2, category_id: 1 }, { id: 3, category_id: 1, product_type: 'rental' }])
    const auth = useAuthStore()
    auth.me = { id: 1, role: 'manager' }
    const shown = vi.fn()
    await mount(InventoryCategoriesTab, { onShowProducts: shown })
    const row = document.querySelector('[data-test="category-1"]')
    expect(row.getAttribute('draggable')).toBe('false')
    expect(button('New category')).toBeUndefined()
    const count = row.querySelector('button')
    expect(count.textContent).toContain('2')
    count.click()
    expect(shown).toHaveBeenCalledWith(1)

    auth.me = { id: 1, role: 'admin' }
    await flush()
    expect(document.querySelector('[data-test="category-1"]').getAttribute('draggable')).toBe('true')
    expect(button('New category')).toBeTruthy()
  })
})

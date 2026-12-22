import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const get = vi.hoisted(() => vi.fn())
vi.mock('../../src/boot/axios', () => ({ api: { get } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(async () => {}),
  isOnline: () => true,
  queueMutation: vi.fn(),
  readSnapshot: vi.fn(async () => null),
}))

import { fetchAllPages } from '../../src/utils/fetch-all-pages'
import { useCompaniesStore } from '../../src/stores/companies'
import { useJobsStore } from '../../src/stores/jobs'
import { usePersonsStore } from '../../src/stores/persons'
import { useProjectsStore } from '../../src/stores/projects'
import { usePurchasingStore } from '../../src/stores/purchasing'
import { useVenuesStore } from '../../src/stores/venues'

const rows = Array.from({ length: 1201 }, (_, i) => ({ id: i + 1 }))

// Answers like the server: 100 rows unless the caller asks for more.
function serve(url, { params = {} } = {}) {
  if (url.endsWith('/requirements')) return Promise.resolve({ data: [] })
  const { skip = 0, limit = 100 } = params
  return Promise.resolve({ data: { items: rows.slice(skip, skip + limit), total: rows.length, has_more: skip + limit < rows.length } })
}

beforeEach(() => {
  setActivePinia(createPinia())
  get.mockReset().mockImplementation(serve)
})

describe('long lists', () => {
  it.each([
    ['jobs', useJobsStore],
    ['companies', useCompaniesStore],
    ['persons', usePersonsStore],
    ['venues', useVenuesStore],
    ['projects', useProjectsStore],
  ])('loads every row of %s', async (name, useStore) => {
    const store = useStore()
    await store.fetchAll()
    expect(store[name]).toEqual(rows)
  })

  it('keeps the order when a later page answers first', async () => {
    let release
    const secondPage = new Promise(resolve => { release = resolve })
    get.mockImplementation(async (url, options) => {
      if (options.params.skip === 500) await secondPage
      if (options.params.skip === 1000) release()
      return serve(url, options)
    })
    expect(await fetchAllPages('/x')).toEqual(rows)
  })

  it('reads on when the list grows past its last page', async () => {
    let total = 1000
    get.mockImplementation((url, { params: { skip, limit } }) => {
      const list = rows.slice(0, total)
      total += 1
      return Promise.resolve({ data: { items: list.slice(skip, skip + limit), total: list.length, has_more: skip + limit < list.length } })
    })
    expect((await fetchAllPages('/x')).length).toBeGreaterThan(1000)
  })

  it('loads at most three pages at a time, for all lists together', async () => {
    let open = 0
    let most = 0
    get.mockImplementation(async (url, options) => {
      open += 1
      most = Math.max(most, open)
      await new Promise(resolve => setTimeout(resolve, 1))
      open -= 1
      return serve(url, options)
    })
    const lists = await Promise.all(['/a', '/b', '/c', '/d'].map(url => fetchAllPages(url)))
    expect(lists).toEqual([rows, rows, rows, rows])
    expect(most).toBe(3)
  })

  it('sends the filter with every page', async () => {
    await usePersonsStore().fetchAll({ company_id: 7 })
    expect(get.mock.calls).toHaveLength(3)
    expect(get.mock.calls.every(([, { params }]) => params.company_id === 7)).toBe(true)
  })

  it('starts again when a row was deleted while the pages loaded', async () => {
    let list = rows
    get.mockImplementation((url, { params: { skip, limit } }) => {
      const data = { items: list.slice(skip, skip + limit), total: list.length, has_more: skip + limit < list.length }
      if (list === rows) list = rows.filter(row => row.id !== 10)
      return Promise.resolve({ data })
    })
    expect(await fetchAllPages('/x')).toEqual(rows.filter(row => row.id !== 10))
    expect(get).toHaveBeenCalledTimes(6)
  })

  it('gives up on a list that never settles, without repeating a row', async () => {
    get.mockImplementation((url, { params: { skip } }) =>
      Promise.resolve({ data: { items: skip ? [{ id: 2 }, { id: 3 }] : [{ id: 1 }, { id: 2 }], total: 4, has_more: !skip } }))
    expect(await fetchAllPages('/x')).toEqual([{ id: 1 }, { id: 2 }, { id: 3 }])
    expect(get).toHaveBeenCalledTimes(6)
  })

  it('fails as a whole when a later page fails', async () => {
    get.mockImplementationOnce(serve).mockRejectedValueOnce(new Error('offline'))
    await expect(fetchAllPages('/x')).rejects.toThrow('offline')
  })

  it('asks for at most 200 catalog items at a time', async () => {
    get.mockImplementation((url, { params }) => Promise.resolve({ data: params.ids.split(',').map(id => ({ id: Number(id) })) }))
    const found = await usePurchasingStore().fetchVendorProductsByIds(rows.slice(0, 450).map(row => row.id))
    expect(found).toHaveLength(450)
    expect(get.mock.calls.map(([, { params }]) => params.limit)).toEqual([200, 200, 50])
  })
})

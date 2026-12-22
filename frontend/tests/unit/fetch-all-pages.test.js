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

  it('sends the filter with every page', async () => {
    await usePersonsStore().fetchAll({ company_id: 7 })
    expect(get.mock.calls).toHaveLength(3)
    expect(get.mock.calls.every(([, { params }]) => params.company_id === 7)).toBe(true)
  })

  it('keeps one copy of a row that moved to the next page', async () => {
    get.mockResolvedValueOnce({ data: { items: [{ id: 1 }, { id: 2 }], has_more: true } })
      .mockResolvedValueOnce({ data: { items: [{ id: 2 }, { id: 3 }], has_more: false } })
    expect(await fetchAllPages('/x')).toEqual([{ id: 1 }, { id: 2 }, { id: 3 }])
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

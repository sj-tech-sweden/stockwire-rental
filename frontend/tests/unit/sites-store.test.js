import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const getMock = vi.fn()
const postMock = vi.fn()
const putMock = vi.fn()
const deleteMock = vi.fn()
const snapshots = new Map()
const online = { value: true }
const queueMutation = vi.fn().mockResolvedValue({})

vi.mock('../../src/boot/axios', () => ({
  api: {
    get: (...args) => getMock(...args),
    post: (...args) => postMock(...args),
    put: (...args) => putMock(...args),
    delete: (...args) => deleteMock(...args),
  },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(async (key, value) => { snapshots.set(key, JSON.parse(JSON.stringify(value))) }),
  readSnapshot: vi.fn(async key => snapshots.get(key) ?? null),
  isOnline: () => online.value,
  queueMutation: (...args) => queueMutation(...args),
}))

import { useSitesStore } from '../../src/stores/sites'

const main = { id: 1, code: 'MAIN', name: 'Main warehouse', is_default: true, is_active: true, zone_count: 4 }
const north = { id: 2, code: 'N', name: 'North', is_default: false, is_active: true, zone_count: 1 }

describe('sites store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    snapshots.clear()
    online.value = true
    for (const mock of [getMock, postMock, putMock, deleteMock, queueMutation]) mock.mockReset()
    queueMutation.mockResolvedValue({})
    getMock.mockResolvedValue({ data: [main, north] })
  })

  it('is single-site until a second active site exists, and an inactive one does not count', async () => {
    getMock.mockResolvedValue({ data: [main] })
    const store = useSitesStore()
    await store.fetchAll()
    expect(store.multiSite).toBe(false)

    getMock.mockResolvedValue({ data: [main, { ...north, is_active: false }] })
    await store.fetchAll()
    expect(store.multiSite).toBe(false)

    getMock.mockResolvedValue({ data: [main, north] })
    await store.fetchAll()
    expect(store.multiSite).toBe(true)
    expect(store.siteName(2)).toBe('North')
  })

  it("starts from the user's own site, else the default site", async () => {
    getMock.mockImplementation(async url => ({ data: url.endsWith('/me/default') ? { site_id: 2 } : [main, north] }))
    const store = useSitesStore()
    await store.fetchAll()
    expect(store.currentSiteId).toBe(1)
    await store.fetchMine()
    expect(store.currentSiteId).toBe(2)
    putMock.mockResolvedValue({ data: { site_id: null } })
    await store.setMySite(null)
    expect(store.currentSiteId).toBe(1)
    expect(putMock).toHaveBeenCalledWith('/api/v1/sites/me/default', { site_id: null })
  })

  it('serves the cached sites when the fetch fails offline', async () => {
    const store = useSitesStore()
    await store.fetchAll()
    setActivePinia(createPinia())
    online.value = false
    getMock.mockRejectedValue(new Error('Network Error'))
    const fresh = useSitesStore()
    await fresh.fetchAll()
    expect(fresh.sites.map(site => site.id)).toEqual([1, 2])
    expect(fresh.multiSite).toBe(true)
  })

  it('queues writes while offline and shows them at once, never failing', async () => {
    const store = useSitesStore()
    await store.fetchAll()
    online.value = false

    const created = await store.createSite({ code: 'S', name: 'South', mqtt_warehouse_id: null, is_default: false })
    expect(created._offline_queued).toBe(true)
    expect(queueMutation).toHaveBeenCalledWith({ method: 'post', url: '/api/v1/sites', data: expect.objectContaining({ code: 'S' }), clientTempId: created.id })

    await store.updateSite(2, { name: 'Northern', is_default: true })
    expect(store.sites.find(site => site.id === 2)).toMatchObject({ name: 'Northern', is_default: true })
    expect(store.sites.find(site => site.id === 1).is_default).toBe(false) // only one default
    expect(queueMutation).toHaveBeenCalledWith({ method: 'put', url: '/api/v1/sites/2', data: { name: 'Northern', is_default: true } })

    await store.deleteSite(created.id)
    expect(store.sites.some(site => site.id === created.id)).toBe(false)
    expect(queueMutation).toHaveBeenCalledWith({ method: 'delete', url: `/api/v1/sites/${created.id}` })
    expect(postMock).not.toHaveBeenCalled()
  })

  it('reloads after an online write because a new default demotes the old one', async () => {
    const store = useSitesStore()
    postMock.mockResolvedValue({ data: {} })
    getMock.mockResolvedValue({ data: [{ ...main, is_default: false }, { ...north, is_default: true }] })
    await store.createSite({ code: 'N', name: 'North', is_default: true })
    expect(postMock).toHaveBeenCalledWith('/api/v1/sites', expect.objectContaining({ code: 'N' }))
    expect(store.defaultSite.id).toBe(2)
  })

  it('forgets a deleted site the user had picked', async () => {
    getMock.mockImplementation(async url => ({ data: url.endsWith('/me/default') ? { site_id: 2 } : [main, north] }))
    deleteMock.mockResolvedValue({})
    const store = useSitesStore()
    await store.fetchAll()
    await store.fetchMine()
    await store.deleteSite(2)
    expect(store.mySiteId).toBeNull()
    expect(store.sites.map(site => site.id)).toEqual([1])
  })
})

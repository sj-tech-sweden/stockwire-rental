import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const apiGet = vi.fn()
const apiPost = vi.fn()
const online = { value: true }
const cache = new Map()

vi.mock('../../src/boot/axios', () => ({
  api: {
    get: (...args) => apiGet(...args),
    post: (...args) => apiPost(...args),
  },
}))

vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: async (key, value) => {
    cache.set(key, value)
  },
  readSnapshot: async key => cache.get(key) ?? null,
  isOnline: () => online.value,
  listQueuedMutations: async () => [],
  realId: id => id,
  queueMutation: async () => {},
}))

import { usePackingStore } from '../../src/stores/packing'

function pickList(jobId) {
  const first = { requirement_id: 1, product_name: 'Cable', kind: 'device', quantity: 1, asset_tag: 'T-1', zone_id: 1, zone_path: 'Rack A', device_id: 11 }
  const second = { requirement_id: 1, product_name: 'Cable', kind: 'device', quantity: 1, asset_tag: 'T-2', zone_id: 2, zone_path: 'Rack B', device_id: 12 }
  return {
    job_id: jobId,
    job_code: `J-${jobId}`,
    groups: [
      { zone_id: 1, zone_path: 'Rack A', items: [first] },
      { zone_id: 2, zone_path: 'Rack B', items: [second] },
    ],
    next_item: first,
    shortages: [],
  }
}

describe('packing pick list', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    apiGet.mockReset()
    apiPost.mockReset()
    cache.clear()
    online.value = true
  })

  it('refreshes only followed jobs on packing.updated', async () => {
    const store = usePackingStore()
    apiGet.mockImplementation(async url => ({ data: pickList(Number(url.match(/jobs\/(\d+)/)[1])) }))

    const release = store.followPickList(7)
    await vi.waitFor(() => expect(store.pickLists[7]).toBeTruthy())
    apiGet.mockClear()

    store.onPackingUpdated({ job_id: 9 })
    expect(apiGet).not.toHaveBeenCalled()

    store.onPackingUpdated({ job_id: 7 })
    expect(apiGet).toHaveBeenCalledTimes(1)
    release()
  })

  it('reads the cached list when offline and keeps it per job', async () => {
    const store = usePackingStore()
    apiGet.mockResolvedValue({ data: pickList(7) })
    await store.refreshPickList(7)

    store.pickLists = {}
    online.value = false
    apiGet.mockClear()
    await store.refreshPickList(7)
    expect(apiGet).not.toHaveBeenCalled()
    expect(store.pickLists[7].job_code).toBe('J-7')
  })

  it('takes a unit off the list when its scan is queued offline', async () => {
    const store = usePackingStore()
    apiGet.mockResolvedValue({ data: pickList(7) })
    store.followPickList(7)
    await vi.waitFor(() => expect(store.pickLists[7]).toBeTruthy())

    online.value = false
    await store.submitScan(3, 't-1')

    const list = store.pickLists[7]
    expect(list.groups.flatMap(group => group.items).map(item => item.asset_tag)).toEqual(['T-2'])
    expect(list.next_item.asset_tag).toBe('T-2')
  })

  it('does not send LED commands while offline, and turns off only its own bins', async () => {
    const store = usePackingStore()
    store.pickLists = { 7: pickList(7) }
    store.setLightCount(2)
    online.value = false
    const release = store.followLights(7)
    await Promise.resolve()
    expect(apiPost).not.toHaveBeenCalled()
    release()
    expect(apiPost).not.toHaveBeenCalled()
  })

  it('switches off only the bins this device lit when it stops following', async () => {
    const store = usePackingStore()
    store.pickLists = { 7: pickList(7) }
    store.setLightCount(2)
    apiPost.mockResolvedValue({ data: { lit_bins: 2, controllers_notified: 1, unlit_zones: [], lit_mapping_ids: [41, 42] } })
    const release = store.followLights(7)
    await vi.waitFor(() => expect(apiPost).toHaveBeenCalledTimes(1))
    expect(apiPost.mock.calls[0][1]).toEqual({ count: 2, previous_mapping_ids: [] })

    apiPost.mockClear()
    apiPost.mockResolvedValue({ data: { lit_bins: 0, controllers_notified: 1, unlit_zones: [], lit_mapping_ids: [] } })
    release()
    await vi.waitFor(() => expect(apiPost).toHaveBeenCalledTimes(1))
    expect(apiPost.mock.calls[0][1]).toEqual({ count: 0, previous_mapping_ids: [41, 42] })
  })
})

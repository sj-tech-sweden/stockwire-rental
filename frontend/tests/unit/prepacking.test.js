import { readdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const apiGet = vi.fn()
const apiRequest = vi.fn()
const queueMutation = vi.fn(async () => {})
const online = { value: true }
const routesOn = { value: true }
const cache = new Map()

vi.mock('../../src/boot/axios', () => ({
  api: { get: (...args) => apiGet(...args), request: (...args) => apiRequest(...args) },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: async (key, value) => { cache.set(key, value) },
  readSnapshot: async key => cache.get(key) ?? null,
  isOnline: () => online.value,
  newChangeId: () => 'change-1',
  changeHeaders: id => ({ 'X-Change-Id': id }),
  queueMutation: (...args) => queueMutation(...args),
}))
vi.mock('../../src/stores/modules', () => ({ useModulesStore: () => ({ isOn: () => routesOn.value }) }))
vi.mock('../../src/stores/routePlanner', () => ({ useRoutePlannerStore: () => ({ vehicles: [] }) }))

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'
import { usePrepackingStore } from '../../src/stores/prepacking'
import { routesForJob } from '../../src/utils/job-routes'
import {
  addQueuedHomeLoad, addQueuedPrepack, changeVehicleInView, groupByPlace, groupByVehicle, prepackedTree, withoutItems,
} from '../../src/utils/prepacking'

const line = (id, extra = {}) => ({
  id, device_id: id * 10, asset_tag: `T-${id}`, product_id: 1, product_name: 'Lamp', quantity: 1, is_case: false, case_device_id: null, ...extra,
})
// Case 1 holds case 2, which holds lamp 3. Lamp 4 is loose.
const view = () => ({
  lines: [
    line(1, { is_case: true, asset_tag: 'CASE-1' }),
    line(2, { is_case: true, asset_tag: 'CASE-2', case_device_id: 10 }),
    line(3, { case_device_id: 20 }),
    line(4),
  ],
  taken: [line(5)],
})
const loads = () => ({
  entries: [
    { device_id: 10, product_id: 1, asset_tag: 'CASE-1', quantity: 1, out: [{ vehicle_id: 7, quantity: 1 }], home: [] },
    { device_id: null, product_id: 2, asset_tag: null, quantity: 5, out: [{ vehicle_id: 7, quantity: 3 }, { vehicle_id: null, quantity: 1 }], home: [] },
  ],
  left_at_venue: 6,
  anything_loaded_home: false,
})

describe('what is prepacked', () => {
  it('becomes a tree of cases, with what is in no case apart', () => {
    const tree = prepackedTree(view())
    expect(tree.cases.map(item => [item.case_device_id, item.parent_case_device_id])).toEqual([[10, null], [20, 10]])
    expect(tree.cases[1].lines.map(item => item.id)).toEqual([3])
    expect(tree.loose.map(item => item.id)).toEqual([1, 4])
  })

  it('goes with its case, also from a case in a case', () => {
    expect(withoutItems(view(), [1]).lines.map(item => item.id)).toEqual([4])
    expect(withoutItems(view(), [5]).taken).toEqual([])
  })

  it('shows a scan that waits to be sent, in the open case', () => {
    let next = addQueuedPrepack(view(), { scan_code: 'NEW', into_case: 'CASE-1' }, -100)
    expect(next.lines.at(-1)).toMatchObject({ asset_tag: 'NEW', case_device_id: 10, queued: true })
    // Scanning something again moves it instead of showing it twice.
    next = addQueuedPrepack(next, { scan_code: 'T-4', into_case: 'CASE-1' }, -200)
    expect(next.lines.filter(item => item.asset_tag === 'T-4')).toHaveLength(1)
    expect(next.lines.find(item => item.asset_tag === 'T-4').case_device_id).toBe(10)
    // A case that was opened without a connection isn't known yet.
    next = addQueuedPrepack(next, { scan_code: 'NEW-2', into_case: 'CASE-9' }, -300)
    expect(prepackedTree(next).cases.find(item => item.asset_tag === 'CASE-9').lines).toHaveLength(1)
  })
})

describe('what is loaded in which vehicle', () => {
  it('is grouped by vehicle, with the rest apart', () => {
    const groups = groupByVehicle(loads(), 'out', [9])
    expect(groups.vehicles).toHaveLength(1)
    expect(groups.vehicles[0].entries.map(entry => entry.quantity)).toEqual([1, 3])
    expect(groups.without.map(entry => entry.quantity)).toEqual([1])
    expect(groups.rest.map(entry => entry.quantity)).toEqual([1])
  })

  it('counts what is left at the venue while a change waits', () => {
    const scanned = addQueuedHomeLoad(loads(), { scan_code: 'CASE-1', vehicle_id: 7 })
    expect(scanned).toMatchObject({ left_at_venue: 5, anything_loaded_home: true })
    const all = changeVehicleInView(scanned, { direction: 'home', product_id: 2, vehicle_id: 7 })
    expect(all.left_at_venue).toBe(0)
    expect(changeVehicleInView(all, { direction: 'home', device_id: 10, unload: true }).left_at_venue).toBe(1)
  })

  it('groups the unpack list by place', () => {
    expect(groupByPlace([line(1, { place: 'A' }), line(2), line(3, { place: 'A' })]).map(group => [group.place, group.lines.length]))
      .toEqual([['A', 2], ['', 1]])
  })
})

describe('routes a job can be added to', () => {
  it('leaves out finished routes and those that have the job, nearest in time first', () => {
    const routes = [
      { id: 1, status: 'planned', start_date: '2027-03-20', stops: [] },
      { id: 2, status: 'planned', start_date: '2027-03-02', stops: [{ job_id: 9 }] },
      { id: 3, status: 'completed', start_date: '2027-03-01', stops: [] },
      { id: 4, status: 'planned', start_date: '2027-03-01', stops: [{ job_id: 5 }] },
    ]
    expect(routesForJob(routes, { id: 5, start_date: '2027-03-01' }).map(route => route.id)).toEqual([2, 1])
  })
})

describe('prepacking store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    apiGet.mockReset()
    apiRequest.mockReset()
    queueMutation.mockClear()
    cache.clear()
    window.localStorage.clear()
    online.value = true
    routesOn.value = true
  })

  it('refreshes only what a page follows', async () => {
    apiGet.mockResolvedValue({ data: view() })
    const store = usePrepackingStore()
    const stop = store.follow('prepacked', 3)
    await vi.waitFor(() => expect(store.prepacked[3]).toBeTruthy())
    apiGet.mockClear()
    await store.refreshFollowed({ jobId: 4 })
    await store.refreshFollowed({ kind: 'transport' })
    expect(apiGet).not.toHaveBeenCalled()
    await store.refreshFollowed({ jobId: 3 })
    expect(apiGet).toHaveBeenCalledOnce()
    stop()
    await store.refreshFollowed()
    expect(apiGet).toHaveBeenCalledOnce()
  })

  it('queues an undo without a connection and shows it right away', async () => {
    apiGet.mockResolvedValue({ data: view() })
    const store = usePrepackingStore()
    await store.refresh('prepacked', 3)
    online.value = false
    expect(await store.undo(3, [1])).toEqual({ queued: true })
    expect(queueMutation).toHaveBeenCalledWith(expect.objectContaining({ url: '/api/v1/warehouse/packing/jobs/3/prepacked/undo', data: { item_ids: [1] } }))
    expect(store.prepacked[3].lines.map(item => item.id)).toEqual([4])
  })

  it('keeps the id of a change that got no answer, and reports one that was refused', async () => {
    const store = usePrepackingStore()
    apiRequest.mockRejectedValueOnce(new Error('timeout'))
    await store.unpack([1])
    expect(apiRequest.mock.calls[0][0].headers).toEqual({ 'X-Change-Id': 'change-1' })
    expect(queueMutation).toHaveBeenCalledWith(expect.objectContaining({ id: 'change-1' }))
    queueMutation.mockClear()
    apiRequest.mockRejectedValueOnce(Object.assign(new Error('no'), { response: { status: 409 } }))
    await expect(store.unpack([1])).rejects.toThrow('no')
    expect(queueMutation).not.toHaveBeenCalled()
  })

  it('takes a scan that is loaded offline out of what is left to load', async () => {
    apiGet.mockResolvedValue({ data: view() })
    const store = usePrepackingStore()
    await store.noteQueuedScan(3, 'pack', { scan_code: 'CASE-1' })
    expect(store.prepacked[3].lines.map(item => item.id)).toEqual([4])
  })

  it('suggests the planned vehicle when there is one, and remembers the choice', async () => {
    const store = usePrepackingStore()
    const planned = ids => ({ data: { out: ids.map(id => ({ vehicle_id: id, planned: true })), home: [], routes: [] } })
    apiGet.mockResolvedValue(planned([7]))
    await store.refresh('transport', 3)
    expect(store.vehicleFields(3, 'pack')).toEqual({ vehicle_id: 7 })
    expect(store.vehicleFields(3, 'prepack')).toEqual({})
    expect(store.vehicleFields(3, 'load_home')).toEqual({})
    store.chooseVehicle(3, 'out', null)
    expect(store.vehicleFields(3, 'pack')).toEqual({})
    store.chooseVehicle(3, 'out', 8)
    expect(store.vehicleFields(3, 'pack')).toEqual({ vehicle_id: 8 })
    apiGet.mockResolvedValue(planned([7, 9]))
    await store.refresh('transport', 4)
    expect(store.vehicleFor(4, 'out')).toBeNull()
  })

  it('knows nothing about vehicles when the route planner is off', async () => {
    routesOn.value = false
    const store = usePrepackingStore()
    store.chooseVehicle(3, 'out', 8)
    await store.refresh('transport', 3)
    expect(apiGet).not.toHaveBeenCalled()
    expect(store.vehicleFields(3, 'pack')).toEqual({})
  })

  it('unpacks a scanned thing offline and says where it goes', async () => {
    apiGet.mockResolvedValue({ data: [{ case_tag: 'CASE-1', lines: [line(3, { place: 'Shelf A' }), line(4)] }] })
    const store = usePrepackingStore()
    await store.fetchToUnpack()
    online.value = false
    const { queued, answer } = await store.scanUnpacked('T-3')
    expect(queued).toBe(true)
    expect(answer).toMatchObject({ message_code: 'unpacked_to', message_params: { place: 'Shelf A' } })
    expect(store.toUnpack[0].lines.map(item => item.id)).toEqual([4])
    await store.scanUnpacked('CASE-1')
    expect(store.toUnpack).toEqual([])
  })
})

describe('texts', () => {
  const lookup = (messages, key) => key.split('.').reduce((node, part) => node?.[part], messages)
  const paths = (value, prefix = '') => (value && typeof value === 'object'
    ? Object.entries(value).flatMap(([key, child]) => paths(child, `${prefix}.${key}`)) : [prefix])

  it('exist in both languages', () => {
    for (const key of ['warehouse.prepack', 'jobs.transport', 'help.articles.warehousePacking', 'help.articles.returnCheckIn', 'help.articles.routePlanner']) {
      expect(paths(lookup(sv, key)).sort(), key).toEqual(paths(lookup(en, key)).sort())
    }
    const files = ['components', 'components/warehouse', 'composables', 'pages', 'utils'].flatMap(dir => (
      readdirSync(resolve(process.cwd(), 'src', dir), { withFileTypes: true })
        .filter(entry => entry.isFile()).map(entry => resolve(process.cwd(), 'src', dir, entry.name))
    ))
    for (const file of files) {
      for (const [, key] of readFileSync(file, 'utf8').matchAll(/['"`]((?:warehouse\.prepack|jobs\.transport)\.[A-Za-z_.]+)['"`]/g)) {
        expect(typeof lookup(en, key), key).toBe('string')
      }
    }
  })
})

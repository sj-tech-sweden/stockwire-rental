import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

const api = { get: vi.fn(), post: vi.fn() }
const online = { value: true }
const cache = new Map()
const queued = []

vi.mock('../../src/boot/axios', () => ({
  api: { get: (...args) => api.get(...args), post: (...args) => api.post(...args) },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: async (key, value) => { cache.set(key, value) },
  readSnapshot: async key => cache.get(key) ?? null,
  isOnline: () => online.value,
  listQueuedMutations: async () => [],
  realId: id => id,
  queueMutation: async row => { queued.push(row) },
  newChangeId: () => 'change-1',
  changeHeaders: id => ({ 'X-Change-Id': id }),
}))

import { useOpenCase } from '../../src/composables/useOpenCase'
import { usePackingStore } from '../../src/stores/packing'
import { addQueuedScan, caseTree, isInside, moveInView, summarizeLines } from '../../src/utils/job-cases'

const mic = { device_id: 10, asset_tag: 'MIC-1', product_id: 1, product_name: 'Microphone', quantity: 1, is_case: false, state: 'out' }
const cable = { device_id: null, asset_tag: null, product_id: 2, product_name: 'Cable', quantity: 8, is_case: false, state: 'out' }
const caseB = { device_id: 2, asset_tag: 'B', product_id: 9, product_name: 'Case', quantity: 1, is_case: true, state: 'out' }

// B is in A, and the server sends B first.
function view() {
  return {
    job_id: 7,
    cases: [
      { case_device_id: 2, asset_tag: 'B', product_name: 'Case', parent_case_device_id: 1, state: 'out', lines: [mic] },
      { case_device_id: 1, asset_tag: 'A', product_name: 'Case', parent_case_device_id: null, state: 'out', lines: [caseB, cable] },
    ],
    loose: [],
  }
}

const linesIn = (value, tag) => value.cases.find(item => item.asset_tag === tag).lines

describe('what is in which case', () => {
  it('lists a case right after the one it is in', () => {
    expect(caseTree(view()).map(item => [item.asset_tag, item.depth])).toEqual([['A', 0], ['B', 1]])
    expect(isInside(view(), 2, 1)).toBe(true)
    expect(isInside(view(), 1, 2)).toBe(false)
  })

  it('sums up equal things', () => {
    expect(summarizeLines([mic, { ...mic, device_id: 11 }, cable])).toBe('2 × Microphone, 8 × Cable')
  })

  it('moves a device, and part of the units, without changing the old view', () => {
    const before = view()
    const out = moveInView(before, { device_id: 10, to_case_id: null })
    expect(out.loose).toEqual([mic])
    expect(linesIn(out, 'B')).toEqual([])
    expect(linesIn(before, 'B')).toEqual([mic])

    let units = moveInView(before, { product_id: 2, quantity: 3, from_case_id: 1, to_case_id: 2 })
    units = moveInView(units, { product_id: 2, quantity: 2, from_case_id: 1, to_case_id: 2 })
    expect(linesIn(units, 'A').at(-1).quantity).toBe(3)
    expect(linesIn(units, 'B').at(-1).quantity).toBe(5)
  })

  it('shows scans that wait to be sent in their case', () => {
    let next = addQueuedScan(undefined, { scan_code: 'A', open_case: true })
    next = addQueuedScan(next, { scan_code: 'X', into_case: 'A' })
    expect(linesIn(next, 'A').map(line => [line.asset_tag, line.state])).toEqual([['X', 'queued']])
    // Something that is packed already moves, and isn't there twice.
    next = addQueuedScan(view(), { scan_code: 'MIC-1', into_case: 'A' })
    expect(linesIn(next, 'B')).toEqual([])
    expect(linesIn(next, 'A').at(-1)).toEqual(mic)
    expect(addQueuedScan(view(), { scan_code: 'MIC-1' })).toEqual(view())
  })
})

describe('the open case', () => {
  let store
  beforeEach(() => {
    setActivePinia(createPinia())
    window.localStorage.clear()
    api.get.mockReset().mockResolvedValue({ data: view() })
    api.post.mockReset()
    cache.clear()
    queued.length = 0
    online.value = true
    store = usePackingStore()
  })

  const answer = tag => ({ queued: false, result: { scanned_case: { device_id: 1, asset_tag: tag, product_name: 'Case' } } })

  it('goes with every scan, and closing an inner case opens the outer one again', async () => {
    const scan = vi.fn(async code => answer(code))
    const cases = useOpenCase(ref(7), { scan })
    expect(cases.scanFields()).toEqual({})
    await cases.open('A')
    expect(scan).toHaveBeenLastCalledWith('A', { open_case: true })
    await cases.open('B')
    expect(scan).toHaveBeenLastCalledWith('B', { into_case: 'A', open_case: true })
    expect(cases.scanFields()).toEqual({ into_case: 'B' })
    cases.close()
    expect(cases.scanFields()).toEqual({ into_case: 'A' })
    cases.close()
    expect(cases.scanFields()).toEqual({})
  })

  it('stays as it was when the scan was refused', async () => {
    const cases = useOpenCase(ref(7), { scan: async () => ({ queued: false, result: { result: 'rejected' } }) })
    await cases.open('MIC-1')
    expect(cases.current.value).toBe(null)
  })

  it('is remembered for each job on this device', async () => {
    const cases = useOpenCase(ref(7), { scan: async code => answer(code) })
    await cases.open('A')
    setActivePinia(createPinia())
    expect(usePackingStore().openCases).toEqual({ 7: [{ code: 'A', name: 'Case' }] })
    expect(useOpenCase(ref(8), { scan: vi.fn() }).current.value).toBe(null)
  })

  it('offers to pack in a case that was just scanned', async () => {
    const cases = useOpenCase(ref(7), { scan: async code => answer(code) })
    const scanned = { device_id: 1, asset_tag: 'A', product_name: 'Case' }
    // Loaded after it was packed: it is closed already.
    cases.noteScanned({ message_code: 'case_loaded', scanned_case: scanned })
    expect(cases.offered.value).toBeNull()
    cases.noteScanned({ scanned_case: scanned })
    expect(cases.offered.value.asset_tag).toBe('A')
    await cases.open('A')
    expect(cases.offered.value).toBe(null)
  })

  it('works offline: the scans and moves wait with their case', async () => {
    store.followJobCases(7)
    await vi.waitFor(() => expect(store.jobCases[7]).toBeTruthy())
    store.applySnapshot({ session: { id: 5, job_id: 7, mode: 'pack', version: 1 } })
    online.value = false
    const cases = useOpenCase(ref(7), {
      scan: (code, caseFields) => store.submitScan(5, code, { caseFields }),
    })
    await cases.open('NEW')
    await store.submitScan(5, 'MIC-9', { caseFields: cases.scanFields() })
    expect(queued.map(row => [row.data.scan_code, row.data.into_case, row.data.open_case])).toEqual([
      ['NEW', undefined, true],
      ['MIC-9', 'NEW', undefined],
    ])
    await vi.waitFor(() => expect(linesIn(store.jobCases[7], 'NEW').map(line => line.asset_tag)).toEqual(['MIC-9']))

    await store.moveBetweenCases(7, { device_id: 10, to_case_id: null })
    expect(queued.at(-1).url).toBe('/api/v1/warehouse/packing/jobs/7/cases/move')
    expect(store.jobCases[7].loose.map(line => line.asset_tag)).toContain('MIC-1')
  })

  it('keeps the change id of a move that got no answer', async () => {
    api.post.mockRejectedValue(new Error('Network Error'))
    expect(await store.moveBetweenCases(7, { device_id: 10, to_case_id: 1 })).toEqual({ queued: true })
    expect(queued[0].id).toBe('change-1')
  })
})

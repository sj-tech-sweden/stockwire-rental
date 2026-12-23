// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  checkBackendReachability,
  clearQueuedMutations,
  flushQueuedMutations,
  isFinalRejection,
  isOnline,
  listQueuedMutations,
  queueMutation,
  setBackendReachable,
} from '../../src/services/offline/orbitSync'

const httpError = (status, detail) => Object.assign(new Error(`HTTP ${status}`), { response: { status, data: { detail } } })
const SCAN = '/api/v1/inventory/scan/process'
const PACK = '/api/v1/warehouse/packing/sessions/7/scans'

describe('replaying scans saved offline', () => {
  beforeEach(async () => {
    vi.stubGlobal('navigator', { onLine: true })
    setBackendReachable(true)
    await clearQueuedMutations()
  })
  afterEach(() => vi.unstubAllGlobals())

  it('sets a refused scan aside with the reason instead of retrying it on every flush', async () => {
    await queueMutation({ method: 'post', url: SCAN, data: { scan_code: 'D-1', action: 'job_out' } })
    const calls = []
    const refuse = async (mutation) => {
      calls.push(mutation.url)
      throw httpError(409, 'Device is already scanned out to job J-1')
    }

    const first = await flushQueuedMutations(refuse)
    const second = await flushQueuedMutations(refuse)

    expect(first.rejected).toBe(1)
    expect(first.failed).toBe(0)
    expect(second.rejectedIds).toEqual(first.rejectedIds)
    expect(calls).toHaveLength(1)
    const [row] = await listQueuedMutations()
    expect(row.rejected).toMatchObject({ status: 409, detail: 'Device is already scanned out to job J-1' })
  })

  it('a packing scan for a closed session no longer blocks everything queued after it', async () => {
    await queueMutation({ method: 'post', url: PACK, data: { scan_id: 'a' }, conflictPolicy: 'guarded', ordered: true })
    await queueMutation({ method: 'post', url: SCAN, data: { scan_code: 'D-2', action: 'job_in' } })
    const calls = []

    const result = await flushQueuedMutations(async (mutation) => {
      calls.push(mutation.url)
      if (mutation.url === PACK) throw httpError(409, 'Packing session is closed')
      return { data: {} }
    })

    expect(calls).toEqual([PACK, SCAN])
    expect(result).toMatchObject({ flushed: 1, rejected: 1 })
  })

  it('a stocktake count refused because the count was finished elsewhere does not block the queue', async () => {
    const COUNT = '/api/v1/stocktakes/3/devices'
    await queueMutation({ method: 'put', url: COUNT, data: { device_id: 1, zone_id: 2 }, conflictPolicy: 'lww', ordered: true })
    await queueMutation({ method: 'post', url: SCAN, data: { scan_code: 'D-3', action: 'job_in' } })
    const calls = []

    const result = await flushQueuedMutations(async (mutation) => {
      calls.push(mutation.url)
      if (mutation.url === COUNT) throw httpError(409, 'This count is review')
      return { data: {} }
    })

    expect(calls).toEqual([COUNT, SCAN])
    expect(result).toMatchObject({ flushed: 1, rejected: 1 })
  })

  it.each([
    '/api/v1/transfers/5/pack',
    '/api/v1/purchasing/purchase-orders/5/receive',
  ])('a step the server refuses for good is set aside and does not block the queue: %s', async (STEP) => {
    await queueMutation({ method: 'post', url: STEP, data: { code: 'D-1' }, ordered: true })
    await queueMutation({ method: 'post', url: SCAN, data: { scan_code: 'D-3', action: 'job_in' } })
    const calls = []

    const result = await flushQueuedMutations(async (mutation) => {
      calls.push(mutation.url)
      if (mutation.url === STEP) throw httpError(409, 'This transfer is no longer being packed')
      return { data: {} }
    })

    expect(calls).toEqual([STEP, SCAN])
    expect(result).toMatchObject({ flushed: 1, rejected: 1 })
  })

  it('keeps retrying, in order, when the failure may be temporary', async () => {
    await queueMutation({ method: 'post', url: PACK, data: { scan_id: 'a' }, conflictPolicy: 'guarded', ordered: true })
    await queueMutation({ method: 'post', url: PACK, data: { scan_id: 'b' }, conflictPolicy: 'guarded', ordered: true })
    const calls = []

    const result = await flushQueuedMutations(async (mutation) => {
      calls.push(mutation.data.scan_id)
      throw new Error('Network Error')
    })

    expect(calls).toEqual(['a'])
    expect(result).toMatchObject({ failed: 1, rejected: 0 })
    expect((await listQueuedMutations()).some(row => row.rejected)).toBe(false)
  })

  it('only treats lasting client errors as final', () => {
    expect(isFinalRejection(httpError(409, 'Packing session is closed'))).toBe(true)
    expect(isFinalRejection(httpError(404, 'Packing session not found'))).toBe(true)
    expect(isFinalRejection(httpError(409, 'Scan is already being processed, retry shortly'))).toBe(false)
    expect(isFinalRejection(httpError(401))).toBe(false)
    expect(isFinalRejection(httpError(429))).toBe(false)
    expect(isFinalRejection(httpError(503))).toBe(false)
    expect(isFinalRejection(new Error('Network Error'))).toBe(false)
  })

  it('sets a refused edit aside too, but keeps trying what would be created', async () => {
    await queueMutation({ method: 'put', url: '/api/v1/inventory/products/3', data: { name: 'x' } })
    await queueMutation({ method: 'post', url: '/api/v1/inventory/products', data: { name: 'y' } })
    const result = await flushQueuedMutations(async () => { throw httpError(422, 'bad') })
    expect(result).toMatchObject({ failed: 1, rejected: 1 })
  })
})

describe('server reachability', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('asks the API itself, at the health path that exists, and can recover', async () => {
    vi.stubGlobal('navigator', { onLine: true })
    vi.stubGlobal('window', { __APP_CONFIG__: { API_BASE_URL: 'https://api.example.test' }, location: { origin: 'https://app.example.test' } })
    const fetchMock = vi.fn().mockResolvedValueOnce({ ok: false }).mockResolvedValueOnce({ ok: true })
    vi.stubGlobal('fetch', fetchMock)

    expect(await checkBackendReachability({ force: true })).toBe(false)
    expect(isOnline()).toBe(false)
    expect(await checkBackendReachability({ force: true })).toBe(true)
    expect(isOnline()).toBe(true)
    expect(fetchMock.mock.calls[0][0]).toBe('https://api.example.test/api/v1/health/live')
    expect(fetchMock.mock.calls[0][1].method).toBe('GET')
  })
})

describe('replay triggers', () => {
  it('a live realtime connection lifts a stale offline verdict and sends saved changes', async () => {
    const { readFileSync } = await import('node:fs')
    const sync = readFileSync(new URL('../../src/boot/realtime-sync.js', import.meta.url), 'utf8')
    expect(sync).toMatch(/if \(topic === 'realtime\.connected'\) \{\s+setBackendReachable\(true\)\s+void flushQueue\(\)/)
    const boot = readFileSync(new URL('../../src/boot/orbit-sync.js', import.meta.url), 'utf8')
    expect(boot).toMatch(/navigator\.onLine\) \{\s+await checkBackendReachability\(\{ force: true \}\)/)
    expect(boot).toContain("'warehouse.packing.offlineScansRejected'")
  })
})

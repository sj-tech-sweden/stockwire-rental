// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  clearQueuedMutations,
  flushQueuedMutations,
  listQueuedMutations,
  pruneStaleBlockedQueuedMutations,
  queueMutation,
  realId,
  retryRejectedMutations,
  setBackendReachable,
} from '../../src/services/offline/orbitSync'

const httpError = (status, detail) => Object.assign(new Error(`HTTP ${status}`), { response: { status, data: { detail } } })
const DAY = 24 * 60 * 60 * 1000

describe('sending changes made offline', () => {
  beforeEach(async () => {
    vi.stubGlobal('navigator', { onLine: true })
    setBackendReachable(true)
    await clearQueuedMutations()
  })
  afterEach(() => vi.unstubAllGlobals())

  it('sends every scan and tick of a stocktake, not only the last', async () => {
    for (const code of ['A', 'B', 'C']) {
      await queueMutation({ method: 'post', url: '/api/v1/stocktakes/3/scan', data: { code }, conflictPolicy: 'lww', ordered: true })
    }
    for (const device_id of [1, 2]) {
      await queueMutation({ method: 'put', url: '/api/v1/stocktakes/3/devices', data: { device_id }, conflictPolicy: 'lww', ordered: true })
    }
    const sent = []
    await flushQueuedMutations(async ({ data }) => { sent.push(data.code || data.device_id) })
    expect(sent).toEqual(['A', 'B', 'C', 1, 2])
  })

  it('sends a change that got no answer again with the same id', async () => {
    await queueMutation({ method: 'post', url: '/api/v1/companies', data: { name: 'Gala AB' } })
    await queueMutation({ method: 'post', url: '/api/v1/companies', data: { name: 'Gala AB' } })
    const ids = []
    await flushQueuedMutations(async ({ id }) => { ids.push(id); throw new Error('Network Error') })
    await flushQueuedMutations(async ({ id }) => { ids.push(id) })
    expect(ids.slice(0, 2)).toEqual(ids.slice(2))
    expect(new Set(ids).size).toBe(2)
    expect(ids[0].length).toBeLessThanOrEqual(64)
  })

  it('asks the user about a change that may have been saved, and keeps what depends on it', async () => {
    const job = -Date.now()
    await queueMutation({ method: 'post', url: '/api/v1/jobs', data: { name: 'Gala' }, clientTempId: job })
    await queueMutation({ method: 'post', url: `/api/v1/jobs/${job}/requirements`, data: {} })
    const [{ id }] = await listQueuedMutations()
    const maybe = Object.assign(new Error('409'), { response: { status: 409, data: { detail: 'Check', message_code: 'maybe_saved' } } })
    const result = await flushQueuedMutations(async () => { throw maybe })
    expect(result).toMatchObject({ rejected: 1, failed: 0, deferred: 1 })
    expect((await listQueuedMutations())[0].rejected.detail).toBe('Check')

    await retryRejectedMutations()
    const sent = []
    await flushQueuedMutations(async (row) => { sent.push(row); return { data: { id: 12 } } })
    expect(sent.map(row => row.url)).toEqual(['/api/v1/jobs', '/api/v1/jobs/12/requirements'])
    expect(sent[0].id).not.toBe(id)
  })

  it('sends each edited field of the same record', async () => {
    const url = '/api/v1/jobs/5'
    await queueMutation({ method: 'put', url, data: { name: 'Gala' } })
    await queueMutation({ method: 'put', url, data: { notes: 'Load in at 8' } })
    const record = {}
    await flushQueuedMutations(async ({ data }) => { Object.assign(record, data) })
    expect(record).toEqual({ name: 'Gala', notes: 'Load in at 8' })
    expect(await listQueuedMutations()).toHaveLength(0)
  })

  it('sends custom fields saved twice as the lists they were', async () => {
    const url = '/api/v1/custom-fields/values/job/5'
    await queueMutation({ method: 'put', url, data: { values: [{ field_definition_id: 1, value: 'a' }] } })
    await queueMutation({ method: 'put', url, data: { values: [{ field_definition_id: 2, value: 'b' }] } })
    const sent = []
    await flushQueuedMutations(async ({ data }) => { sent.push(data.values) })
    expect(sent).toEqual([[{ field_definition_id: 1, value: 'a' }], [{ field_definition_id: 2, value: 'b' }]])
  })

  it('does not let an older edit land on top of a newer one after a new try', async () => {
    const url = '/api/v1/jobs/5'
    await queueMutation({ method: 'put', url, data: { name: 'Old' } })
    await queueMutation({ method: 'put', url, data: { name: 'New' } })
    await queueMutation({ method: 'put', url: '/api/v1/jobs/6', data: { name: 'Other' } })
    const sent = []
    await flushQueuedMutations(async ({ data }) => {
      sent.push(data.name)
      if (data.name === 'Old') throw httpError(503)
    })
    expect(sent).toEqual(['Old', 'Other'])
    sent.length = 0
    await flushQueuedMutations(async ({ data }) => { sent.push(data.name) })
    expect(sent).toEqual(['Old', 'New'])
  })

  it('sends a change once when two flushes start together', async () => {
    await queueMutation({ method: 'post', url: '/api/v1/jobs', data: { name: 'Gala' } })
    const send = vi.fn(async () => ({ data: { id: 5 } }))
    await Promise.all([flushQueuedMutations(send), flushQueuedMutations(send)])
    expect(send).toHaveBeenCalledOnce()
  })

  it('points everything made for a job created offline at the real job', async () => {
    const temp = -Date.now()
    await queueMutation({ method: 'post', url: '/api/v1/jobs', data: { name: 'Gala' }, clientTempId: temp })
    await queueMutation({ method: 'put', url: `/api/v1/jobs/${temp}/requirements/bulk`, data: { items: [{ product_id: 2 }] } })
    await queueMutation({ method: 'post', url: '/api/v1/crew/plan', data: { rows: [{ job_id: temp }] } })
    const sent = []
    await flushQueuedMutations(async (mutation) => {
      sent.push([mutation.url, mutation.data])
      if (mutation.url === '/api/v1/crew/plan') throw httpError(503)
      return { data: { id: 5 } }
    })
    expect(sent[1][0]).toBe('/api/v1/jobs/5/requirements/bulk')
    expect(sent[2][1]).toEqual({ rows: [{ job_id: 5 }] })
    // What failed is remembered with the real id.
    expect((await listQueuedMutations())[0].data).toEqual({ rows: [{ job_id: 5 }] })
  })

  it('sends scans to a packing session that was opened offline', async () => {
    const temp = -Date.now()
    await queueMutation({ method: 'post', url: '/api/v1/warehouse/packing/jobs/3/session', params: { mode: 'load_home' }, clientTempId: temp })
    await queueMutation({ method: 'post', url: `/api/v1/warehouse/packing/sessions/${temp}/scans`, data: { scan_code: 'CASE-1' }, ordered: true })
    const sent = []
    await flushQueuedMutations(async ({ url }) => { sent.push(url); return { data: { session: { id: 8 } } } })
    expect(sent[1]).toBe('/api/v1/warehouse/packing/sessions/8/scans')
    expect(realId(temp)).toBe(8)
  })

  it('keeps a product and its devices when the phone was offline for days', async () => {
    const temp = -Date.now()
    const createdAt = new Date(Date.now() - 3 * DAY).toISOString()
    await queueMutation({ method: 'post', url: '/api/v1/inventory/products', data: { name: 'Cable' }, clientTempId: temp, createdAt })
    await queueMutation({ method: 'post', url: '/api/v1/inventory/devices', data: { product_id: temp }, createdAt })
    const sent = []
    const result = await flushQueuedMutations(async ({ data }) => {
      sent.push(data)
      return { data: { id: 9 } }
    })
    expect(result).toMatchObject({ flushed: 2, pruned: 0 })
    expect(sent[1]).toEqual({ product_id: 9 })
  })

  it('removes old changes to something that never reached the server', async () => {
    const createdAt = new Date(Date.now() - 3 * DAY).toISOString()
    await queueMutation({ method: 'put', url: `/api/v1/jobs/${-Date.now()}`, data: { name: 'x' }, createdAt })
    expect(await pruneStaleBlockedQueuedMutations()).toMatchObject({ pruned: 1 })
  })

  it('tries a refused scan again when asked to', async () => {
    await queueMutation({ method: 'post', url: '/api/v1/inventory/scan/process', data: { scan_code: 'D-1' } })
    await flushQueuedMutations(async () => { throw httpError(409, 'Already out') })
    await retryRejectedMutations()
    const result = await flushQueuedMutations(async () => ({ data: {} }))
    expect(result).toMatchObject({ flushed: 1, rejected: 0 })
  })

  it('does not send a refused edit again after a newer one', async () => {
    const url = '/api/v1/inventory/devices/5'
    await queueMutation({ method: 'put', url, data: { status: 'available', notes: 'old' } })
    await queueMutation({ method: 'put', url, data: { notes: 'new' } })
    await flushQueuedMutations(async ({ data }) => { if (data.status) throw httpError(409, 'Out on a job') })
    const send = vi.fn(async () => ({ data: {} }))
    await flushQueuedMutations(send)
    expect(send).not.toHaveBeenCalled()
  })

  it('remembers the real id: a refused step can be tried again, and a page can still use the old id', async () => {
    const temp = -Date.now() - 5000
    await queueMutation({ method: 'post', url: '/api/v1/transfers', data: {}, clientTempId: temp })
    await queueMutation({ method: 'post', url: `/api/v1/transfers/${temp}/pack`, data: { code: 'D-1' }, ordered: true })
    await flushQueuedMutations(async ({ url }) => {
      if (url.endsWith('/pack')) throw httpError(409, 'Not on this transfer')
      return { data: { id: 5 } }
    })
    expect(await listQueuedMutations()).toMatchObject([{ url: '/api/v1/transfers/5/pack', rejected: { status: 409 } }])
    expect(realId(temp)).toBe(5)
    expect((await queueMutation({ method: 'put', url: `/api/v1/transfers/${temp}`, data: {} })).url).toBe('/api/v1/transfers/5')
  })

  it('knows each of several things created at once', async () => {
    const temp = -Date.now() - 9000
    await queueMutation({ method: 'post', url: '/api/v1/inventory/products/2/devices', data: { quantity: 2 }, clientTempIds: [temp, temp - 1] })
    await queueMutation({ method: 'put', url: '/api/v1/inventory/devices/bulk', data: { ids: [temp, temp - 1, 7] } })
    const sent = []
    await flushQueuedMutations(async ({ url, data }) => {
      sent.push(data)
      return { data: url.endsWith('/2/devices') ? [{ id: 11 }, { id: 12 }] : [] }
    })
    expect(sent[1]).toEqual({ ids: [11, 12, 7] })
  })

  it('moves a location that was drawn offline, and sets a refused move aside', async () => {
    const temp = -Date.now() - 12000
    const create = [{ temp_id: -1, parent_ref: -2 }, { temp_id: -2, parent_ref: null }]
    await queueMutation({ method: 'post', url: '/api/v1/inventory/zones/layout/batch', data: { create, update: [] }, clientTempIds: [temp, temp - 1] })
    await queueMutation({ method: 'post', url: `/api/v1/inventory/zones/${temp}/move`, data: { parent_id: null, before_id: temp - 1 } })
    const sent = []
    await flushQueuedMutations(async ({ url, data }) => {
      sent.push([url, data])
      if (url.endsWith('/move')) throw httpError(404, 'Location not found')
      return { data: { created: [{ temp_id: -2, id: 20 }, { temp_id: -1, id: 21 }], zones: [] } }
    })
    expect(sent[1]).toEqual(['/api/v1/inventory/zones/21/move', { parent_id: null, before_id: 20 }])
    expect(await listQueuedMutations()).toMatchObject([{ rejected: { status: 404 } }])
  })

  it('also sends what is saved while it is sending', async () => {
    const sent = []
    await queueMutation({ method: 'post', url: '/api/v1/jobs', data: { name: 'first' } })
    await flushQueuedMutations(async ({ data }) => {
      sent.push(data.name)
      if (data.name === 'first') await queueMutation({ method: 'post', url: '/api/v1/jobs', data: { name: 'second' } })
      return { data: {} }
    })
    expect(sent).toEqual(['first', 'second'])
  })
})

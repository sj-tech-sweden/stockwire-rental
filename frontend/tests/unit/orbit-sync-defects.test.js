// @vitest-environment node
// Node's Blob/FormData are structured-cloneable like the browser's File, which
// jsdom's are not, so photos survive the (fake) IndexedDB round trip here.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  clearQueuedMutations,
  flushQueuedMutations,
  listQueuedMutations,
  queueMutation,
  setBackendReachable,
} from '../../src/services/offline/orbitSync'

// A defect reported offline is queued with a temporary negative id; photos,
// comments and edits queued after it refer to that id (#954).
let TEMP = -1700000000000

async function queueOfflineDefect() {
  await queueMutation({ method: 'post', url: '/api/v1/inventory/defect-reports', data: { device_id: 3, title: 'Cracked housing' }, meta: { tempDefectId: TEMP } })
  await queueMutation({
    method: 'post',
    url: '/api/v1/storage/files',
    data: { file: new Blob(['jpeg-bytes'], { type: 'image/jpeg' }), entity_type: 'defect_report', entity_id: String(TEMP), category: 'photo' },
    multipart: true,
    fileName: 'crack.jpg',
  })
  await queueMutation({ method: 'post', url: `/api/v1/inventory/defect-reports/${TEMP}/comments`, data: { comment: 'Found at venue' } })
  await queueMutation({ method: 'put', url: `/api/v1/inventory/defect-reports/${TEMP}`, data: { severity: 'high' } })
}

function recordingExecutor(calls, { failPhotos = false } = {}) {
  return async (mutation) => {
    calls.push(mutation)
    if (mutation.url === '/api/v1/inventory/defect-reports') return { data: { id: 42 } }
    if (failPhotos && mutation.url === '/api/v1/storage/files') throw new Error('Network Error')
    return { data: {} }
  }
}

describe('offline defect replay (#954)', () => {
  beforeEach(async () => {
    TEMP -= 1
    vi.stubGlobal('navigator', { onLine: true })
    setBackendReachable(true)
    await clearQueuedMutations()
  })

  it('replays the report, then its photo, comment and edit against the real id', async () => {
    await queueOfflineDefect()
    const calls = []
    const result = await flushQueuedMutations(recordingExecutor(calls))

    expect(result.flushed).toBe(4)
    expect(calls.map(c => `${c.method} ${c.url}`)).toEqual([
      'post /api/v1/inventory/defect-reports',
      'post /api/v1/storage/files',
      'post /api/v1/inventory/defect-reports/42/comments',
      'put /api/v1/inventory/defect-reports/42',
    ])
    const upload = calls[1]
    expect(upload.data).toBeInstanceOf(FormData)
    expect(upload.data.get('entity_id')).toBe('42')
    expect(upload.data.get('entity_type')).toBe('defect_report')
    expect(upload.data.get('file')).toBeInstanceOf(Blob)
    expect(upload.multipart).toBeUndefined()
    expect(await listQueuedMutations()).toHaveLength(0)
  })

  it('keeps a failed photo upload pointed at the real id for the next sync', async () => {
    await queueOfflineDefect()
    const first = []
    await flushQueuedMutations(recordingExecutor(first, { failPhotos: true }))

    const left = await listQueuedMutations()
    expect(left).toHaveLength(1)
    expect(left[0].data.entity_id).toBe('42')

    const second = []
    const result = await flushQueuedMutations(recordingExecutor(second))
    expect(result.flushed).toBe(1)
    expect(second).toHaveLength(1)
    expect(second[0].data.get('entity_id')).toBe('42')
    expect(second.some(c => c.url === '/api/v1/inventory/defect-reports')).toBe(false)
  })

  it('holds rows for a report that has not synced yet', async () => {
    await queueOfflineDefect()
    const calls = []
    const result = await flushQueuedMutations(async (mutation) => {
      calls.push(mutation)
      if (mutation.url === '/api/v1/inventory/defect-reports') throw new Error('Network Error')
      return { data: {} }
    })
    expect(result.flushed).toBe(0)
    expect(calls).toHaveLength(1)
    expect(calls.some(c => /\/-\d+/.test(c.url) || c.url === '/api/v1/storage/files')).toBe(false)
    expect(await listQueuedMutations()).toHaveLength(4)
  })
})

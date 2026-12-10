import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const m = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  del: vi.fn(),
  online: { value: true },
  queue: [],
  snapshots: new Map(),
}))

vi.mock('../../src/boot/axios', () => ({
  api: {
    get: (...a) => m.get(...a),
    post: (...a) => m.post(...a),
    put: (...a) => m.put(...a),
    delete: (...a) => m.del(...a),
  },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => m.online.value,
  queueMutation: vi.fn(async (row) => { m.queue.push(row); return row }),
  listQueuedMutations: vi.fn(async () => m.queue),
  cacheSnapshot: vi.fn(async (key, value) => { m.snapshots.set(key, value) }),
  readSnapshot: vi.fn(async key => m.snapshots.get(key) ?? null),
}))

import { useInventoryStore } from '../../src/stores/inventory'

const photo = new File(['jpeg'], 'crack.jpg', { type: 'image/jpeg' })
const payload = { device_id: 3, title: 'Cracked housing', description: null, severity: 'high' }

beforeEach(() => {
  setActivePinia(createPinia())
  for (const fn of [m.get, m.post, m.put, m.del]) fn.mockReset()
  m.online.value = true
  m.queue.length = 0
  m.snapshots.clear()
})

describe('defect reports offline (#954)', () => {
  it('queues the report and its photos instead of failing', async () => {
    m.online.value = false
    const store = useInventoryStore()
    const { report, queued, uploadFailed } = await store.createDefectReport(payload, { photos: [photo] })

    expect(m.post).not.toHaveBeenCalled()
    expect(queued).toBe(true)
    expect(uploadFailed).toBe(false)
    expect(report.id).toBeLessThan(0)
    expect(store.defectReports).toContainEqual(expect.objectContaining({ id: report.id, title: 'Cracked housing', _offline_queued: true }))

    expect(m.queue).toHaveLength(2)
    expect(m.queue[0]).toMatchObject({ method: 'post', url: '/api/v1/inventory/defect-reports', data: payload, meta: { tempDefectId: report.id } })
    expect(m.queue[1]).toMatchObject({
      method: 'post',
      url: '/api/v1/storage/files',
      multipart: true,
      data: { entity_type: 'defect_report', entity_id: String(report.id), category: 'photo' },
    })
    expect(m.queue[1].data.file).toBe(photo)
    expect(m.snapshots.get('inventory.fetchAll').defectReports).toHaveLength(1)
  })

  it('creates and uploads photos directly when online', async () => {
    m.post.mockImplementation(url => Promise.resolve({ data: url.endsWith('defect-reports') ? { id: 9, ...payload } : {} }))
    const store = useInventoryStore()
    const { report, queued, uploadFailed } = await store.createDefectReport(payload, { photos: [photo] })

    expect(queued).toBe(false)
    expect(uploadFailed).toBe(false)
    expect(report.id).toBe(9)
    const upload = m.post.mock.calls.find(([url]) => url === '/api/v1/storage/files')
    expect(upload[1].get('entity_id')).toBe('9')
    expect(m.queue).toHaveLength(0)
  })

  it('reports a failed photo upload without losing the report', async () => {
    m.post.mockImplementation(url => (url.endsWith('defect-reports')
      ? Promise.resolve({ data: { id: 9, ...payload } })
      : Promise.reject(new Error('413'))))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const { uploadFailed } = await useInventoryStore().createDefectReport(payload, { photos: [photo] })
    expect(uploadFailed).toBe(true)
  })

  it('shows cached and queued reports when the fetch fails offline', async () => {
    m.get.mockResolvedValue({ data: [{ id: 1, device_id: 3, title: 'Old' }] })
    const store = useInventoryStore()
    await store.fetchDefectReports()

    m.online.value = false
    m.get.mockRejectedValue(new Error('Network Error'))
    const { report } = await store.createDefectReport(payload)
    setActivePinia(createPinia())
    const fresh = useInventoryStore()

    expect((await fresh.fetchDefectReports()).map(d => d.id)).toEqual([1, report.id])
    expect((await fresh.fetchDefectReports({ device_id: 3 })).map(d => d.id)).toEqual([1, report.id])
  })

  it('drops the temporary row once its queued create has synced', async () => {
    m.online.value = false
    const store = useInventoryStore()
    const { report } = await store.createDefectReport(payload)

    m.online.value = true
    m.get.mockResolvedValue({ data: [{ id: 1, title: 'Old' }] })
    expect((await store.fetchDefectReports()).map(d => d.id)).toEqual([1, report.id])

    m.queue.length = 0 // the queue flushed
    m.get.mockResolvedValue({ data: [{ id: 1, title: 'Old' }, { id: 42, ...payload }] })
    expect((await store.fetchDefectReports()).map(d => d.id)).toEqual([1, 42])
  })

  it('queues edits, deletes and comments offline', async () => {
    m.get.mockResolvedValue({ data: [{ id: 5, device_id: 3, title: 'Loose cable', severity: 'low' }] })
    const store = useInventoryStore()
    await store.fetchDefectReports()
    m.online.value = false
    m.get.mockRejectedValue(new Error('Network Error'))

    const updated = await store.updateDefectReport(5, { severity: 'critical' })
    expect(updated).toMatchObject({ id: 5, severity: 'critical', _offline_queued: true })
    const comment = await store.createDefectComment(5, 'Replaced plug')
    expect(comment).toMatchObject({ comment: 'Replaced plug', _offline_queued: true })
    expect(await store.fetchDefectComments(5)).toEqual([comment])
    await store.deleteDefectReport(5)

    expect(store.defectReports).toEqual([])
    expect(m.put).not.toHaveBeenCalled()
    expect(m.post).not.toHaveBeenCalled()
    expect(m.del).not.toHaveBeenCalled()
    expect(m.queue.map(r => `${r.method} ${r.url}`)).toEqual([
      'put /api/v1/inventory/defect-reports/5',
      'post /api/v1/inventory/defect-reports/5/comments',
      'delete /api/v1/inventory/defect-reports/5',
    ])
  })
})

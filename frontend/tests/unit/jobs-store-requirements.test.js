import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const putMock = vi.fn()
const deleteMock = vi.fn()
const online = { value: true }
const queueMutation = vi.fn().mockResolvedValue({})

vi.mock('../../src/boot/axios', () => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
    put: (...args) => putMock(...args),
    delete: (...args) => deleteMock(...args),
  },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn().mockResolvedValue(undefined),
  readSnapshot: vi.fn().mockResolvedValue(null),
  isOnline: () => online.value,
  queueMutation: (...args) => queueMutation(...args),
  realId: id => id,
}))
vi.mock('../../src/utils/runtime-config', () => ({ getApiBaseUrl: () => 'http://test' }))

import { useJobsStore } from '../../src/stores/jobs'

describe('jobs store persistJobRequirements', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    putMock.mockReset()
    deleteMock.mockReset()
    deleteMock.mockResolvedValue({})
    online.value = true
    queueMutation.mockClear()
  })

  it('omits a removed manual row and explicitly deletes a removed Stagewire row (#941)', async () => {
    const store = useJobsStore()
    store.requirements = [
      { id: 1, job_id: 7, product_id: 10, quantity_required: 2, source: 'manual' },
      { id: 2, job_id: 7, product_id: 11, quantity_required: 1, source: 'manual' },
      { id: 3, job_id: 7, product_id: 12, quantity_required: 1, source: 'external' },
    ]
    // The bulk endpoint keeps external rows it does not receive.
    putMock.mockResolvedValue({ data: [store.requirements[0], store.requirements[2]] })

    const saved = await store.persistJobRequirements(7, [{ id: 1, product_id: 10, quantity_required: 2 }], { knownIds: [1, 2, 3] })

    const [url, body] = putMock.mock.calls[0]
    expect(url).toBe('/api/v1/jobs/7/requirements/bulk')
    expect(body.items.map(item => item.product_id)).toEqual([10])
    expect(deleteMock).toHaveBeenCalledTimes(1)
    expect(deleteMock.mock.calls[0][0]).toBe('/api/v1/jobs/requirements/3')
    expect(saved.map(req => req.id)).toEqual([1])
    expect(store.requirements.map(req => req.id)).toEqual([1])
  })

  describe('offline (#946)', () => {
    const stored = () => [
      { id: 1, job_id: 7, product_id: 10, quantity_required: 2, source: 'manual' },
      { id: 2, job_id: 7, product_id: 11, quantity_required: 1, source: 'manual' },
      { id: 3, job_id: 7, product_id: 12, quantity_required: 1, source: 'external' },
      { id: 4, job_id: 8, product_id: 10, quantity_required: 9, source: 'manual' },
    ]

    it('keeps Stagewire rows and existing ids, and queues only what the editor sent', async () => {
      online.value = false
      const store = useJobsStore()
      store.requirements = stored()

      // The editor never loaded row 3 (pushed after load), and removed row 2.
      await store.persistJobRequirements(7, [
        { id: 1, product_id: 10, quantity_required: 5 },
        { product_id: 13, quantity_required: 1 },
      ], { knownIds: [1, 2] })

      const queued = queueMutation.mock.calls[0][0]
      expect(queued).toMatchObject({ method: 'put', url: '/api/v1/jobs/7/requirements/bulk' })
      expect(queued.data.items.map(item => item.product_id)).toEqual([10, 13, 12])
      const jobRows = store.requirements.filter(req => req.job_id === 7)
      expect(jobRows.find(req => req.product_id === 10)).toMatchObject({ id: 1, quantity_required: 5 })
      expect(jobRows.find(req => req.product_id === 13).id).toBeLessThan(0)
      expect(jobRows.find(req => req.product_id === 12)).toMatchObject({ id: 3, source: 'external' })
      expect(jobRows.some(req => req.product_id === 11)).toBe(false)
      expect(store.requirements.find(req => req.job_id === 8).quantity_required).toBe(9)
    })

    it('keeps a removed Stagewire row hidden and queues its delete', async () => {
      online.value = false
      const store = useJobsStore()
      store.requirements = stored()

      await store.persistJobRequirements(7, [{ id: 1, product_id: 10, quantity_required: 2 }], { knownIds: [1, 2, 3] })

      expect(queueMutation).toHaveBeenCalledWith(expect.objectContaining({ method: 'delete', url: '/api/v1/jobs/requirements/3' }))
      expect(store.requirements.filter(req => req.job_id === 7).map(req => req.id)).toEqual([1])
    })

    it('does not restore rows removed across consecutive offline saves', async () => {
      online.value = false
      const store = useJobsStore()
      store.requirements = stored()

      await store.persistJobRequirements(7, [
        { id: 1, product_id: 10, quantity_required: 2 },
        { id: 2, product_id: 11, quantity_required: 1 },
        { product_id: 13, quantity_required: 1 },
      ], { knownIds: [1, 2] })
      // Second offline save: the editor re-synced from the store, then removed
      // the existing row 2 and the row it had just added offline.
      const loaded = store.requirements.filter(req => req.job_id === 7 && req.source !== 'external')
      await store.persistJobRequirements(7, [
        { id: 1, product_id: 10, quantity_required: 2 },
      ], { knownIds: loaded.map(req => req.id) })

      expect(queueMutation.mock.calls[1][0].data.items.map(item => item.product_id)).toEqual([10, 12])
      expect(store.requirements.filter(req => req.job_id === 7).map(req => req.product_id).sort()).toEqual([10, 12])
    })
  })
})

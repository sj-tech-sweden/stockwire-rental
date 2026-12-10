import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const putMock = vi.fn()
const deleteMock = vi.fn()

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
  isOnline: () => true,
  queueMutation: vi.fn().mockResolvedValue({}),
}))
vi.mock('../../src/utils/runtime-config', () => ({ getApiBaseUrl: () => 'http://test' }))

import { useJobsStore } from '../../src/stores/jobs'

describe('jobs store persistJobRequirements', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    putMock.mockReset()
    deleteMock.mockReset()
    deleteMock.mockResolvedValue({})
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
})

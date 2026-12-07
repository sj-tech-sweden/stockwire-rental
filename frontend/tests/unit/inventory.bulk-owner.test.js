import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  getMock: vi.fn(),
  postMock: vi.fn(),
  isOnlineMock: vi.fn(),
  queueMutationMock: vi.fn(),
  cacheSnapshotMock: vi.fn(),
  readSnapshotMock: vi.fn(),
}))

vi.mock('../../src/boot/axios', () => ({
  api: {
    get: (...args) => mocks.getMock(...args),
    post: (...args) => mocks.postMock(...args),
  },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: mocks.isOnlineMock,
  queueMutation: mocks.queueMutationMock,
  cacheSnapshot: mocks.cacheSnapshotMock,
  readSnapshot: mocks.readSnapshotMock,
}))

import { useInventoryStore } from '../../src/stores/inventory'

beforeEach(() => {
  setActivePinia(createPinia())
  mocks.getMock.mockReset()
  mocks.postMock.mockReset()
  mocks.isOnlineMock.mockReset()
  mocks.queueMutationMock.mockReset()
  mocks.cacheSnapshotMock.mockReset()
  mocks.readSnapshotMock.mockReset()
  mocks.getMock.mockResolvedValue({ data: [] })
  mocks.readSnapshotMock.mockResolvedValue(null)
  mocks.queueMutationMock.mockResolvedValue({})
  mocks.cacheSnapshotMock.mockResolvedValue(undefined)
})

describe('bulk product owner update', () => {
  it('queues the mutation and updates local state when offline', async () => {
    mocks.isOnlineMock.mockReturnValue(false)
    const store = useInventoryStore()
    store.products = [{ id: 1, owner_crew_id: null }]

    const result = await store.bulkUpdateProducts([1], { owner_crew_id: 7 })

    expect(result).toEqual({ updated: 1, skipped: 0 })
    expect(mocks.postMock).not.toHaveBeenCalled()
    expect(mocks.queueMutationMock).toHaveBeenCalledWith({
      method: 'post',
      url: '/api/v1/inventory/products/bulk-update',
      data: { ids: [1], patch: { owner_crew_id: 7 } },
      conflictPolicy: 'lww',
    })
    expect(store.products[0].owner_crew_id).toBe(7)
    expect(mocks.cacheSnapshotMock).toHaveBeenCalled()
  })

  it('calls the API when online', async () => {
    mocks.isOnlineMock.mockReturnValue(true)
    mocks.postMock.mockResolvedValue({ data: { updated: 1, skipped: 0 } })
    const store = useInventoryStore()

    const result = await store.bulkUpdateProducts([1], { owner_crew_id: 7 })

    expect(result).toEqual({ updated: 1, skipped: 0 })
    expect(mocks.postMock).toHaveBeenCalledWith(
      '/api/v1/inventory/products/bulk-update',
      { ids: [1], patch: { owner_crew_id: 7 } },
    )
    expect(mocks.queueMutationMock).not.toHaveBeenCalled()
  })
})

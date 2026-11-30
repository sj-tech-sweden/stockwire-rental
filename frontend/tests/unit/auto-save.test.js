import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const getMock = vi.fn()
const postMock = vi.fn()

vi.mock('../../src/boot/axios', () => ({
  api: {
    get: (...args) => getMock(...args),
    post: (...args) => postMock(...args),
  },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn().mockResolvedValue(undefined),
  readSnapshot: vi.fn().mockResolvedValue(null),
  isOnline: () => true,
  queueMutation: vi.fn().mockResolvedValue({}),
}))
vi.mock('../../src/utils/runtime-config', () => ({ getApiBaseUrl: () => 'http://test' }))

import { useAutoSaveStore } from '../../src/stores/autoSave'

function register(store, overrides = {}) {
  const baseline = { status: 'draft', notes: 'old' }
  return store.register({
    entityType: 'job',
    entityId: 1,
    baseline: () => baseline,
    summary: () => 'Changed status',
    sideEffects: () => [],
    save: vi.fn().mockResolvedValue({ id: 1 }),
    accept: vi.fn(),
    applyPatch: vi.fn(),
    ...overrides,
  })
}

describe('auto-save store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    getMock.mockReset()
    postMock.mockReset()
    getMock.mockImplementation((url) => Promise.resolve(
      url.includes('/entries') ? { data: [] } : { data: { revision: 0 } }
    ))
  })

  it('flushes discrete edits immediately', async () => {
    const store = useAutoSaveStore()
    const save = vi.fn().mockResolvedValue({ id: 1 })
    const key = register(store, { save })
    store.markDirty(key, 'status', 'confirmed', 'discrete')
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0]).toEqual({ status: 'confirmed' })
    expect(store.getSession(key).status).toBe('saved')
  })

  it('waits for blur on typed fields', async () => {
    const store = useAutoSaveStore()
    const save = vi.fn().mockResolvedValue({ id: 1 })
    const key = register(store, { save })
    store.markDirty(key, 'status', 'confirmed', 'typed')
    expect(save).not.toHaveBeenCalled()
    store.markBlur(key, 'status')
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
  })

  it('keeps edits pending and sets error status when saving fails', async () => {
    const store = useAutoSaveStore()
    const save = vi.fn().mockRejectedValue({ response: { data: { detail: 'nope' } } })
    const key = register(store, { save })
    store.markDirty(key, 'status', 'confirmed', 'typed')
    await store.flush(key)
    expect(store.getSession(key).status).toBe('error')
    expect(store.getSession(key).pending.status).toBeTruthy()
    store.markDirty(key, 'status', 'confirmed', 'typed')
    save.mockResolvedValueOnce({ id: 1 })
    const result = await store.flush(key)
    expect(result.ok).toBe(true)
    expect(store.getSession(key).status).toBe('saved')
  })

  it('sends revision with undo and applies the before values locally', async () => {
    const store = useAutoSaveStore()
    const applyPatch = vi.fn()
    const key = register(store, { applyPatch })
    const session = store.getSession(key)
    session.history = [{
      id: 7,
      summary: 'Changed status',
      changes: { status: { before: 'draft', after: 'confirmed' } },
      state: 'applied',
      can_undo: true,
      side_effects: [],
    }]
    postMock.mockResolvedValue({ data: { revision: 2, skipped_side_effects: [] } })
    const result = await store.undo(key, session.history[0])
    expect(result.ok).toBe(true)
    expect(postMock).toHaveBeenCalledWith(
      '/api/v1/history/entries/7/undo',
      { expected_revision: 0, confirm_external: false }
    )
    expect(applyPatch).toHaveBeenCalledWith({ status: 'draft' })
  })
})

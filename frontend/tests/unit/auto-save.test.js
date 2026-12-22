import { createPinia, setActivePinia } from 'pinia'
import { Notify } from 'quasar'
import { createApp } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const getMock = vi.fn()
const postMock = vi.fn()

vi.mock('quasar', () => ({ Notify: { create: vi.fn() } }))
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
import { useAutoSaveForm } from '../../src/composables/useAutoSaveForm'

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

  it('wires typed form listeners using v-on event names', async () => {
    const save = vi.fn().mockResolvedValue({ id: 1 })
    let form
    let listeners
    const app = createApp({
      setup() {
        form = useAutoSaveForm({
          entityType: 'product',
          entityId: 0,
          baseline: () => ({}),
          save,
          accept: vi.fn(),
        })
        listeners = form.typed('name')
        return () => null
      },
    })
    app.use(createPinia())
    app.mount(document.createElement('div'))

    expect(Object.keys(form.discrete('category_id'))).toEqual(['update:modelValue'])
    expect(Object.keys(listeners)).toEqual(['update:modelValue', 'blur'])
    expect(Object.keys(form.textarea('notes'))).toEqual(['update:modelValue', 'blur'])
    listeners['update:modelValue']('New product')
    listeners.blur()
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0]).toEqual({ name: 'New product' })

    app.unmount()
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

  it('says why when the server refuses the value, but not when saving just fails', async () => {
    const store = useAutoSaveStore()
    const save = vi.fn().mockRejectedValueOnce(new Error('Network Error')).mockRejectedValue(
      Object.assign(new Error('409'), { inputRefused: true, response: { data: { detail: 'Job code is already in use' } } })
    )
    const key = register(store, { save })
    store.markDirty(key, 'status', 'confirmed', 'typed')
    await store.flush(key)
    expect(Notify.create).not.toHaveBeenCalled()
    await store.flush(key)
    expect(Notify.create).toHaveBeenCalledWith({ type: 'negative', message: 'Job code is already in use' })
  })

  it('saves the other fields while some are held back, and forgets the held ones on leaving', async () => {
    const store = useAutoSaveStore()
    const save = vi.fn().mockResolvedValue({ id: 1 })
    const key = register(store, { entityId: 7, save, heldFields: () => ['end_date'] })
    store.markDirty(key, 'end_date', '2026-05-01')
    expect(await store.flush(key)).toMatchObject({ skipped: true, waiting: true })
    store.markDirty(key, 'notes', 'new')
    await store.flush(key)
    expect(save).toHaveBeenCalledTimes(1)
    expect(save.mock.calls[0][0]).toEqual({ notes: 'new' })
    expect(save.mock.calls[0][2]).toBe(7)
    expect(Object.keys(store.getSession(key).pending)).toEqual(['end_date'])
    await store.flush(key, 'unmount')
    expect(save).toHaveBeenCalledTimes(1)
    expect(store.getSession(key)).toMatchObject({ pending: {}, status: 'saved' })
  })

  it('does not drop a newer edit made while a save is in flight', async () => {
    const store = useAutoSaveStore()
    let resolveSave
    const save = vi.fn(() => new Promise((resolve) => { resolveSave = resolve }))
    const key = register(store, { save })

    store.markDirty(key, 'status', 'confirmed', 'typed')
    const first = store.flush(key)
    await Promise.resolve()
    store.markDirty(key, 'status', 'archived', 'typed')
    resolveSave({ id: 1 })
    await first

    const session = store.getSession(key)
    expect(session.pending.status.value).toBe('archived')
    save.mockImplementation(() => Promise.resolve({ id: 1 }))
    await store.flush(key)
    expect(save.mock.calls[1][0]).toEqual({ status: 'archived' })
    expect(Object.keys(session.pending).length).toBe(0)
  })

  it('flush waits for an in-flight save and then saves edits made meanwhile', async () => {
    const store = useAutoSaveStore()
    const saved = []
    let releaseFirst
    const save = vi.fn((patch) => {
      saved.push(patch.notes)
      if (saved.length === 1) return new Promise(resolve => { releaseFirst = () => resolve({ id: 1 }) })
      return Promise.resolve({ id: 1 })
    })
    const key = register(store, { save })
    store.markDirty(key, 'notes', 'abc', 'typed')
    const first = store.flush(key, 'blur')
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    // the user keeps typing while the first request is still in flight
    store.markDirty(key, 'notes', 'abcdef-full-value', 'typed')
    const manual = store.flush(key, 'manual-save')
    releaseFirst()
    await first
    await manual
    expect(saved).toEqual(['abc', 'abcdef-full-value'])
    expect(Object.keys(store.getSession(key).pending).length).toBe(0)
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

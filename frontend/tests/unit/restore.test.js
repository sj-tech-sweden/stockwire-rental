import 'fake-indexeddb/auto'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  cacheSnapshot, clearQueuedMutations, flushQueuedMutations, holdQueuedMutations, listQueuedMutations,
  pruneStaleBlockedQueuedMutations, queueMutation, readSnapshot, releaseHeldMutations, setBackendReachable,
} from '../../src/services/offline/orbitSync'

const status = changes => ({ step: null, closed: false, last_id: null, last_error: null, data_id: null, ...changes })
let restore
let location

function answer(...answers) {
  const next = () => (answers.length > 1 ? answers.shift() : answers[0])
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => next() })))
}

beforeEach(async () => {
  vi.resetModules()
  restore = await import('../../src/services/restore')
  localStorage.clear()
  sessionStorage.clear()
  setBackendReachable(true)
  await clearQueuedMutations()
  location = { pathname: '/jobs', assign: vi.fn(), reload: vi.fn() }
  vi.spyOn(window, 'location', 'get').mockReturnValue(location)
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('after a backup was restored', () => {
  it('signs out, forgets the saved lists and keeps offline changes back', async () => {
    answer(status())
    expect(await restore.checkRestore()).toBe(true)
    localStorage.setItem('sw_token', 'token')
    await queueMutation({ method: 'put', url: '/api/v1/jobs/1', data: { name: 'old' } })
    await cacheSnapshot('jobs', [1])

    answer(status({ data_id: 'r1' }))
    expect(await restore.checkRestore()).toBe(false)

    expect(location.assign).toHaveBeenCalledWith('/login?reason=restored')
    expect(localStorage.getItem('sw_token')).toBeNull()
    expect(await readSnapshot('jobs')).toBeNull()
    // The next time it is an ordinary start, and the change still waits for someone to look at it.
    expect(await restore.checkRestore()).toBe(true)
    await queueMutation({ method: 'put', url: '/api/v1/jobs/1', data: { name: 'new' } })
    const sent = []
    const send = async (mutation) => { sent.push(mutation.data.name) }
    await flushQueuedMutations(send)
    expect(sent).toEqual(['new'])
    expect(await listQueuedMutations()).toHaveLength(1)
    await releaseHeldMutations()
    await flushQueuedMutations(send)
    expect(sent).toEqual(['new', 'old'])
  })

  it('keeps a warehouse display on its own page', async () => {
    localStorage.setItem('sw_data_id', 'original')
    location.pathname = '/display'
    answer(status({ data_id: 'r1' }))
    expect(await restore.checkRestore()).toBe(false)
    expect(location.reload).toHaveBeenCalledOnce()
    expect(location.assign).not.toHaveBeenCalled()
  })

  it('does not remove old changes before someone has looked at them', async () => {
    const old = new Date(Date.now() - 48 * 3600 * 1000).toISOString()
    await queueMutation({ method: 'put', url: '/api/v1/inventory/products/-5', data: {}, createdAt: old })
    await holdQueuedMutations()
    expect((await pruneStaleBlockedQueuedMutations()).pruned).toBe(0)
    await releaseHeldMutations()
    expect((await pruneStaleBlockedQueuedMutations()).pruned).toBe(0)
  })

  it('does not bother a browser that signs in for the first time', async () => {
    answer(status({ data_id: 'r1' }))
    expect(await restore.checkRestore()).toBe(true)
    expect(location.assign).not.toHaveBeenCalled()
  })

  it('signs out a browser from before this version that still has a session', async () => {
    localStorage.setItem('sw_token', 'token')
    answer(status({ data_id: 'r1' }))
    expect(await restore.checkRestore()).toBe(false)
    expect(location.assign).toHaveBeenCalled()
  })
})

describe('while the server is closed', () => {
  it('covers the app, waits, and loads it again when nothing was replaced', async () => {
    vi.useFakeTimers()
    answer(status({ closed: true, step: 'database' }), status({ closed: true, step: 'undoing' }), status({ last_error: 'x' }))
    expect(await restore.checkRestore()).toBe(false)
    expect(restore.restoreState).toEqual({ closed: true, step: 'database' })
    await vi.advanceTimersByTimeAsync(2000)
    expect(restore.restoreState.step).toBe('undoing')
    await vi.advanceTimersByTimeAsync(2000)
    expect(location.reload).toHaveBeenCalledOnce()
  })

  it('sends nothing when the server does not answer', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
    expect(await restore.checkRestore()).toBe(false)
  })

  it('tells once why the restore that was started here failed', async () => {
    restore.rememberRestore('r2')
    answer(status({ last_id: 'r2', last_error: 'damaged' }))
    expect(await restore.takeRestoreFailure()).toBe('damaged')
    expect(await restore.takeRestoreFailure()).toBeNull()
  })
})

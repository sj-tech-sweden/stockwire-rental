import { describe, expect, it, vi } from 'vitest'

import { backoffDelay } from '../../src/services/realtime/client'
import { isNewerSnapshot, linePercent, newScanId } from '../../src/utils/packing'

describe('packing helpers', () => {
  it('scan ids are unique and non-empty', () => {
    const ids = new Set(Array.from({ length: 50 }, () => newScanId()))
    expect(ids.size).toBe(50)
    for (const id of ids) expect(id.length).toBeGreaterThanOrEqual(8)
  })

  it('a snapshot only replaces the current one when its version is not older', () => {
    const current = { session: { version: 4 } }
    expect(isNewerSnapshot(current, { session: { version: 3 } })).toBe(false)
    expect(isNewerSnapshot(current, { session: { version: 4 } })).toBe(true)
    expect(isNewerSnapshot(current, { session: { version: 5 } })).toBe(true)
    expect(isNewerSnapshot(null, { session: { version: 0 } })).toBe(true)
    expect(isNewerSnapshot(current, null)).toBe(false)
  })

  it('a snapshot of another session always replaces the current one', () => {
    const packing = { session: { id: 5, version: 40 } }
    expect(isNewerSnapshot(packing, { session: { id: 6, version: 0 } })).toBe(true)
    expect(isNewerSnapshot(packing, { session: { id: 5, version: 39 } })).toBe(false)
  })

  it('line progress is bounded between 0 and 1', () => {
    expect(linePercent({ needed: 4, packed: 1 })).toBe(0.25)
    expect(linePercent({ needed: 2, packed: 5 })).toBe(1)
    expect(linePercent({ needed: 0, packed: 0 })).toBe(0)
  })
})

describe('realtime backoff', () => {
  it('grows exponentially, is capped, and stays within the jitter window', () => {
    const spy = vi.spyOn(Math, 'random')
    spy.mockReturnValue(0)
    expect(backoffDelay(0)).toBe(500)
    expect(backoffDelay(1)).toBe(1000)
    expect(backoffDelay(2)).toBe(2000)
    expect(backoffDelay(20)).toBe(15000)
    spy.mockReturnValue(0.999)
    expect(backoffDelay(0)).toBeLessThanOrEqual(1000)
    expect(backoffDelay(30)).toBeLessThanOrEqual(30000)
    spy.mockRestore()
  })
})

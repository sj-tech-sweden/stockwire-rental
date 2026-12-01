import { describe, expect, it } from 'vitest'

import { bufferedWindow, normalizeBuffers, windowsOverlap } from '../../src/utils/date-buffers'

describe('date buffer helpers', () => {
  it('defaults to one day before and after', () => {
    expect(normalizeBuffers(null)).toEqual({ pre_days: 1, post_days: 1 })
    expect(normalizeBuffers({ pre_days: 99, post_days: -2 })).toEqual({ pre_days: 1, post_days: 1 })
  })

  it('expands a job window by the configured days', () => {
    expect(bufferedWindow('2026-08-01', '2026-08-02', { pre_days: 2, post_days: 3 }))
      .toEqual({ start: '2026-07-30', end: '2026-08-05' })
  })

  it('detects overlaps only after buffering', () => {
    const a = bufferedWindow('2026-08-01', '2026-08-02', { pre_days: 0, post_days: 0 })
    const b = bufferedWindow('2026-08-05', '2026-08-06', { pre_days: 0, post_days: 0 })
    expect(windowsOverlap(a, b)).toBe(false)
    const bufferedA = bufferedWindow('2026-08-01', '2026-08-02', { pre_days: 2, post_days: 3 })
    const bufferedB = bufferedWindow('2026-08-05', '2026-08-06', { pre_days: 2, post_days: 3 })
    expect(windowsOverlap(bufferedA, bufferedB)).toBe(true)
  })
})

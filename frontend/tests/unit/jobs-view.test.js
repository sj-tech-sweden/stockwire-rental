import { beforeEach, describe, expect, it, vi } from 'vitest'

import { STANDARD_JOBS_VIEW, loadJobsView, sameJobsView, saveJobsView } from '../../src/utils/jobs-view'

const view = { ...STANDARD_JOBS_VIEW, statuses: ['in_progress', 'confirmed'], companyId: 4, sortBy: 'job_code', descending: true }

describe('default view of the jobs list', () => {
  beforeEach(() => {
    const items = new Map()
    vi.stubGlobal('localStorage', {
      getItem: key => items.get(key) ?? null,
      setItem: (key, value) => items.set(key, String(value)),
      removeItem: key => items.delete(key),
    })
  })

  it('is kept for each user until it is removed', () => {
    expect(loadJobsView(1)).toBeNull()
    expect(saveJobsView(1, view)).toBe(true)
    expect(sameJobsView(loadJobsView(1), view)).toBe(true)
    expect(loadJobsView(2)).toBeNull()
    saveJobsView(1, null)
    expect(loadJobsView(1)).toBeNull()
  })

  it('treats cleared fields and another order of the statuses as the same view', () => {
    expect(sameJobsView({ ...STANDARD_JOBS_VIEW, statuses: null, companyId: undefined, startFrom: null }, STANDARD_JOBS_VIEW)).toBe(true)
    expect(sameJobsView({ ...view, statuses: ['confirmed', 'in_progress'] }, view)).toBe(true)
    expect(sameJobsView({ ...view, descending: false }, view)).toBe(false)
  })

  it('ignores what it cannot read and says when it cannot save', () => {
    localStorage.setItem('stockwire.jobsView.1', '{broken')
    expect(loadJobsView(1)).toBeNull()
    vi.stubGlobal('localStorage', { setItem: () => { throw new Error('full') } })
    expect(saveJobsView(1, view)).toBe(false)
  })
})

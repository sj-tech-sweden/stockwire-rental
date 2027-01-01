// The default filters and sorting of the jobs list. Each user saves their own, and the browser keeps
// it, like the chosen columns of the table.

export const STANDARD_JOBS_VIEW = Object.freeze({
  statuses: [],
  companyId: null,
  venueId: null,
  projectId: null,
  startFrom: '',
  startTo: '',
  sortBy: 'start_date',
  descending: false,
})

const storageKey = userId => `stockwire.jobsView.${userId ?? 0}`

// Cleared fields give null, '' or undefined. Here they are all the same, so that two views can be compared.
export function normalizeJobsView(view) {
  return {
    statuses: Array.isArray(view?.statuses) ? [...view.statuses].sort() : [],
    companyId: view?.companyId || null,
    venueId: view?.venueId || null,
    projectId: view?.projectId || null,
    startFrom: view?.startFrom || '',
    startTo: view?.startTo || '',
    sortBy: view?.sortBy || null,
    descending: Boolean(view?.sortBy && view.descending),
  }
}

export function sameJobsView(a, b) {
  return JSON.stringify(normalizeJobsView(a)) === JSON.stringify(normalizeJobsView(b))
}

export function loadJobsView(userId) {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey(userId)))
    return saved && typeof saved === 'object' ? normalizeJobsView(saved) : null
  } catch {
    return null
  }
}

// `null` removes it. Returns false when the browser can't store it.
export function saveJobsView(userId, view) {
  try {
    if (view) localStorage.setItem(storageKey(userId), JSON.stringify(normalizeJobsView(view)))
    else localStorage.removeItem(storageKey(userId))
    return true
  } catch {
    return false
  }
}

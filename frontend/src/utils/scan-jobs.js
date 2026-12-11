import { isClosedJob } from './job-requirements'

export const JOB_SCAN_ACTIONS = ['job_out', 'job_in', 'rental_job_out', 'rental_job_in']
const GOING_OUT = ['job_out', 'rental_job_out']
const SCAN_CONTEXT_KEY = 'sw_scan_context'
const SCAN_ACTIONS = ['lookup', 'move', 'assign_component', 'rental_receive', 'rental_return_supplier', ...JOB_SCAN_ACTIONS]

export function localIsoDate(date = new Date()) {
  const pad = value => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

// Jobs to scan out to, most likely first: running today (ending soonest),
// then upcoming (starting soonest), then undated, then past (latest first).
// Closed jobs are left out: nothing can be scanned out to them.
export function orderJobsForScanOut(jobs = [], today = localIsoDate()) {
  const start = job => String(job?.start_date || '')
  const end = job => String(job?.end_date || job?.start_date || '')
  const rank = (job) => {
    if (!start(job)) return 2
    if (end(job) < today) return 3
    return start(job) <= today ? 0 : 1
  }
  const key = (job) => {
    const r = rank(job)
    if (r === 0) return end(job)
    if (r === 1) return start(job)
    return ''
  }
  return jobs
    .filter(job => !isClosedJob(job))
    .sort((a, b) => (
      rank(a) - rank(b)
      || (rank(a) === 3 ? end(b).localeCompare(end(a)) : key(a).localeCompare(key(b)))
      || String(a.job_code || '').localeCompare(String(b.job_code || ''))
    ))
}

export function jobDateRange(job) {
  const start = job?.start_date || ''
  const end = job?.end_date || ''
  if (!start && !end) return ''
  if (!end || end === start) return start || end
  return `${start} – ${end}`
}

// The scan page remembers its action and job per device, so a reload (or the
// phone killing the tab) does not send you back to Lookup without the job.
export function readScanContext(storage = globalThis.localStorage) {
  try {
    const saved = JSON.parse(storage?.getItem(SCAN_CONTEXT_KEY) || 'null')
    return saved && typeof saved.action === 'string' ? saved : null
  } catch {
    return null
  }
}

export function writeScanContext(context, storage = globalThis.localStorage) {
  try {
    if (context?.action) storage?.setItem(SCAN_CONTEXT_KEY, JSON.stringify(context))
    else storage?.removeItem(SCAN_CONTEXT_KEY)
  } catch {
    // Private mode or full storage: remembering is a convenience only.
  }
}

// What to restore from a saved context: the action, and its job if that job
// still exists and (when scanning out) is still open.
export function restorableScanContext(saved, jobs = []) {
  if (!SCAN_ACTIONS.includes(saved?.action)) return null
  if (!JOB_SCAN_ACTIONS.includes(saved.action) || !saved.jobId) return { action: saved.action, job: null }
  const job = jobs.find(item => item.id === saved.jobId) || null
  if (!job || (GOING_OUT.includes(saved.action) && isClosedJob(job))) return { action: saved.action, job: null }
  return { action: saved.action, job }
}

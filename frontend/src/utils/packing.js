export const PACKING_CLIENT_KEY = 'sw_packing_client_id'

export function newScanId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  const bytes = new Uint8Array(16)
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    crypto.getRandomValues(bytes)
  } else {
    for (let index = 0; index < bytes.length; index += 1) bytes[index] = Math.floor(Math.random() * 256)
  }
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
}

export function packingClientId() {
  if (typeof window === 'undefined') return 'server'
  let value = window.localStorage.getItem(PACKING_CLIENT_KEY)
  if (!value) {
    value = newScanId().slice(0, 12)
    window.localStorage.setItem(PACKING_CLIENT_KEY, value)
  }
  return value
}

export function packingScansUrl(sessionId) {
  return `/api/v1/warehouse/packing/sessions/${sessionId}/scans`
}

export function isNewerSnapshot(current, incoming) {
  if (!incoming) return false
  if (!current) return true
  // Another session (another job, or the check-in after packing): versions don't compare.
  if (current.session?.id !== incoming.session?.id) return true
  return Number(incoming.session?.version || 0) >= Number(current.session?.version || 0)
}

export function linePercent(line) {
  const needed = Number(line?.needed || 0)
  if (needed <= 0) return 0
  return Math.min(Number(line?.packed || 0) / needed, 1)
}

// Where the open cases of a job are kept: what is open while prepacking is not open while loading.
export function openCasesKey(jobId, mode = 'pack') {
  return !mode || mode === 'pack' ? String(jobId) : `${jobId}:${mode}`
}

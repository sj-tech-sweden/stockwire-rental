import { reactive } from 'vue'

import { getApiBaseUrl } from '../utils/runtime-config'
import { clearSnapshots, holdQueuedMutations } from './offline/orbitSync'

// Which data this browser last saw. It changes when a backup is restored on the server.
const DATA_KEY = 'sw_data_id'
const SESSION_KEYS = ['sw_token', 'sw_user', 'sw_refresh_token']
const NEVER_RESTORED = 'original'
const POLL_MS = 2000

// While `closed`, the app shows only that a backup is being restored.
export const restoreState = reactive({ closed: false, step: null })

export async function fetchRestoreStatus() {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/backups/status`, {
    cache: 'no-store',
    signal: AbortSignal.timeout(8000),
  })
  if (!response.ok) throw new Error(`Status ${response.status}`)
  return response.json()
}

let polling = false

function poll() {
  if (polling) return
  polling = true
  const again = async () => {
    try {
      const status = await fetchRestoreStatus()
      restoreState.step = status.step
      if (!status.closed) {
        // Whatever the pages hold can be half loaded or out of date.
        if (!await noticeNewData(status)) window.location.reload()
        return
      }
    } catch {
      // The server can be slow to answer now. Keep asking.
    }
    setTimeout(again, POLL_MS)
  }
  setTimeout(again, POLL_MS)
}

// After a restore, saved copies of the lists are wrong, the same numbers can mean other things, and
// everyone has to sign in again. True when that was the case.
async function noticeNewData(status) {
  const current = status.data_id || NEVER_RESTORED
  const seen = localStorage.getItem(DATA_KEY)
  if (seen === current) return false
  if (!seen && (current === NEVER_RESTORED || !localStorage.getItem('sw_token'))) {
    localStorage.setItem(DATA_KEY, current)
    return false
  }
  // Changes saved offline were made to the earlier data. Someone has to look at them first.
  await holdQueuedMutations()
  await clearSnapshots()
  SESSION_KEYS.forEach(key => localStorage.removeItem(key))
  // Last, so that it starts over if the browser is closed halfway.
  localStorage.setItem(DATA_KEY, current)
  // A warehouse display has a sign-in of its own, which still works.
  if (window.location.pathname.startsWith('/display')) window.location.reload()
  else window.location.assign('/login?reason=restored')
  return true
}

/** Ask the server whether a backup is being, or was, restored. False when this browser must wait. */
export async function checkRestore() {
  let status
  try {
    status = await fetchRestoreStatus()
  } catch {
    return false
  }
  if (status.closed) {
    restoreState.step = status.step
    restoreState.closed = true
    poll()
    return false
  }
  return !await noticeNewData(status)
}

const STARTED_KEY = 'sw_restore_started'

/** Remember a restore that was started here, because the page reloads when it is over. */
export function rememberRestore(id) {
  sessionStorage.setItem(STARTED_KEY, id)
}

/** The error code of the restore that was started here, once, or null when it went well. */
export async function takeRestoreFailure() {
  const id = sessionStorage.getItem(STARTED_KEY)
  if (!id) return null
  const status = await fetchRestoreStatus()
  if (status.last_id !== id) return null
  sessionStorage.removeItem(STARTED_KEY)
  return status.last_error
}

/** The answer to any request while the server is closed. */
export function isClosedForRestore(error) {
  return error?.response?.status === 503 && error.response.data?.code === 'restoring'
}

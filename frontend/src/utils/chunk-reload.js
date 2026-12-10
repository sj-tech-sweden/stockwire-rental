// Pages are lazy-loaded chunks with content hashes in their file names. After a
// new release is deployed the service worker activates straight away
// (skipWaiting + clientsClaim) and removes the old precache, but a tab that is
// already open still runs the old bundle. Its next lazy import asks for a chunk
// that no longer exists, the import fails and the navigation is silently
// aborted until the user reloads. Detect that and do the reload for them.

const RELOAD_GUARD_KEY = 'sw_chunk_reload_at'
const RELOAD_GUARD_MS = 10_000

const CHUNK_ERROR_PATTERNS = [
  /Failed to fetch dynamically imported module/i, // Chromium
  /error loading dynamically imported module/i, // Firefox
  /Importing a module script failed/i, // Safari
  /Unable to preload CSS/i, // Vite CSS preload
  /Loading (CSS )?chunk [\w-]+ failed/i,
  /is not a valid JavaScript MIME type/i, // index.html served for a missing chunk
]

export function isChunkLoadError(error) {
  if (!error) return false
  if (error.name === 'ChunkLoadError') return true
  const message = String(error.message || error)
  return CHUNK_ERROR_PATTERNS.some(pattern => pattern.test(message))
}

// Returns true when a reload was started. A short guard stops a reload loop if
// the chunk is genuinely missing on the server too.
export function reloadForStaleChunk(targetPath, { storage = window.sessionStorage, location = window.location, now = Date.now() } = {}) {
  let last = 0
  try {
    last = Number(storage.getItem(RELOAD_GUARD_KEY) || 0)
  } catch {
    last = 0
  }
  if (last && now - last < RELOAD_GUARD_MS) return false
  try {
    storage.setItem(RELOAD_GUARD_KEY, String(now))
  } catch {
    // Storage can be unavailable (private mode); still reload once.
  }
  if (targetPath) {
    location.assign(targetPath)
  } else {
    location.reload()
  }
  return true
}

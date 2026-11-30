// Build the axios/queue config that carries auto-save metadata to the backend.
// The same headers object is persisted with offline mutations so replayed
// writes produce the same history entry.
export function withAutoSaveMeta(opts = {}) {
  return opts?.meta ? { headers: { 'X-Auto-Save-Meta': JSON.stringify(opts.meta) } } : {}
}

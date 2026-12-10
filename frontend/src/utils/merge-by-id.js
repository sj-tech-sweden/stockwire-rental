// Cached rows first, then current rows replacing cached ones with the same id.
// Used when a store applies a change before its list was loaded this session,
// so the cached list is kept instead of being overwritten by that one row.
export function mergeById(cached, current) {
  const merged = new Map()
  for (const row of Array.isArray(cached) ? cached : []) merged.set(row?.id, row)
  for (const row of Array.isArray(current) ? current : []) merged.set(row?.id, row)
  return [...merged.values()]
}

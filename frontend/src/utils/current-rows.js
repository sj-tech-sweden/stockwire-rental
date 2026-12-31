// The selected rows as they are in the list now, without those that are no longer in it.
export function currentRows(selected, rows) {
  const byId = new Map((rows || []).map(row => [row.id, row]))
  return selected.map(row => byId.get(row.id)).filter(Boolean)
}

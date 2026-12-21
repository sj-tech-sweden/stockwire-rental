// Two people editing the layout at once: last save wins, but nobody should be overwritten without
// knowing. When editing starts the editor keeps a snapshot of every location's layout; while it is
// open, any change that reaches the shared data for a room the editor is working in is a change by
// someone else. "Room" means the whole top-level location (with everything in it), as decided in
// the plan. Pure: the tab only passes zones and the draft in.

const FIELDS = ['parent_id', 'pos_x', 'pos_y', 'pos_z', 'map_width', 'map_depth', 'map_height', 'rotation', 'map_shape', 'code', 'name', 'zone_type']

const key = value => JSON.stringify(value ?? null)

export function snapshotLayout(zones) {
  const out = new Map()
  for (const zone of zones) {
    if (zone.id < 0) continue
    const entry = { name: zone.name || zone.code || String(zone.id) }
    for (const field of FIELDS) entry[field] = zone[field] ?? null
    out.set(zone.id, entry)
  }
  return out
}

// The top-level location a zone belongs to (itself when it has no parent), following parents in `byId`.
export function topLevelOf(byId, id) {
  let current = byId.get(id)
  const seen = new Set()
  while (current && current.parent_id != null && byId.has(current.parent_id) && !seen.has(current.id)) {
    seen.add(current.id)
    current = byId.get(current.parent_id)
  }
  return current ? current.id : null
}

// The rooms the editor is working in: the ones the draft touches and the selected location's.
export function roomsTouched(zones, draft, selectedId = null) {
  const byId = new Map(zones.map(zone => [zone.id, zone]))
  const rooms = new Set()
  for (const id of draft.keys()) {
    if (id < 0) {
      const parent = draft.get(id).parent_id
      if (parent != null && byId.has(parent)) rooms.add(topLevelOf(byId, parent))
      continue
    }
    if (byId.has(id)) rooms.add(topLevelOf(byId, id))
  }
  if (selectedId != null && selectedId >= 0 && byId.has(selectedId)) rooms.add(topLevelOf(byId, selectedId))
  rooms.delete(null)
  return rooms
}

// What changed in the shared data since the snapshot, inside `rooms`: [{ id, name, kind, fields, mine }]
// with kind 'changed' | 'added' | 'removed', and `mine` when the draft also edits that location.
export function foreignChanges(snapshot, zones, rooms, draft = new Map()) {
  if (!rooms.size) return []
  const now = snapshotLayout(zones)
  const nowById = new Map(zones.map(zone => [zone.id, zone]))
  // Rooms by the structure the snapshot had, for what was removed.
  const thenZones = [...snapshot].map(([id, entry]) => ({ id, parent_id: entry.parent_id }))
  const thenById = new Map(thenZones.map(zone => [zone.id, zone]))
  const out = []
  for (const [id, entry] of now) {
    const before = snapshot.get(id)
    const room = topLevelOf(nowById, id)
    if (!before) {
      if (rooms.has(room)) out.push({ id, name: entry.name, kind: 'added', fields: [], mine: false })
      continue
    }
    const fields = FIELDS.filter(field => key(before[field]) !== key(entry[field]))
    if (!fields.length) continue
    // In a room of interest before or after the change (a location moved out of it counts too).
    if (rooms.has(room) || rooms.has(topLevelOf(thenById, id))) out.push({ id, name: entry.name, kind: 'changed', fields, stamp: key(fields.map(field => entry[field])), mine: draft.has(id) })
  }
  for (const [id, before] of snapshot) {
    if (now.has(id)) continue
    if (rooms.has(topLevelOf(thenById, id))) out.push({ id, name: before.name, kind: 'removed', fields: [], mine: draft.has(id) })
  }
  return out
}

// A short signature of a set of changes, to remember which ones were already acknowledged.
export const changesKey = changes => changes.map(c => `${c.id}:${c.kind}:${c.fields.join('+')}:${c.stamp ?? ''}`).sort().join('|')

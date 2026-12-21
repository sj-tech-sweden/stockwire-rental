// The logic of editing the warehouse layout in 3D, without any WebGL or Vue: what a location's
// layout is, how a move, a resize or a turn changes it (and what is inside it), what the drag
// handles are and how a drag on one changes the location, and an undo history. The view only
// reports where the pointer is; everything that decides what that means is here, so it is tested.
//
// A location's layout is pos_x, pos_y (its unrotated corner on the floor plan), pos_z (how high
// off the floor), map_width, map_depth, map_height and rotation (degrees, about its own centre).
// All in centimetres, the same fields the rest of the app already edits.

export const LAYOUT_FIELDS = ['pos_x', 'pos_y', 'pos_z', 'map_width', 'map_depth', 'map_height', 'rotation']
export const MIN_SIZE_CM = 5
export const GRID_CM = 10
export const ROTATE_SNAP = 90
const HANDLE_REACH_CM = 40 // how far in front of the location the turn handle stands

const n = value => (Number.isFinite(Number(value)) ? Number(value) : 0)
const rad = degrees => (degrees * Math.PI) / 180
export const normalDegrees = value => ((Math.round(n(value)) % 360) + 360) % 360
export const snap = (value, step) => (step > 0 ? Math.round(value / step) * step : value)

// The layout of a zone as numbers (a missing value counts as 0, and a missing size as nothing).
export function layoutOf(zone) {
  const out = {}
  for (const field of LAYOUT_FIELDS) out[field] = zone?.[field] == null ? null : n(zone[field])
  return out
}

// The zones as the editor sees them: the saved ones with the unsaved edits laid over them.
export function mergeDraft(zones, draft) {
  if (!draft || !draft.size) return zones
  return zones.map(zone => (draft.has(zone.id) ? { ...zone, ...draft.get(zone.id) } : zone))
}

export function descendantsOf(zones, id) {
  const children = new Map()
  for (const zone of zones) {
    if (zone.parent_id == null) continue
    if (!children.has(zone.parent_id)) children.set(zone.parent_id, [])
    children.get(zone.parent_id).push(zone.id)
  }
  const out = []
  const seen = new Set([id])
  const queue = [id]
  while (queue.length) {
    for (const child of children.get(queue.shift()) || []) {
      if (seen.has(child)) continue
      seen.add(child)
      out.push(child)
      queue.push(child)
    }
  }
  return out
}

const centreOf = layout => ({ x: n(layout.pos_x) + n(layout.map_width) / 2, y: n(layout.pos_y) + n(layout.map_depth) / 2 })

// Sets a zone's layout to `next` (a partial layout). What is inside it follows when the zone is
// moved, raised or turned (the children are stored in plan coordinates, so they are moved too),
// and stays put when the zone is only resized. Returns a new draft (a Map of zone id to the
// changed fields); the one passed in is not touched.
export function applyLayout(zones, draft, id, next) {
  const byId = new Map(mergeDraft(zones, draft).map(zone => [zone.id, zone]))
  const current = layoutOf(byId.get(id))
  const target = { ...current, ...next }
  if (target.rotation != null) target.rotation = normalDegrees(target.rotation)
  const out = new Map(draft)
  const changed = {}
  for (const field of LAYOUT_FIELDS) if (target[field] !== current[field]) changed[field] = target[field]
  if (!Object.keys(changed).length) return out
  out.set(id, { ...(out.get(id) || {}), ...changed })

  const sameSize = target.map_width === current.map_width && target.map_depth === current.map_depth
  if (!sameSize) return out
  const from = centreOf(current)
  const to = centreOf(target)
  const dz = n(target.pos_z) - n(current.pos_z)
  const turn = n(target.rotation) - n(current.rotation)
  for (const childId of descendantsOf(zones, id)) {
    const child = layoutOf(byId.get(childId))
    if (child.pos_x == null || child.pos_y == null) continue
    const c = centreOf(child)
    // Turn about the zone's centre, then carry along with the zone.
    const dx = c.x - from.x
    const dy = c.y - from.y
    const a = rad(turn)
    const nx = to.x + dx * Math.cos(a) - dy * Math.sin(a)
    const ny = to.y + dx * Math.sin(a) + dy * Math.cos(a)
    const patch = {
      pos_x: Math.round(nx - n(child.map_width) / 2),
      pos_y: Math.round(ny - n(child.map_depth) / 2),
    }
    if (dz) patch.pos_z = n(child.pos_z) + dz
    if (turn) patch.rotation = normalDegrees(n(child.rotation) + turn)
    const kept = {}
    for (const [field, value] of Object.entries(patch)) if (value !== child[field]) kept[field] = value
    if (Object.keys(kept).length) out.set(childId, { ...(out.get(childId) || {}), ...kept })
  }
  return out
}

// --- Handles -------------------------------------------------------------------------------

// Where the drag handles of a zone stand, in plan coordinates. 'e' 'w' 'n' 's' resize an edge
// (in the zone's own, possibly turned, frame), 'top' sets the height and 'rot' turns it.
export function handlesFor(layout) {
  const w = n(layout.map_width)
  const d = n(layout.map_depth)
  const c = centreOf(layout)
  const a = rad(n(layout.rotation))
  const at = (u, v) => ({ x: c.x + u * Math.cos(a) - v * Math.sin(a), y: c.y + u * Math.sin(a) + v * Math.cos(a) })
  const z = n(layout.pos_z)
  const h = n(layout.map_height)
  return [
    { id: 'e', kind: 'resize', ...at(w / 2, 0), z },
    { id: 'w', kind: 'resize', ...at(-w / 2, 0), z },
    { id: 's', kind: 'resize', ...at(0, d / 2), z },
    { id: 'n', kind: 'resize', ...at(0, -d / 2), z },
    { id: 'top', kind: 'height', x: c.x, y: c.y, z: z + (h > 0 ? h : 0) },
    { id: 'rot', kind: 'rotate', ...at(0, -d / 2 - HANDLE_REACH_CM), z },
  ]
}

// The new layout when a handle (or the body, id 'body') is dragged from `start` to `point`, both
// in plan coordinates ({ x, y, z }). `base` is the layout when the drag began, so a drag is always
// worked out from where it started and does not drift.
export function dragResult(base, handleId, start, point, { grid = GRID_CM, rotateSnap = ROTATE_SNAP } = {}) {
  const w = n(base.map_width)
  const d = n(base.map_depth)
  const c = centreOf(base)
  const a = rad(n(base.rotation))
  if (handleId === 'body') {
    return {
      pos_x: Math.round(snap(n(base.pos_x) + (point.x - start.x), grid)),
      pos_y: Math.round(snap(n(base.pos_y) + (point.y - start.y), grid)),
    }
  }
  if (handleId === 'top') {
    return { map_height: Math.max(MIN_SIZE_CM, Math.round(snap(point.z - n(base.pos_z), grid))) }
  }
  if (handleId === 'rot') {
    // The handle stands in front (north, -y in the zone's own frame): straight up is no turn.
    const degrees = (Math.atan2(point.y - c.y, point.x - c.x) * 180) / Math.PI + 90
    return { rotation: normalDegrees(snap(degrees, rotateSnap)) }
  }
  if (!['e', 'w', 'n', 's'].includes(handleId)) return {}
  // The pointer in the zone's own frame, then the dragged edge goes there and the opposite one stays.
  const dx = point.x - c.x
  const dy = point.y - c.y
  const u = dx * Math.cos(a) + dy * Math.sin(a)
  const v = -dx * Math.sin(a) + dy * Math.cos(a)
  let width = w
  let depth = d
  let shiftU = 0
  let shiftV = 0
  if (handleId === 'e' || handleId === 'w') {
    const fixed = handleId === 'e' ? -w / 2 : w / 2
    width = Math.max(MIN_SIZE_CM, snap(Math.abs(u - fixed), grid))
    const moved = handleId === 'e' ? fixed + width : fixed - width // where the dragged edge is now
    shiftU = (moved + fixed) / 2
  } else {
    const fixed = handleId === 's' ? -d / 2 : d / 2
    depth = Math.max(MIN_SIZE_CM, snap(Math.abs(v - fixed), grid))
    const moved = handleId === 's' ? fixed + depth : fixed - depth
    shiftV = (moved + fixed) / 2
  }
  const centre = { x: c.x + shiftU * Math.cos(a) - shiftV * Math.sin(a), y: c.y + shiftU * Math.sin(a) + shiftV * Math.cos(a) }
  return {
    map_width: Math.round(width),
    map_depth: Math.round(depth),
    pos_x: Math.round(centre.x - width / 2),
    pos_y: Math.round(centre.y - depth / 2),
  }
}

// --- Saving ----------------------------------------------------------------------------------

// The items for the bulk layout endpoint: for each edited zone only the fields that differ from
// what is saved (an edit that was undone by hand is not sent).
export function changesFrom(zones, draft) {
  const byId = new Map(zones.map(zone => [zone.id, zone]))
  const items = []
  for (const [id, patch] of draft) {
    const saved = layoutOf(byId.get(id))
    const item = { id }
    for (const [field, value] of Object.entries(patch)) if (value !== saved[field]) item[field] = value
    if (Object.keys(item).length > 1) items.push(item)
  }
  return items
}

// --- Undo ------------------------------------------------------------------------------------

// A history of drafts. `push` before a change remembers the draft as it was; undo and redo swap
// the current draft with a remembered one.
export function createHistory(limit = 100) {
  const undoStack = []
  const redoStack = []
  return {
    push(draft) {
      undoStack.push(new Map(draft))
      if (undoStack.length > limit) undoStack.shift()
      redoStack.length = 0
    },
    undo(current) {
      if (!undoStack.length) return null
      redoStack.push(new Map(current))
      return undoStack.pop()
    },
    redo(current) {
      if (!redoStack.length) return null
      undoStack.push(new Map(current))
      return redoStack.pop()
    },
    // A gesture that turned out to change nothing leaves no step behind.
    dropLast() { undoStack.pop() },
    clear() { undoStack.length = 0; redoStack.length = 0 },
    get canUndo() { return undoStack.length > 0 },
    get canRedo() { return redoStack.length > 0 },
  }
}

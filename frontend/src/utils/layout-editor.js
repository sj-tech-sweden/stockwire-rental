// The logic of editing the warehouse layout in 3D, without any WebGL or Vue: what a location's
// layout is, how a move, a resize or a turn changes it (and what is inside it), what the drag
// handles are and how a drag on one changes the location, and an undo history. The view only
// reports where the pointer is; everything that decides what that means is here, so it is tested.
//
// A location's layout is pos_x, pos_y (its unrotated corner on the floor plan), pos_z (how high
// off the floor), map_width, map_depth, map_height and rotation (degrees, about its own centre).
// All in centimetres, the same fields the rest of the app already edits.

import { FLOOR, GROUND, covers, floorOf, groundOf, isConnector, levelParts, newInBuilding, openPart } from './building-floors'
import { addressOfArea, areaWith, mapAreas, zonesInArea } from './map-areas'
import { scaleShape, shapeKey, shapeOfZone } from './room-shape'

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
  const merged = zones.map(zone => (draft.has(zone.id) ? { ...zone, ...draft.get(zone.id) } : zone))
  // Locations drawn in the editor and not saved yet have negative ids and live in the draft whole.
  for (const [id, zone] of draft) if (id < 0) merged.push({ ...zone })
  return merged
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
  const all = mergeDraft(zones, draft)
  const byId = new Map(all.map(zone => [zone.id, zone]))
  const current = layoutOf(byId.get(id))
  const target = { ...current, ...next }
  if (target.rotation != null) target.rotation = normalDegrees(target.rotation)
  const out = new Map(draft)
  const changed = {}
  for (const field of LAYOUT_FIELDS) if (target[field] !== current[field]) changed[field] = target[field]
  // A room that is not a rectangle: an outline given in the patch is taken as it is, and one that
  // is only resized is stretched with its box.
  const currentShape = byId.get(id)?.map_shape ?? null
  let nextShape = currentShape
  if ('map_shape' in next) nextShape = next.map_shape
  else if (currentShape && (target.map_width !== current.map_width || target.map_depth !== current.map_depth) && shapeOfZone(byId.get(id))) {
    nextShape = scaleShape(shapeOfZone(byId.get(id)), current.map_width, current.map_depth, target.map_width, target.map_depth)
  }
  if (shapeKey(nextShape) !== shapeKey(currentShape)) changed.map_shape = nextShape
  if (!Object.keys(changed).length) return out
  out.set(id, { ...(out.get(id) || {}), ...changed })

  const sameSize = target.map_width === current.map_width && target.map_depth === current.map_depth
  if (!sameSize) return out
  const from = centreOf(current)
  const to = centreOf(target)
  const dz = n(target.pos_z) - n(current.pos_z)
  const turn = n(target.rotation) - n(current.rotation)
  for (const childId of descendantsOf(all, id)) {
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

// --- Where a new location starts ----------------------------------------------------------------

const START_GAP_CM = 200 // between a new top-level location and what is already there

// The floor area a location covers once turned.
function floorArea(zone) {
  const w = n(zone.map_width)
  const d = n(zone.map_depth)
  const c = centreOf(zone)
  const sin = Math.abs(Math.sin(rad(n(zone.rotation))))
  const cos = Math.abs(Math.cos(rad(n(zone.rotation))))
  const fw = w * cos + d * sin
  const fd = d * cos + w * sin
  return { x0: c.x - fw / 2, y0: c.y - fd / 2, x1: c.x + fw / 2, y1: c.y + fd / 2 }
}

// Where a new location is put when nobody has said where. In another location: at its corner. On
// the top level: to the right of everything at the same site and address, so two warehouses do not
// end up on top of each other. `layout` is the size and rotation of the new location, `address` a
// location with its address fields.
export function startPosition(zones, { parentId = null, siteId = null, defaultSiteId = null, layout = {}, address = {} } = {}) {
  if (parentId != null) {
    const parent = zones.find(zone => zone.id === parentId)
    return { pos_x: n(parent?.pos_x), pos_y: n(parent?.pos_y), pos_z: n(parent?.pos_z) }
  }
  const siteOf = zone => zone.effective_site_id ?? zone.site_id ?? defaultSiteId
  const site = siteId ?? defaultSiteId
  const own = { ...address, id: address.id ?? 'new', parent_id: null }
  const atSite = [...zones.filter(zone => siteOf(zone) === site && zone.id !== own.id), own]
  const areas = zonesInArea(atSite, areaWith(mapAreas(atSite), own.id))
    .filter(zone => zone.id !== own.id && zone.pos_x != null && zone.pos_y != null && n(zone.map_width) > 0 && n(zone.map_depth) > 0)
    .map(floorArea)
  if (!areas.length) return { pos_x: 0, pos_y: 0, pos_z: 0 }
  const area = floorArea({ ...layout, pos_x: 0, pos_y: 0 })
  return {
    pos_x: Math.ceil((Math.max(...areas.map(area => area.x1)) + START_GAP_CM - area.x0) / GRID_CM) * GRID_CM,
    pos_y: Math.round(snap(Math.min(...areas.map(other => other.y0)) - area.y0, GRID_CM)),
    pos_z: 0,
  }
}

// --- Placing a location that has no layout yet ----------------------------------------------------

// A location with no position or size (a top-level "warehouse" that only groups things, say) cannot
// be drawn or have handles. This gives it one: the box round everything inside it that has a
// position, with `margin` cm to spare, as high as the tallest thing inside; or, with nothing inside
// to go by, the usual size of its type where a new location starts.
export function placeZone(zones, draft, id, { margin = 100, defaultSiteId = null } = {}) {
  const all = mergeDraft(zones, draft)
  const zone = all.find(z => z.id === id)
  if (!zone) return {}
  const boxes = descendantsOf(all, id).map(childId => all.find(z => z.id === childId)).filter(z => z && z.pos_x != null && z.pos_y != null && n(z.map_width) > 0 && n(z.map_depth) > 0)
  if (!boxes.length) {
    const sizes = NEW_ZONE_DEFAULTS[zone.zone_type] || NEW_ZONE_DEFAULTS.warehouse
    const start = startPosition(all, { parentId: zone.parent_id, siteId: zone.effective_site_id, defaultSiteId, address: zone, layout: { map_width: sizes.w, map_depth: sizes.d } })
    return { ...start, pos_z: zone.pos_z == null ? start.pos_z : n(zone.pos_z), map_width: sizes.w, map_depth: sizes.d, map_height: sizes.h, rotation: 0 }
  }
  let x0 = Infinity
  let y0 = Infinity
  let x1 = -Infinity
  let y1 = -Infinity
  // A floor stands at its lowest contents, anything else on the ground.
  const isFloor = zone.zone_type === FLOOR
  const base = isFloor ? Math.min(...boxes.map(box => n(box.pos_z))) : 0
  let top = base
  for (const box of boxes) {
    const w = n(box.map_width)
    const d = n(box.map_depth)
    const c = centreOf(box)
    const a = rad(n(box.rotation))
    for (const [u, v] of [[-w / 2, -d / 2], [w / 2, -d / 2], [w / 2, d / 2], [-w / 2, d / 2]]) {
      const x = c.x + u * Math.cos(a) - v * Math.sin(a)
      const y = c.y + u * Math.sin(a) + v * Math.cos(a)
      x0 = Math.min(x0, x)
      y0 = Math.min(y0, y)
      x1 = Math.max(x1, x)
      y1 = Math.max(y1, y)
    }
    top = Math.max(top, n(box.pos_z) + n(box.map_height))
  }
  return {
    pos_x: Math.round(snap(x0 - margin, GRID_CM)),
    pos_y: Math.round(snap(y0 - margin, GRID_CM)),
    pos_z: base,
    map_width: Math.round(snap(x1 - x0 + 2 * margin, GRID_CM)),
    map_depth: Math.round(snap(y1 - y0 + 2 * margin, GRID_CM)),
    map_height: Math.max(Math.round(snap(top - base + 50, GRID_CM)), isFloor ? NEW_ZONE_DEFAULTS.floor.h : NEW_ZONE_DEFAULTS.warehouse.h),
    rotation: 0,
  }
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
    if (typeof id !== 'number' || id < 0) continue // a new location is sent whole (see createsFrom); device edits are not zones
    const saved = { ...layoutOf(byId.get(id)), map_shape: byId.get(id)?.map_shape ?? null }
    const item = { id }
    for (const [field, value] of Object.entries(patch)) {
      const same = field === 'map_shape' ? shapeKey(value ?? null) === shapeKey(saved.map_shape) : value === saved[field]
      if (!same) item[field] = value
    }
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

// --- Drawing new locations ---------------------------------------------------------------------

// Size (width, depth, height in cm) a location of each type starts with when it is clicked rather
// than dragged out, and the height it is drawn at.
export const NEW_ZONE_DEFAULTS = {
  warehouse: { w: 500, d: 400, h: 300 },
  rack: { w: 120, d: 60, h: 200 },
  shelf: { w: 100, d: 40, h: 3 },
  bin: { w: 40, d: 30, h: 30 },
  pallet: { w: 120, d: 80, h: 15 },
  stage: { w: 400, d: 300, h: 100 },
  truck: { w: 240, d: 600, h: 250 },
  workshop: { w: 400, d: 300, h: 230 },
  floor: { w: 500, d: 400, h: 280 },
  stairs: { w: 120, d: 420, h: 300 },
  elevator: { w: 200, d: 200, h: 530 },
}
export const NEW_ZONE_TYPES = Object.keys(NEW_ZONE_DEFAULTS)
const CODE_PREFIX = { warehouse: 'ROOM', rack: 'RACK', shelf: 'SHELF', bin: 'BIN', pallet: 'PALLET', stage: 'STAGE', truck: 'TRUCK', workshop: 'WORKSHOP', floor: 'FLOOR', stairs: 'STAIRS', elevator: 'ELEVATOR' }
const MAX_CODE_LENGTH = 50

const nextTempId = (draft) => {
  const used = [...draft.keys()].filter(id => id < 0)
  return used.length ? Math.min(...used) - 1 : -1
}

// A location drawn in this draft has a small negative id; one saved while offline sits in the list
// under an id of its own (at or below -1e9) until the queued save has been sent.
export const PENDING_ID = -1e9
export const isNew = id => id < 0 && id > PENDING_ID
export const isPending = id => typeof id === 'number' && id <= PENDING_ID

// A code that is not taken (compared without regard to case): PREFIX-1, PREFIX-2, ...
export function uniqueCode(prefix, taken) {
  const used = new Set([...taken].map(code => String(code).toLowerCase()))
  const base = String(prefix || 'LOC').slice(0, MAX_CODE_LENGTH - 6)
  for (let i = 1; i < 100000; i += 1) {
    const code = `${base}-${i}`
    if (!used.has(code.toLowerCase())) return code
  }
  return `${base}-${Date.now()}`
}

// The next code after one like RACK-3 or RACK-3B (the number grows, a different ending is kept off).
export function nextCodeLike(code, taken) {
  const match = String(code).match(/^(.*?)(\d+)$/)
  const prefix = match ? match[1] : `${code}-`
  const used = new Set([...taken].map(item => String(item).toLowerCase()))
  let n = match ? Number(match[2]) + 1 : 2
  for (let guard = 0; guard < 100000; guard += 1, n += 1) {
    const next = `${prefix}${n}`.slice(0, MAX_CODE_LENGTH)
    if (!used.has(next.toLowerCase())) return next
  }
  return uniqueCode(prefix, taken)
}

const takenCodes = zones => zones.map(zone => zone.code).filter(Boolean)
const areaOf = zone => n(zone.map_width) * n(zone.map_depth)

// The smallest location a point (and size) on the floor falls inside, to be the parent of what is
// drawn there. A bin holds things, not locations, so it is never a parent. Null: top level.
export function parentFor(zones, point, { largest = false } = {}) {
  let best = null
  for (const zone of zones) {
    if (zone.zone_type === 'bin' || isConnector(zone)) continue
    if (zone.pos_x == null || zone.pos_y == null || !(n(zone.map_width) > 0) || !(n(zone.map_depth) > 0)) continue
    const w = n(zone.map_width)
    const d = n(zone.map_depth)
    const c = { x: n(zone.pos_x) + w / 2, y: n(zone.pos_y) + d / 2 }
    const a = rad(n(zone.rotation))
    const u = (point.x - c.x) * Math.cos(a) + (point.y - c.y) * Math.sin(a)
    const v = -(point.x - c.x) * Math.sin(a) + (point.y - c.y) * Math.cos(a)
    if (Math.abs(u) > w / 2 || Math.abs(v) > d / 2) continue
    if (zone.zone_type === FLOOR && !covers(zone, point)) continue // the part of the building this floor leaves open
    if (!best || (largest ? areaOf(zone) > areaOf(best) : areaOf(zone) < areaOf(best))) best = zone
  }
  return best
}

// What stands in a room or on a floor: no room, stairs or elevator is inside it.
const FURNITURE = new Set(['rack', 'shelf', 'bin', 'pallet'])

// What a new location drawn at a point of one floor of the map is put in: { parentId, posZ }, posZ only
// when the parent does not say it (and then `fill`, the open part there, when that is a rectangle). `level` is that floor (see levelsOf), null when there is only the
// ground. A new floor goes in the building: beside the floor that is shown where that one is open,
// otherwise above the others. Null when there is no floor to stand on at that point.
export function placeAt(zones, point, { type = 'rack', level = null } = {}) {
  const upstairs = level != null && level.key !== GROUND // the ground is there everywhere, whether or not somebody made a floor for it
  if (type === FLOOR) {
    // The largest: a room in the building is a warehouse too.
    const building = parentFor(zones.filter(zone => zone.zone_type === 'warehouse' && !floorOf(zones, zone.id)), point, { largest: true })
      || parentFor(zones.filter(zone => zone.parent_id == null && zone.zone_type !== FLOOR), point, { largest: true })
    const open = upstairs && !level.floors.some(zone => covers(zone, point))
    return { parentId: building?.id ?? null, ...(open && building ? { posZ: groundOf(zones, building) + level.z, fill: openPart(building, level.floors, point) } : {}) }
  }
  const holds = type === 'warehouse' || isConnector({ zone_type: type }) ? zone => !FURNITURE.has(zone.zone_type) : () => true
  if (!level) return { parentId: parentFor(zones.filter(holds), point)?.id ?? null }
  const { own } = levelParts(zones, level)
  const onLevel = zones.filter(zone => own.has(zone.id) && holds(zone) && (!upstairs || floorOf(zones, zone.id)))
  const parent = parentFor(onLevel, point)
  return !parent && upstairs ? null : { parentId: parent?.id ?? null }
}

// Where on a parent a new location stands: on a thin board it is on top of it, otherwise on the floor.
export function baseHeightFor(parent) {
  if (!parent) return 0
  const board = parent.zone_type === 'shelf' && n(parent.map_height) > 0 && n(parent.map_height) <= 10
  return n(parent.pos_z) + (board ? n(parent.map_height) : 0)
}

// Adds a new location of `type` covering `rect` ({ x, y, w, d }; w and d may be missing to take the
// type's size, centred on x, y). Returns the new draft and the id of the new location.
export function createZone(zones, draft, { type = 'rack', rect, parentId = undefined, siteId = null, area = null, posZ = null, fill = null } = {}) {
  const all = mergeDraft(zones, draft)
  const sizes = NEW_ZONE_DEFAULTS[type] || NEW_ZONE_DEFAULTS.rack
  const w = Math.max(MIN_SIZE_CM, Math.round(rect.w > 0 ? rect.w : sizes.w))
  const d = Math.max(MIN_SIZE_CM, Math.round(rect.d > 0 ? rect.d : sizes.d))
  const x = Math.round(rect.w > 0 ? rect.x : rect.x - w / 2)
  const y = Math.round(rect.d > 0 ? rect.y : rect.y - d / 2)
  const parent = parentId === undefined ? parentFor(all, { x: x + w / 2, y: y + d / 2 }) : all.find(zone => zone.id === parentId) || null
  const id = nextTempId(draft)
  const code = uniqueCode(CODE_PREFIX[type] || 'LOC', takenCodes(all))
  // Floors, stairs and elevators get their height and size from the building.
  const fitted = type === FLOOR || isConnector({ zone_type: type }) ? newInBuilding(all, type, parent, type === FLOOR ? posZ : null) : {}
  const whole = !(rect.w > 0) && !(rect.d > 0)
  // Beside another floor it does not cover the whole building, only what is open (or the usual size).
  if (!whole || posZ != null) for (const field of ['pos_x', 'pos_y', 'map_width', 'map_depth', 'map_shape', 'rotation']) delete fitted[field]
  else if (fitted.map_width && fitted.pos_x == null) Object.assign(fitted, { pos_x: Math.round(rect.x - fitted.map_width / 2), pos_y: Math.round(rect.y - fitted.map_depth / 2) })
  const zone = {
    id,
    code,
    name: code,
    zone_type: type,
    parent_id: parent ? parent.id : null,
    pos_x: x,
    pos_y: y,
    pos_z: baseHeightFor(parent),
    map_width: w,
    map_depth: d,
    map_height: sizes.h,
    rotation: 0,
    color: null,
    ...fitted,
    ...(posZ == null ? {} : { pos_z: posZ }),
    ...(whole && fill ? { pos_x: Math.round(fill.x), pos_y: Math.round(fill.y), map_width: Math.round(fill.w), map_depth: Math.round(fill.d) } : {}),
    // A new top-level location is at the address of the map it is drawn on.
    ...(parent ? {} : { ...addressOfArea(area), effective_site_id: siteId }),
  }
  const next = new Map(draft)
  next.set(id, zone)
  return { draft: next, id }
}

// Adds `count` shelves to a rack, one above the other over its height, each covering the rack.
export function addLevels(zones, draft, rackId, count) {
  const all = mergeDraft(zones, draft)
  const rack = all.find(zone => zone.id === rackId)
  if (!rack || !(count >= 1)) return { draft, ids: [] }
  const levels = Math.min(Math.floor(count), 20)
  const height = n(rack.map_height) > 0 ? n(rack.map_height) : NEW_ZONE_DEFAULTS.rack.h
  let current = draft
  const ids = []
  for (let level = 0; level < levels; level += 1) {
    const made = createZone(zones, current, {
      type: 'shelf', parentId: rackId,
      rect: { x: n(rack.pos_x), y: n(rack.pos_y), w: n(rack.map_width), d: n(rack.map_depth) },
    })
    // Evenly spaced from the floor up, the first one at the bottom.
    const z = Math.round(n(rack.pos_z) + (level * height) / levels)
    const zone = made.draft.get(made.id)
    made.draft.set(made.id, { ...zone, pos_z: z, rotation: n(rack.rotation) })
    current = made.draft
    ids.push(made.id)
  }
  return { draft: current, ids }
}

// Copies a location and what is inside it `count` times, each copy a further (dx, dy) along.
export function duplicateZone(zones, draft, id, { count = 1, dx = 0, dy = 0, siteId = null } = {}) {
  const all = mergeDraft(zones, draft)
  const source = all.find(zone => zone.id === id)
  if (!source || !(count >= 1)) return { draft, ids: [] }
  const tree = [source, ...descendantsOf(all, id).map(childId => all.find(zone => zone.id === childId))].filter(Boolean)
  const next = new Map(draft)
  const codes = takenCodes(all)
  const roots = []
  for (let copy = 1; copy <= Math.min(Math.floor(count), 100); copy += 1) {
    const ids = new Map()
    for (const zone of tree) {
      const newId = nextTempId(next)
      ids.set(zone.id, newId)
      const code = nextCodeLike(zone.code || CODE_PREFIX[zone.zone_type] || 'LOC', codes)
      codes.push(code)
      const keep = { ...zone }
      delete keep.effective_site_id
      next.set(newId, {
        ...keep,
        id: newId,
        code,
        name: zone.name === zone.code ? code : zone.name,
        parent_id: zone.id === source.id ? zone.parent_id : ids.get(zone.parent_id) ?? zone.parent_id,
        pos_x: n(zone.pos_x) + dx * copy,
        pos_y: n(zone.pos_y) + dy * copy,
        ...(zone.id === source.id && zone.parent_id == null ? { effective_site_id: siteId } : {}),
      })
    }
    roots.push(ids.get(source.id))
  }
  return { draft: next, ids: roots }
}

// Removes a location that was drawn and not saved yet, with what was drawn inside it.
export function removeNewZone(zones, draft, id) {
  if (!isNew(id)) return draft
  const all = mergeDraft(zones, draft)
  const next = new Map(draft)
  for (const gone of [id, ...descendantsOf(all, id)]) if (isNew(gone)) next.delete(gone)
  return next
}

// The locations the draft adds, as the items of the batch endpoint. `siteId` goes on the top-level
// ones (a location inside another belongs to the site of that one).
export function createsFrom(draft, siteId = null) {
  const items = []
  for (const [id, zone] of draft) {
    if (!isNew(id)) continue
    const top = zone.parent_id == null
    items.push({
      temp_id: id,
      parent_ref: zone.parent_id ?? null,
      code: String(zone.code || '').trim(),
      name: String(zone.name || '').trim() || String(zone.code || '').trim(),
      zone_type: zone.zone_type || 'rack',
      pos_x: zone.pos_x, pos_y: zone.pos_y, pos_z: zone.pos_z,
      map_width: zone.map_width, map_depth: zone.map_depth, map_height: zone.map_height,
      color: zone.color || null,
      rotation: normalDegrees(zone.rotation),
      ...(zone.map_shape ? { map_shape: zone.map_shape } : {}),
      ...(top && siteId != null ? { site_id: siteId } : {}),
      ...(top ? addressOfArea({ roots: [zone] }) : {}),
    })
  }
  return items
}

// What is in the draft that would be refused: a code that is empty, too long or used twice.
export function codeProblems(zones, draft) {
  const all = mergeDraft(zones, draft)
  const counts = new Map()
  for (const zone of all) {
    const key = String(zone.code || '').trim().toLowerCase()
    counts.set(key, (counts.get(key) || 0) + 1)
  }
  const out = []
  for (const [id, zone] of draft) {
    if (!isNew(id)) continue
    const code = String(zone.code || '').trim()
    if (!code) out.push({ id, problem: 'empty' })
    else if (code.length > MAX_CODE_LENGTH) out.push({ id, problem: 'long' })
    else if (counts.get(code.toLowerCase()) > 1) out.push({ id, problem: 'taken' })
  }
  return out
}

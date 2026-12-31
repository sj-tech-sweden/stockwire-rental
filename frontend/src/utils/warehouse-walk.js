// The maths of walking through the 3D warehouse: where to start, and how far a step gets before
// it meets a rack, a stage or a wall. Pure, in the scene's centimetres (x, y on the floor).
// The angle `yaw` is the camera's own: 0 looks towards smaller y (the top of the 2D map), and a
// positive yaw turns to the left, as in three.js.
import { LANDING_CM, covers, passes } from './building-floors'
import { framingFor, WALL_CM } from './warehouse-scene'
import { pointInShape, rectangleRing, toLocal, wallPieces } from './room-shape'

export const EYE_HEIGHT_CM = 170
export const RADIUS_CM = 25 // how close to a rack you can get
export const WALK_SPEED_CM_S = 140
export const RUN_FACTOR = 2
const LOW_PLATFORM_CM = 30 // a pallet or low stage can be stepped over
const BLOCKING = new Set(['rack', 'shelf_unit', 'pallet', 'platform'])
const START_DISTANCE_CM = 220
export const MAX_PITCH = 1.2

export function forwardOf(yaw) {
  return { x: -Math.sin(yaw), y: -Math.cos(yaw) }
}
export function rightOf(yaw) {
  return { x: Math.cos(yaw), y: -Math.sin(yaw) }
}

// What stops you: racks, stand-alone shelves, trucks and stages, but not a pallet or a low stage.
export function walkColliders(scene) {
  return scene.boxes
    .filter(box => BLOCKING.has(box.kind) && !((box.kind === 'pallet' || box.kind === 'platform') && box.h <= LOW_PLATFORM_CM))
    .map(box => ({ zoneId: box.zoneId, ...box.footprint, z0: box.z, z1: box.z + box.h }))
}

const DOOR_CLEARANCE_CM = 150 // a wall piece that starts higher than this (the wall over a door) can be walked under
const OUTSIDE_PAD_CM = 1500 // how far round the buildings you can walk, when you may leave a room

const roomsOf = scene => scene.boxes.filter(box => box.kind === 'floor')
const area = f => (f.x1 - f.x0) * (f.y1 - f.y0)
const mainRoom = scene => roomsOf(scene).reduce((a, b) => (!a || area(b.footprint) > area(a.footprint) ? b : a), null)
// Once any room has a door, window or opening you can leave a room through it: the walls become
// solid, apart from the doors, and the ground round the rooms can be walked. Until then you stay
// in the main room, as before.
export const hasDoors = scene => roomsOf(scene).some(box => box.shape?.openings?.length)

// The walls of every room as segments on the plan (walls with a gap are cut, the wall above a
// door does not stop you): { x1, y1, x2, y2 }. Empty until a room has a door.
// With `all`, the pieces above the doors come too: they stop you on the floor above.
export function walkWalls(scene, { all = false } = {}) {
  const doors = hasDoors(scene)
  // Without doors you stay in the main room, and when that room has an outline its walls are what
  // keeps you in (the box round it is wider than the room).
  const rooms = doors ? roomsOf(scene) : roomsOf(scene).filter(box => box === mainRoom(scene) && box.shape)
  const out = []
  for (const box of rooms) {
    const shape = box.shape || { outline: rectangleRing(box.w, box.d), holes: [], openings: [] }
    const a = (box.rotation * Math.PI) / 180
    const place = (x, y) => {
      const dx = x - box.w / 2
      const dy = y - box.d / 2
      return [box.x + box.w / 2 + dx * Math.cos(a) - dy * Math.sin(a), box.y + box.d / 2 + dx * Math.sin(a) + dy * Math.cos(a)]
    }
    for (const piece of wallPieces(shape, box.h)) {
      if (!all && piece.z0 >= DOOR_CLEARANCE_CM) continue
      const [x1, y1] = place(piece.x1, piece.y1)
      const [x2, y2] = place(piece.x2, piece.y2)
      out.push(all ? { x1, y1, x2, y2, z0: box.z + piece.z0, z1: box.z + piece.z1 } : { x1, y1, x2, y2 })
    }
  }
  return out
}

// --- Floors, stairs and elevators ---

// What you can stand on: the ground, the floors of rooms and buildings, stairs (as a slope) and the
// elevators at each of their stops. A floor is open where stairs come up through it.
export function walkSurfaces(scene) {
  const zoneOf = box => ({ pos_x: box.x, pos_y: box.y, pos_z: box.z, map_width: box.w, map_depth: box.d, map_height: box.h, rotation: box.rotation, map_shape: box.shape })
  const of = kind => scene.boxes.filter(box => box.kind === kind)
  const stairs = of('stairs').map(zoneOf)
  const elevators = of('elevator').map(box => ({ zoneId: box.zoneId, zone: zoneOf(box), stops: box.stops || [] }))
  const slabs = [...of('floor'), ...of('storey')].map(box => ({ zone: zoneOf(box), z: box.z }))
  return { slabs, stairs, elevators }
}
// The heights there is something to stand on at a point.
function heightsAt(surfaces, point) {
  const climbing = surfaces.stairs.filter(zone => covers(zone, point))
  const open = z => climbing.some(zone => passes(zone, { pos_z: z }))
  const out = open(0) ? [] : [0]
  for (const { zone, z } of surfaces.slabs) if (!open(z) && covers(zone, point)) out.push(z)
  for (const zone of climbing) {
    const local = toLocal(zone, point)
    out.push(zone.pos_z + zone.map_height * Math.min(Math.max(0.5 - local.y / zone.map_depth, 0), 1))
  }
  for (const { zone, stops } of surfaces.elevators) if (covers(zone, point)) out.push(...stops.map(stop => stop.z))
  return out
}
// The height you stand at when you step to `point` from height `z`; null when you cannot: a drop, or
// something over your head.
export function standingAt(surfaces, point, z) {
  const heights = heightsAt(surfaces, point)
  const under = heights.filter(h => h <= z + LANDING_CM)
  if (!under.length || heights.some(h => h > z + LANDING_CM && h < z + EYE_HEIGHT_CM)) return null
  const height = Math.max(...under)
  return z - height > LANDING_CM ? null : height
}
export const elevatorAt = (surfaces, point) => surfaces.elevators.find(({ zone, stops }) => stops.length > 1 && covers(zone, point)) || null
// Only what is beside you stops you, not a rack on another floor or a wall above the door.
const beside = (z, z0, z1) => z0 < z + DOOR_CLEARANCE_CM && z1 > z + LOW_PLATFORM_CM

const unionOf = rects => ({ x0: Math.min(...rects.map(r => r.x0)), y0: Math.min(...rects.map(r => r.y0)), x1: Math.max(...rects.map(r => r.x1)), y1: Math.max(...rects.map(r => r.y1)) })

// The upper floor a location is on (itself when it is one), or the top of what it is in.
function homeOf(scene, zoneId) {
  const byId = new Map(scene.boxes.map(box => [box.zoneId, box]))
  let box = byId.get(zoneId)
  let root = box
  for (let i = 0; box && i < 20; i += 1) {
    if (box.kind === 'storey') return box
    root = box
    box = byId.get(box.parentId)
  }
  return root
}
function storeyOf(scene, zoneId) {
  const home = homeOf(scene, zoneId)
  return home?.kind === 'storey' ? home : null
}
// How high the floor is that a location stands on.
export function floorHeightOf(scene, zoneId) {
  const home = homeOf(scene, zoneId)
  return home?.kind === 'storey' || home?.kind === 'floor' ? home.z : 0
}

// Where you may walk: inside the room if there is one, otherwise round the whole layout; with
// doors in the layout, round all of it (the walls keep you in or out).
// `include` is a point (or points) that must be reachable even when it lies outside the room, such
// as a rack placed outside the main room's outline.
export function walkBounds(scene, include = []) {
  return hasDoors(scene) ? outsideBounds(scene, include) : roomBounds(scene, include)
}
function outsideBounds(scene, include) {
  const rects = scene.boxes.map(box => box.footprint)
  if (!rects.length) return roomBounds(scene, include)
  let bounds = {
    x0: Math.min(...rects.map(r => r.x0)) - OUTSIDE_PAD_CM, y0: Math.min(...rects.map(r => r.y0)) - OUTSIDE_PAD_CM,
    x1: Math.max(...rects.map(r => r.x1)) + OUTSIDE_PAD_CM, y1: Math.max(...rects.map(r => r.y1)) + OUTSIDE_PAD_CM,
  }
  for (const point of [].concat(include)) {
    bounds = { x0: Math.min(bounds.x0, point.x - 2 * RADIUS_CM), y0: Math.min(bounds.y0, point.y - 2 * RADIUS_CM), x1: Math.max(bounds.x1, point.x + 2 * RADIUS_CM), y1: Math.max(bounds.y1, point.y + 2 * RADIUS_CM) }
  }
  return bounds
}
const inRect = (point, r) => point.x > r.x0 && point.x < r.x1 && point.y > r.y0 && point.y < r.y1
// The main room: the walking area until there are doors, and where a walk starts.
export function roomBounds(scene, include = []) {
  let bounds = null
  const rooms = scene.boxes.filter(box => box.kind === 'floor')
  if (rooms.length) {
    const room = mainRoom(scene)
    bounds = { x0: room.footprint.x0, y0: room.footprint.y0, x1: room.footprint.x1, y1: room.footprint.y1 }
  } else if (scene.bounds) {
    const pad = 150
    bounds = { x0: scene.bounds.min.x - pad, y0: scene.bounds.min.y - pad, x1: scene.bounds.max.x + pad, y1: scene.bounds.max.y + pad }
  }
  if (!bounds) return null
  for (const point of [].concat(include)) {
    // In another building or on a floor of it: all of that one too.
    for (const { footprint: r } of scene.boxes.filter(box => (box.kind === 'floor' || box.kind === 'storey') && inRect(point, box.footprint))) {
      bounds = { x0: Math.min(bounds.x0, r.x0), y0: Math.min(bounds.y0, r.y0), x1: Math.max(bounds.x1, r.x1), y1: Math.max(bounds.y1, r.y1) }
    }
    bounds = {
      x0: Math.min(bounds.x0, point.x - 2 * RADIUS_CM), y0: Math.min(bounds.y0, point.y - 2 * RADIUS_CM),
      x1: Math.max(bounds.x1, point.x + 2 * RADIUS_CM), y1: Math.max(bounds.y1, point.y + 2 * RADIUS_CM),
    }
  }
  return bounds
}

const hits = (point, rect, radius) => point.x > rect.x0 - radius && point.x < rect.x1 + radius && point.y > rect.y0 - radius && point.y < rect.y1 + radius
const blocked = (point, colliders, radius) => colliders.some(rect => hits(point, rect, radius))

// May you step from `from` to `to`? Into free space always; into a rack never; and from inside a
// rack only away from its middle (or along it), so you can leave but not cross it.
function canStep(from, to, colliders, radius) {
  return colliders.every((rect) => {
    if (!hits(to, rect, radius)) return true
    if (!hits(from, rect, radius)) return false
    const outward = (to.x - from.x) * (from.x - (rect.x0 + rect.x1) / 2) + (to.y - from.y) * (from.y - (rect.y0 + rect.y1) / 2)
    return outward >= -1e-9
  })
}

// How far a point is from the nearest wall, and which one.
function nearestWall(point, walls) {
  let best = null
  for (const wall of walls) {
    const dx = wall.x2 - wall.x1
    const dy = wall.y2 - wall.y1
    const len2 = dx * dx + dy * dy || 1
    const t = Math.min(Math.max(((point.x - wall.x1) * dx + (point.y - wall.y1) * dy) / len2, 0), 1)
    const distance = Math.hypot(point.x - (wall.x1 + dx * t), point.y - (wall.y1 + dy * t))
    if (!best || distance < best.distance) best = { distance, wall }
  }
  return best
}
// A wall stops you when you would get nearer to it than your own size and half its thickness.
const wallReach = radius => radius + WALL_CM / 2
function wallStops(from, to, walls, radius) {
  if (!walls.length) return false
  const near = nearestWall(to, walls)
  if (!near || near.distance >= wallReach(radius)) return false
  const was = nearestWall(from, walls)
  return !was || near.distance < was.distance - 1e-9 // already against it: stepping away is fine
}

function clampTo(point, bounds, radius) {
  if (!bounds) return point
  return {
    x: Math.min(Math.max(point.x, bounds.x0 + radius), bounds.x1 - radius),
    y: Math.min(Math.max(point.y, bounds.y0 + radius), bounds.y1 - radius),
  }
}

// Moves `forward` and `right` centimetres from where you are, sliding along whatever is in the
// way: if a step is blocked on one axis the other still goes. Someone who is inside something can
// only move towards the nearest way out, not deeper in or through to the other side.
// With `surfaces` you follow the floor up and down stairs, and stop at an open edge.
export function walkStep(position, move, yaw, colliders, bounds, radius = RADIUS_CM, walls = [], surfaces = null) {
  if (!surfaces) return walkFlat(position, move, yaw, colliders, bounds, radius, walls)
  // In short steps, so that a slow device does not miss the stairs.
  const parts = Math.max(1, Math.ceil(Math.hypot(move.forward || 0, move.right || 0) / 10))
  const small = { forward: (move.forward || 0) / parts, right: (move.right || 0) / parts }
  let at = { ...position, z: position.z || 0 }
  for (let i = 0; i < parts; i += 1) {
    const { z } = at
    const near = walls.filter(wall => beside(z, wall.z0, wall.z1))
    const solid = colliders.filter(rect => beside(z, rect.z0, rect.z1))
    const next = walkFlat(at, small, yaw, solid, bounds, radius, near, point => standingAt(surfaces, point, z) != null)
    if (next.x === at.x && next.y === at.y) break
    at = { ...next, z: standingAt(surfaces, next, z) ?? z }
  }
  return at
}
function walkFlat(position, { forward = 0, right = 0 }, yaw, colliders, bounds, radius, walls, stands = () => true) {
  const f = forwardOf(yaw)
  const r = rightOf(yaw)
  const dx = f.x * forward + r.x * right
  const dy = f.y * forward + r.y * right
  let next = { ...position }
  // One axis at a time, each from where the other left off.
  for (const axis of ['x', 'y']) {
    const moved = clampTo({ ...next, [axis]: next[axis] + (axis === 'x' ? dx : dy) }, bounds, radius)
    if (stands(moved) && canStep(next, moved, colliders, radius) && !wallStops(next, moved, walls, radius)) next = moved
  }
  // Against a slanted wall neither axis gets anywhere: slide along the wall instead.
  if (walls.length && next.x === position.x && next.y === position.y && (dx || dy)) {
    const wall = nearestWall(position, walls)?.wall
    if (wall) {
      const tx = wall.x2 - wall.x1
      const ty = wall.y2 - wall.y1
      const len = Math.hypot(tx, ty) || 1
      const along = (dx * tx + dy * ty) / len
      const moved = clampTo({ x: position.x + (tx / len) * along, y: position.y + (ty / len) * along }, bounds, radius)
      if (stands(moved) && canStep(position, moved, colliders, radius) && !wallStops(position, moved, walls, radius)) next = moved
    }
  }
  return next
}

// A spot on the floor to start from: in front of the highlighted location (the bottom of the 2D
// map first), looking at it; with nothing highlighted, the front of the room looking in.
// `floorIds` are the floors to start on when nothing is highlighted (the ground when there are none).
export function walkStartFor(scene, highlightZoneIds = [], floorIds = []) {
  const picked = scene.boxes.find(box => highlightZoneIds.includes(box.zoneId))
  if (picked?.kind === 'storey' && Math.abs(picked.z - (mainRoom(scene)?.z ?? 0)) > LANDING_CM) return walkStartFor(scene, [], [picked.zoneId]) // on it, not in front of it
  const surfaces = walkSurfaces(scene)
  const floor = scene.boxes.filter(box => floorIds.includes(box.zoneId)).sort((a, b) => area(b.footprint) - area(a.footprint))[0]
  const target = scene.boxes.find(box => highlightZoneIds.includes(box.zoneId))
  // Beside stairs or an elevator you stand on the floor that is shown.
  const passes = floor && (target?.kind === 'stairs' || target?.kind === 'elevator')
  const z = target && !passes ? floorHeightOf(scene, target.zoneId) : (floor?.z ?? mainRoom(scene)?.z ?? 0)
  const colliders = walkColliders(scene).filter(rect => beside(z, rect.z0, rect.z1))
  const upstairs = z !== (mainRoom(scene)?.z ?? 0)
  const standsOn = target && !passes ? storeyOf(scene, target.zoneId) : floor
  const bounds = upstairs && standsOn ? standsOn.footprint : roomBounds(scene)
  const framing = highlightZoneIds.length ? framingFor(scene, highlightZoneIds) : null
  // Free of every rack, including the one that holds the target, and inside where you may walk.
  // A target outside the room's outline widens the area, so it can still be reached.
  // With an outline, the start has to be on the room's floor (not in the notch of an L).
  const main = mainRoom(scene)
  const onFloor = (point) => {
    if (upstairs || scene.boxes.some(box => box.kind === 'stairs')) {
      const height = standingAt(surfaces, point, z)
      if (height == null || Math.abs(height - z) > 1) return false
    }
    if (upstairs) return true
    if (!main?.shape) return true
    const local = toLocal({ pos_x: main.x, pos_y: main.y, map_width: main.w, map_depth: main.d, rotation: main.rotation }, point)
    return pointInShape({ x: local.x + main.w / 2, y: local.y + main.d / 2 }, main.shape)
  }
  const free = (point, area) => !blocked(point, colliders, RADIUS_CM) && onFloor(point) && (!area || (point.x > area.x0 + RADIUS_CM && point.x < area.x1 - RADIUS_CM && point.y > area.y0 + RADIUS_CM && point.y < area.y1 - RADIUS_CM))

  if (framing) {
    const targets = scene.boxes.filter(b => highlightZoneIds.includes(b.zoneId))
    const reach = Math.max(...targets.map(b => Math.max(b.footprint.x1 - b.footprint.x0, b.footprint.y1 - b.footprint.y0)), 0) / 2
    // Round the target, the front first, at a distance that grows until a free spot turns up.
    const span = START_DISTANCE_CM + reach + 600
    const t = framing.target
    const inRoom = !bounds || (t.x > bounds.x0 && t.x < bounds.x1 && t.y > bounds.y0 && t.y < bounds.y1)
    // The next floor at this height will do as well as its own.
    const level = upstairs && standsOn ? unionOf(scene.boxes.filter(box => box.kind === 'storey' && Math.abs(box.z - z) <= 1).map(box => box.footprint)) : bounds
    const area = inRoom ? level : roomBounds(scene, [{ x: t.x - span, y: t.y - span }, { x: t.x + span, y: t.y + span }])
    for (let distance = START_DISTANCE_CM + reach; distance <= span; distance += 100) {
      for (let i = 0; i < 8; i += 1) {
        const angle = (i * Math.PI) / 4
        const point = { x: framing.target.x + Math.sin(angle) * distance, y: framing.target.y + Math.cos(angle) * distance }
        if (free(point, area)) return aimAt({ ...point, z }, framing.target)
      }
    }
  }
  if (bounds) {
    const middle = { x: (bounds.x0 + bounds.x1) / 2, y: bounds.y1 - 120 }
    if (upstairs) {
      // The front of a floor can be open or taken: the first free spot, from the front backwards.
      for (let y = bounds.y1 - 60; y > bounds.y0; y -= 60) {
        for (let off = 0; middle.x + off < bounds.x1; off += 60) {
          const spot = [middle.x + off, middle.x - off].map(x => ({ x, y })).find(point => free(point, bounds))
          if (spot) return { ...spot, z, yaw: 0, pitch: 0 }
        }
      }
    }
    const point = free(middle, bounds) ? middle : { x: bounds.x0 + 120, y: bounds.y1 - 120 }
    return { x: point.x, y: point.y, z: upstairs ? 0 : z, yaw: 0, pitch: 0 }
  }
  return { x: 0, y: 0, z: 0, yaw: 0, pitch: 0 }
}

function aimAt(from, target) {
  const dx = target.x - from.x
  const dy = target.y - from.y
  const yaw = Math.atan2(-dx, -dy)
  const flat = Math.max(Math.hypot(dx, dy), 1)
  const pitch = Math.max(-MAX_PITCH, Math.min(MAX_PITCH, Math.atan2(target.z - EYE_HEIGHT_CM - from.z, flat)))
  return { x: from.x, y: from.y, z: from.z, yaw, pitch }
}

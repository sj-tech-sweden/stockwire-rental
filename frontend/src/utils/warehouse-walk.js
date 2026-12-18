// The maths of walking through the 3D warehouse: where to start, and how far a step gets before
// it meets a rack, a stage or a wall. Pure, in the scene's centimetres (x, y on the floor).
// The angle `yaw` is the camera's own: 0 looks towards smaller y (the top of the 2D map), and a
// positive yaw turns to the left, as in three.js.
import { framingFor } from './warehouse-scene'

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
    .map(box => ({ zoneId: box.zoneId, ...box.footprint }))
}

// Where you may walk: inside the room if there is one, otherwise round the whole layout.
// `include` is a point (or points) that must be reachable even when it lies outside the room, such
// as a rack placed outside the main room's outline.
export function walkBounds(scene, include = []) {
  let bounds = null
  const rooms = scene.boxes.filter(box => box.kind === 'floor')
  if (rooms.length) {
    const room = rooms.reduce((a, b) => ((b.footprint.x1 - b.footprint.x0) * (b.footprint.y1 - b.footprint.y0) > (a.footprint.x1 - a.footprint.x0) * (a.footprint.y1 - a.footprint.y0) ? b : a))
    bounds = { x0: room.footprint.x0, y0: room.footprint.y0, x1: room.footprint.x1, y1: room.footprint.y1 }
  } else if (scene.bounds) {
    const pad = 150
    bounds = { x0: scene.bounds.min.x - pad, y0: scene.bounds.min.y - pad, x1: scene.bounds.max.x + pad, y1: scene.bounds.max.y + pad }
  }
  if (!bounds) return null
  for (const point of [].concat(include)) {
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
export function walkStep(position, { forward = 0, right = 0 }, yaw, colliders, bounds, radius = RADIUS_CM) {
  const f = forwardOf(yaw)
  const r = rightOf(yaw)
  const dx = f.x * forward + r.x * right
  const dy = f.y * forward + r.y * right
  let next = { ...position }
  // One axis at a time, each from where the other left off.
  for (const axis of ['x', 'y']) {
    const moved = clampTo({ ...next, [axis]: next[axis] + (axis === 'x' ? dx : dy) }, bounds, radius)
    if (canStep(next, moved, colliders, radius)) next = moved
  }
  return next
}

// A spot on the floor to start from: in front of the highlighted location (the bottom of the 2D
// map first), looking at it; with nothing highlighted, the front of the room looking in.
export function walkStartFor(scene, highlightZoneIds = []) {
  const colliders = walkColliders(scene)
  const bounds = walkBounds(scene)
  const framing = highlightZoneIds.length ? framingFor(scene, highlightZoneIds) : null
  // Free of every rack, including the one that holds the target, and inside where you may walk.
  // A target outside the room's outline widens the area, so it can still be reached.
  const free = (point, area) => !blocked(point, colliders, RADIUS_CM) && (!area || (point.x > area.x0 + RADIUS_CM && point.x < area.x1 - RADIUS_CM && point.y > area.y0 + RADIUS_CM && point.y < area.y1 - RADIUS_CM))

  if (framing) {
    const targets = scene.boxes.filter(b => highlightZoneIds.includes(b.zoneId))
    const reach = Math.max(...targets.map(b => Math.max(b.footprint.x1 - b.footprint.x0, b.footprint.y1 - b.footprint.y0)), 0) / 2
    // Round the target, the front first, at a distance that grows until a free spot turns up.
    const span = START_DISTANCE_CM + reach + 600
    const t = framing.target
    const inRoom = !bounds || (t.x > bounds.x0 && t.x < bounds.x1 && t.y > bounds.y0 && t.y < bounds.y1)
    const area = inRoom ? bounds : walkBounds(scene, [{ x: t.x - span, y: t.y - span }, { x: t.x + span, y: t.y + span }])
    for (let distance = START_DISTANCE_CM + reach; distance <= span; distance += 100) {
      for (let i = 0; i < 8; i += 1) {
        const angle = (i * Math.PI) / 4
        const point = { x: framing.target.x + Math.sin(angle) * distance, y: framing.target.y + Math.cos(angle) * distance }
        if (free(point, area)) return aimAt(point, framing.target)
      }
    }
  }
  if (bounds) {
    const middle = { x: (bounds.x0 + bounds.x1) / 2, y: bounds.y1 - 120 }
    const point = free(middle, bounds) ? middle : { x: bounds.x0 + 120, y: bounds.y1 - 120 }
    return { x: point.x, y: point.y, yaw: 0, pitch: 0 }
  }
  return { x: 0, y: 0, yaw: 0, pitch: 0 }
}

function aimAt(from, target) {
  const dx = target.x - from.x
  const dy = target.y - from.y
  const yaw = Math.atan2(-dx, -dy)
  const flat = Math.max(Math.hypot(dx, dy), 1)
  const pitch = Math.max(-MAX_PITCH, Math.min(MAX_PITCH, Math.atan2(target.z - EYE_HEIGHT_CM, flat)))
  return { x: from.x, y: from.y, yaw, pitch }
}

// The distances shown while placing something: from each side of a rectangle on the floor plan to
// the nearest thing in front of it (another item or location) or the wall of what it stands in.
// Pure, in plan centimetres; rectangles are axis-aligned ({ x0, y0, x1, y1 }) as the scene's
// footprints are. The view only draws what this returns.
import { wallSegments } from './room-shape'

const EPS = 0.5
export const DIRECTIONS = ['left', 'right', 'back', 'front'] // -x, +x, -y (the back of the map), +y

const span = (rect, dir) => (dir === 'left' || dir === 'right' ? [rect.y0, rect.y1] : [rect.x0, rect.x1])
const edge = (rect, dir) => ({ left: rect.x0, right: rect.x1, back: rect.y0, front: rect.y1 })[dir]
const facing = (rect, dir) => ({ left: rect.x1, right: rect.x0, back: rect.y1, front: rect.y0 })[dir]
const sign = dir => (dir === 'left' || dir === 'back' ? -1 : 1)

// Where a ray from (x, y) along a plan axis first meets a wall segment, as a distance.
function rayToWalls(x, y, dir, walls) {
  const horizontal = dir === 'left' || dir === 'right'
  const s = sign(dir)
  let best = null
  for (const w of walls) {
    const [a, b, c, d] = horizontal ? [w.x1, w.y1, w.x2, w.y2] : [w.y1, w.x1, w.y2, w.x2] // a along the ray, b across it
    const along = horizontal ? x : y
    const across = horizontal ? y : x
    if ((b > across) === (d > across)) continue // the segment does not reach the ray's line
    const t = (across - b) / (d - b)
    const hit = a + t * (c - a)
    const distance = (hit - along) * s
    if (distance >= -EPS && (best == null || distance < best)) best = Math.max(distance, 0)
  }
  return best
}

// The walls of a container as plan segments: a rectangle's four sides, or the edges of a shaped
// room turned into the plan. `container` is { rect } or { shape, x, y, w, d, rotation }.
export function containerWalls(container) {
  if (!container) return []
  if (container.shape) {
    const a = ((container.rotation || 0) * Math.PI) / 180
    const cx = container.x + container.w / 2
    const cy = container.y + container.d / 2
    const plan = (px, py) => {
      const dx = px - container.w / 2
      const dy = py - container.d / 2
      return [cx + dx * Math.cos(a) - dy * Math.sin(a), cy + dx * Math.sin(a) + dy * Math.cos(a)]
    }
    return wallSegments(container.shape).map((seg) => {
      const [x1, y1] = plan(seg.x1, seg.y1)
      const [x2, y2] = plan(seg.x2, seg.y2)
      return { x1, y1, x2, y2 }
    })
  }
  const r = container.rect
  return [
    { x1: r.x0, y1: r.y0, x2: r.x1, y2: r.y0 }, { x1: r.x1, y1: r.y0, x2: r.x1, y2: r.y1 },
    { x1: r.x1, y1: r.y1, x2: r.x0, y2: r.y1 }, { x1: r.x0, y1: r.y1, x2: r.x0, y2: r.y0 },
  ]
}

// For each side of `rect`: the gap to the nearest of `obstacles` ({ x0, y0, x1, y1, label }) that
// is in front of it, or to a wall of `container`, whichever is closer. A side with nothing in front
// has no entry. Each entry is { dir, gap, from, to, label, wall } with the line to draw.
export function measureRect(rect, obstacles = [], container = null) {
  const walls = containerWalls(container)
  const out = []
  for (const dir of DIRECTIONS) {
    const [s0, s1] = span(rect, dir)
    const horizontal = dir === 'left' || dir === 'right'
    let best = null
    for (const o of obstacles) {
      const [o0, o1] = span(o, dir)
      if (!(o0 < s1 - EPS && o1 > s0 + EPS)) continue // not side by side with it
      const gap = (facing(o, dir) - edge(rect, dir)) * sign(dir)
      if (gap < -EPS) continue
      if (!best || gap < best.gap) best = { gap: Math.max(gap, 0), label: o.label || '', wall: false, mid: (Math.max(o0, s0) + Math.min(o1, s1)) / 2 }
    }
    if (walls.length) {
      const mid = (s0 + s1) / 2
      const along = edge(rect, dir)
      const gap = rayToWalls(horizontal ? along : mid, horizontal ? mid : along, dir, walls)
      if (gap != null && (!best || gap < best.gap)) best = { gap, label: '', wall: true, mid }
    }
    if (!best) continue
    const e = edge(rect, dir)
    const far = e + sign(dir) * best.gap
    out.push({
      dir, gap: Math.round(best.gap), label: best.label, wall: best.wall,
      from: horizontal ? { x: e, y: best.mid } : { x: best.mid, y: e },
      to: horizontal ? { x: far, y: best.mid } : { x: best.mid, y: far },
    })
  }
  return out
}

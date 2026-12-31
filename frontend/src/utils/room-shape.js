// Rooms that are not rectangles, without any WebGL or Vue. A zone with a `map_shape` is an outline
// (and holes) given in cm from the top-left corner of its box, and the box (pos_x, pos_y, map_width,
// map_depth) is always the bounding box of the outline, so everything that works on boxes keeps
// working. The room is turned about the centre of its box like any other zone.
//
// Editing happens on points in "centred local" coordinates: unturned, with the origin at the centre
// of the box. A change of the outline gives back a layout patch with the box fitted round it again.

const n = value => (Number.isFinite(Number(value)) ? Number(value) : 0)
const rad = degrees => (degrees * Math.PI) / 180

export const MAX_POINTS = 200
export const MAX_HOLES = 20
export const MIN_EDGE_CM = 5
export const MAX_COORD_CM = 1_000_000

// --- Reading a shape -------------------------------------------------------------------------

const validRing = ring => Array.isArray(ring) && ring.length >= 3 && ring.length <= MAX_POINTS
  && ring.every(p => Array.isArray(p) && p.length === 2 && Number.isFinite(Number(p[0])) && Number.isFinite(Number(p[1])))
export const OPENING_KINDS = ['door', 'window', 'opening']
export const MAX_OPENINGS = 60
const OPENING_DEFAULTS = {
  door: { width: 90, height: 210, sill: 0 },
  window: { width: 120, height: 120, sill: 90 },
  opening: { width: 200, height: 250, sill: 0 },
}
export const openingDefaults = kind => ({ kind: OPENING_KINDS.includes(kind) ? kind : 'door', ...OPENING_DEFAULTS[kind] || OPENING_DEFAULTS.door })
// A door, window or opening in a wall: its middle (x, y) in cm from the box corner, on the wall;
// the wall it belongs to is whichever is nearest, so it follows the room when corners are edited.
const cleanOpenings = list => (Array.isArray(list) ? list : []).filter(o => o && Number.isFinite(Number(o.x)) && Number.isFinite(Number(o.y)) && Number(o.width) > 0)
  .slice(0, MAX_OPENINGS)
  .map(o => ({ kind: OPENING_KINDS.includes(o.kind) ? o.kind : 'door', x: Number(o.x), y: Number(o.y), width: Number(o.width), height: Math.max(Number(o.height) || 210, 1), sill: Math.max(Number(o.sill) || 0, 0) }))
const cleanRing = ring => ring.map(p => [Number(p[0]), Number(p[1])])

// The shape of a zone as { outline, holes } (cm from the box corner), or null for a rectangle or
// something that cannot be drawn.
export function shapeOfZone(zone) {
  const shape = zone?.map_shape
  if (!shape || !validRing(shape.outline)) return null
  return {
    outline: cleanRing(shape.outline),
    holes: (Array.isArray(shape.holes) ? shape.holes : []).filter(validRing).slice(0, MAX_HOLES).map(cleanRing),
    openings: cleanOpenings(shape.openings),
  }
}

// A saved shape as one comparable string: a shape with no openings and one that never had the
// field are the same.
export const shapeKey = shape => JSON.stringify(shape ? { outline: shape.outline, holes: shape.holes || [], openings: shape.openings || [] } : null)

export const rectangleRing = (w, d) => [[0, 0], [w, 0], [w, d], [0, d]]

// The outline and holes in centred local coordinates; a rectangle when the zone has no shape.
export function centredShape(zone) {
  const w = n(zone.map_width)
  const d = n(zone.map_depth)
  const shape = shapeOfZone(zone) || { outline: rectangleRing(w, d), holes: [], openings: [] }
  const shift = ring => ring.map(([x, y]) => [x - w / 2, y - d / 2])
  return { outline: shift(shape.outline), holes: shape.holes.map(shift), openings: shape.openings.map(o => ({ ...o, x: o.x - w / 2, y: o.y - d / 2 })) }
}

// --- Frames ----------------------------------------------------------------------------------

export const centreOfZone = zone => ({ x: n(zone.pos_x) + n(zone.map_width) / 2, y: n(zone.pos_y) + n(zone.map_depth) / 2 })

// A point of the plan in the zone's centred local frame, and back.
export function toLocal(zone, point) {
  const c = centreOfZone(zone)
  const a = rad(n(zone.rotation))
  const dx = point.x - c.x
  const dy = point.y - c.y
  return { x: dx * Math.cos(a) + dy * Math.sin(a), y: -dx * Math.sin(a) + dy * Math.cos(a) }
}
export function toPlan(zone, local) {
  const c = centreOfZone(zone)
  const a = rad(n(zone.rotation))
  return { x: c.x + local.x * Math.cos(a) - local.y * Math.sin(a), y: c.y + local.x * Math.sin(a) + local.y * Math.cos(a) }
}

// --- Geometry --------------------------------------------------------------------------------

export function ringArea(ring) {
  let sum = 0
  for (let i = 0; i < ring.length; i += 1) {
    const [x1, y1] = ring[i]
    const [x2, y2] = ring[(i + 1) % ring.length]
    sum += x1 * y2 - x2 * y1
  }
  return Math.abs(sum) / 2
}

export function pointInRing(point, ring) {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const [xi, yi] = ring[i]
    const [xj, yj] = ring[j]
    if ((yi > point.y) !== (yj > point.y) && point.x < ((xj - xi) * (point.y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}
// Inside the outline and not in a hole; both in the same frame.
export const pointInShape = (point, shape) => pointInRing(point, shape.outline) && !shape.holes.some(hole => pointInRing(point, hole))

// A point well inside a shape: the middle of the widest piece on a line across it. The middle of the box
// can be outside, in the bend of an L or a U.
export function pointInside(shape) {
  const ys = [...new Set(shape.outline.map(p => p[1]))].sort((a, b) => a - b)
  const rings = [shape.outline, ...(shape.holes || [])]
  let best = null
  for (let i = 1; i < ys.length; i += 1) {
    const y = (ys[i - 1] + ys[i]) / 2
    const xs = rings.flatMap(ring => ring.flatMap(([x1, y1], j) => {
      const [x2, y2] = ring[(j + 1) % ring.length]
      return (y1 > y) !== (y2 > y) ? [x1 + ((x2 - x1) * (y - y1)) / (y2 - y1)] : []
    })).sort((a, b) => a - b)
    for (let k = 1; k < xs.length; k += 2) {
      const room = Math.min(xs[k] - xs[k - 1], ys[i] - ys[i - 1])
      if (!best || room > best.room) best = { x: (xs[k - 1] + xs[k]) / 2, y, room }
    }
  }
  return best && { x: best.x, y: best.y }
}

function segmentsCross(a, b, c, d) {
  const cross = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
  const d1 = cross(c, d, a)
  const d2 = cross(c, d, b)
  const d3 = cross(a, b, c)
  const d4 = cross(a, b, d)
  return ((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))
}
// Edges that cross each other (neighbours that only share a corner do not count).
export function ringCrosses(ring) {
  const count = ring.length
  for (let i = 0; i < count; i += 1) {
    for (let j = i + 1; j < count; j += 1) {
      if (j === i + 1 || (i === 0 && j === count - 1)) continue
      if (segmentsCross(ring[i], ring[(i + 1) % count], ring[j], ring[(j + 1) % count])) return true
    }
  }
  return false
}
const ringsCross = (a, b) => a.some((p, i) => b.some((q, j) => segmentsCross(p, a[(i + 1) % a.length], q, b[(j + 1) % b.length])))

// What is wrong with a shape: edges that cross, a hole not inside the outline, holes that touch each other.
export function shapeProblems(shape) {
  const out = []
  if (!shape) return out
  // What the server takes: up to MAX_POINTS corners per ring, and coordinates within a kilometre-scale limit.
  const rings = [shape.outline, ...shape.holes]
  if (rings.some(ring => ring.length > MAX_POINTS) || shape.holes.length > MAX_HOLES) out.push('too_many')
  if (rings.some(ring => ring.some(p => Math.abs(p[0]) > MAX_COORD_CM || Math.abs(p[1]) > MAX_COORD_CM))) out.push('range')
  if (ringArea(shape.outline) < 1) out.push('flat')
  if (ringCrosses(shape.outline)) out.push('crossing')
  shape.holes.forEach((hole) => {
    if (ringCrosses(hole)) out.push('hole_crossing')
    else if (!hole.every(([x, y]) => pointInRing({ x, y }, shape.outline)) || ringsCross(hole, shape.outline)) out.push('hole_outside')
  })
  for (let i = 0; i < shape.holes.length; i += 1) {
    for (let j = i + 1; j < shape.holes.length; j += 1) {
      if (ringsCross(shape.holes[i], shape.holes[j])) out.push('holes_overlap')
    }
  }
  return [...new Set(out)]
}

// --- Editing ---------------------------------------------------------------------------------

const round = value => Math.round(value)

// The layout patch for an outline and holes in centred local coordinates of `zone`: the box is
// fitted round the outline, the zone keeps standing where it was on the plan, the points become
// relative to the new corner.
export function shapePatch(zone, outline, holes = [], openings = []) {
  openings = snapOpenings(openings, outline, holes)
  const xs = outline.map(p => p[0])
  const ys = outline.map(p => p[1])
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)
  const minY = Math.min(...ys)
  const maxY = Math.max(...ys)
  const width = Math.max(round(maxX - minX), 1)
  const depth = Math.max(round(maxY - minY), 1)
  const centre = toPlan(zone, { x: (minX + maxX) / 2, y: (minY + maxY) / 2 })
  const posX = round(centre.x - width / 2)
  const posY = round(centre.y - depth / 2)
  const relative = ring => ring.map(([x, y]) => [round(x - minX), round(y - minY)])
  // Rounding the corner can leave the outline one centimetre off the box: keep it inside.
  const shape = { outline: relative(outline).map(([x, y]) => [Math.min(x, width), Math.min(y, depth)]), holes: holes.map(relative), openings: openings.map(o => ({ ...o, x: round(o.x - minX), y: round(o.y - minY) })) }
  return { pos_x: posX, pos_y: posY, map_width: width, map_depth: depth, map_shape: shape }
}

// The rings of a zone by key: 'o' is the outline, 'h0', 'h1'… the holes.
export function ringsOf(shape) {
  return [['o', shape.outline], ...shape.holes.map((hole, i) => [`h${i}`, hole])]
}
const withRing = (shape, key, ring) => (key === 'o'
  ? { ...shape, outline: ring }
  : { ...shape, holes: shape.holes.map((hole, i) => (`h${i}` === key ? ring : hole)) })
const ringOf = (shape, key) => (key === 'o' ? shape.outline : shape.holes[Number(key.slice(1))])

// Handles on the points of a zone's shape (plan coordinates): a 'vertex' on each point and a
// 'midpoint' on each edge, which adds a point when dragged.
export function vertexHandles(zone) {
  const shape = centredShape(zone)
  const z = n(zone.pos_z)
  const out = []
  for (const [key, ring] of ringsOf(shape)) {
    ring.forEach((p, i) => {
      out.push({ id: `v:${key}:${i}`, kind: 'vertex', ...toPlan(zone, { x: p[0], y: p[1] }), z })
      const q = ring[(i + 1) % ring.length]
      out.push({ id: `m:${key}:${i}`, kind: 'midpoint', ...toPlan(zone, { x: (p[0] + q[0]) / 2, y: (p[1] + q[1]) / 2 }), z })
    })
  }
  return out
}

export const parseHandle = (id) => {
  const match = /^([vm]):(o|h\d+):(\d+)$/.exec(String(id))
  return match ? { type: match[1], key: match[2], index: Number(match[3]) } : null
}

// Moves a point of the shape to a place on the plan (snapped by the caller). A midpoint handle
// first makes a new point after `index`.
export function dragVertex(zone, handle, planPoint) {
  const shape = centredShape(zone)
  const ring = ringOf(shape, handle.key)
  if (!ring) return null
  const p = toLocal(zone, planPoint)
  let next
  if (handle.type === 'm') {
    next = [...ring.slice(0, handle.index + 1), [p.x, p.y], ...ring.slice(handle.index + 1)]
    if (next.length > MAX_POINTS) return null
  } else {
    next = ring.map((point, i) => (i === handle.index ? [p.x, p.y] : point))
  }
  const changed = withRing(shape, handle.key, next)
  return shapePatch(zone, changed.outline, changed.holes, changed.openings)
}

// Takes a point out of a ring (a ring keeps at least three).
export function removeVertex(zone, key, index) {
  const shape = centredShape(zone)
  const ring = ringOf(shape, key)
  if (!ring || ring.length <= 3) return null
  const changed = withRing(shape, key, ring.filter((_, i) => i !== index))
  return shapePatch(zone, changed.outline, changed.holes, changed.openings)
}

// A rectangular hole (an eighth of the smaller side each way) in the open spot nearest the middle
// of the box, or null when there is no room for one.
export function addHole(zone) {
  const shape = centredShape(zone)
  if (shape.holes.length >= MAX_HOLES) return null
  const w = n(zone.map_width)
  const d = n(zone.map_depth)
  const half = Math.max(Math.min(w, d) / 8, MIN_EDGE_CM)
  const step = Math.max(half / 2, 1)
  let best = null
  for (let x = -w / 2 + half; x <= w / 2 - half; x += step) {
    for (let y = -d / 2 + half; y <= d / 2 - half; y += step) {
      const hole = [[x - half, y - half], [x + half, y - half], [x + half, y + half], [x - half, y + half]]
      const candidate = { outline: shape.outline, holes: [...shape.holes, hole] }
      if (shapeProblems(candidate).length) continue
      const distance = Math.hypot(x, y)
      if (!best || distance < best.distance) best = { hole, distance }
    }
  }
  return best ? shapePatch(zone, shape.outline, [...shape.holes, best.hole], shape.openings) : null
}

export function removeHole(zone, key) {
  const shape = centredShape(zone)
  const index = Number(String(key).slice(1))
  if (!(index >= 0) || index >= shape.holes.length) return null
  return shapePatch(zone, shape.outline, shape.holes.filter((_, i) => i !== index), shape.openings)
}

// Turns a rectangle into a shape that can be edited (the same four corners), or a shape back into
// its rectangle (the bounding box).
export const startShape = zone => shapePatch(zone, centredShape(zone).outline, [])
export const clearShape = () => ({ map_shape: null })

// A shape for a room drawn by clicking points on the plan (the plan's own coordinates, unturned).
export function shapeFromPlan(points) {
  const zone = { pos_x: 0, pos_y: 0, map_width: 0, map_depth: 0, rotation: 0 }
  return shapePatch(zone, points.map(p => [p.x, p.y]), [])
}

// The same shape stretched to a new box size (a room resized by its numbers).
export function scaleShape(shape, fromW, fromD, toW, toD) {
  const fx = fromW > 0 ? toW / fromW : 1
  const fy = fromD > 0 ? toD / fromD : 1
  const scale = ring => ring.map(([x, y]) => [round(x * fx), round(y * fy)])
  return { outline: scale(shape.outline), holes: shape.holes.map(scale), openings: (shape.openings || []).map(o => ({ ...o, x: round(o.x * fx), y: round(o.y * fy) })) }
}

// --- Using a shape ---------------------------------------------------------------------------

// Is this plan rectangle (axis-aligned: x0 y0 x1 y1) inside the room? Its corners must be.
export function rectInZone(zone, rect, slack = 0) {
  const shape = shapeOfZone(zone)
  if (!shape) return true
  const w = n(zone.map_width)
  const d = n(zone.map_depth)
  const centred = { outline: shape.outline.map(([x, y]) => [x - w / 2, y - d / 2]), holes: shape.holes.map(h => h.map(([x, y]) => [x - w / 2, y - d / 2])) }
  const corners = [[rect.x0, rect.y0], [rect.x1, rect.y0], [rect.x1, rect.y1], [rect.x0, rect.y1]]
  return corners.every(([x, y]) => {
    const p = toLocal(zone, { x, y })
    if (pointInShape(p, centred)) return true
    // A corner on the wall itself is fine: allow `slack` cm.
    return slack > 0 && [[slack, 0], [-slack, 0], [0, slack], [0, -slack]].some(([dx, dy]) => pointInShape({ x: p.x + dx, y: p.y + dy }, centred))
  })
}

// The walls of a shape as segments in the zone's frame (from the box corner): { x1, y1, x2, y2, length, angle }.
export function wallSegments(shape) {
  const out = []
  for (const [, ring] of ringsOf(shape)) {
    ring.forEach(([x1, y1], i) => {
      const [x2, y2] = ring[(i + 1) % ring.length]
      out.push({ x1, y1, x2, y2, length: Math.hypot(x2 - x1, y2 - y1), angle: (Math.atan2(y2 - y1, x2 - x1) * 180) / Math.PI })
    })
  }
  return out.filter(segment => segment.length > 0)
}

// --- Doors, windows and openings --------------------------------------------------------------

// After the walls moved (a corner dragged, one added or removed), each opening goes to the nearest
// point of the walls as they are now, so it stays on its wall instead of being left in mid-air.
function snapOpenings(openings, outline, holes) {
  if (!openings.length) return openings
  const segments = wallSegments({ outline, holes })
  if (!segments.length) return openings
  return openings.map((o) => {
    const hit = nearestWall(segments, { x: o.x, y: o.y })
    return hit ? { ...o, x: hit.x, y: hit.y, width: Math.max(1, Math.min(o.width, Math.round(hit.length))) } : o
  })
}

// The point of a wall nearest to `point` (both from the box corner): { x, y, distance, t, length, index },
// where t is the distance along that wall from its start.
function nearestWall(segments, point) {
  let best = null
  segments.forEach((seg, index) => {
    const dx = seg.x2 - seg.x1
    const dy = seg.y2 - seg.y1
    const t = Math.min(Math.max(((point.x - seg.x1) * dx + (point.y - seg.y1) * dy) / (seg.length * seg.length), 0), 1) * seg.length
    const x = seg.x1 + (dx / seg.length) * t
    const y = seg.y1 + (dy / seg.length) * t
    const distance = Math.hypot(point.x - x, point.y - y)
    if (!best || distance < best.distance) best = { x, y, distance, t, length: seg.length, index }
  })
  return best
}

// Cm from the box corner of a point on the plan, for a zone.
const toBoxLocal = (zone, planPoint) => {
  const p = toLocal(zone, planPoint)
  return { x: p.x + n(zone.map_width) / 2, y: p.y + n(zone.map_depth) / 2 }
}
export const WALL_REACH_CM = 60 // a click this near a wall counts as on it
// The shape of a zone for the opening tools: its own, or its four corners.
const shapeForOpenings = zone => shapeOfZone(zone) || { outline: rectangleRing(n(zone.map_width), n(zone.map_depth)), holes: [], openings: [] }

// Puts a door, window or opening on the wall nearest to a place on the plan. Returns a layout
// patch (a rectangular room becomes a four-cornered shape), or null when no wall is near enough.
export function addOpening(zone, planPoint, kind = 'door') {
  const shape = shapeForOpenings(zone)
  if (shape.openings.length >= MAX_OPENINGS) return null
  const hit = nearestWall(wallSegments(shape), toBoxLocal(zone, planPoint))
  if (!hit || hit.distance > WALL_REACH_CM) return null
  const opening = { ...openingDefaults(kind), x: round(hit.x), y: round(hit.y) }
  opening.width = Math.max(1, Math.min(opening.width, round(hit.length)))
  return { map_shape: { ...shape, openings: [...shape.openings, opening] } }
}

// Slides an opening along the walls to the wall nearest a plan point (while dragging, any distance).
export function moveOpening(zone, index, planPoint) {
  const shape = shapeForOpenings(zone)
  if (!shape.openings[index]) return null
  const hit = nearestWall(wallSegments(shape), toBoxLocal(zone, planPoint))
  if (!hit) return null
  const openings = shape.openings.map((o, i) => (i === index ? { ...o, x: round(hit.x), y: round(hit.y) } : o))
  return { map_shape: { ...shape, openings } }
}

export function updateOpening(zone, index, change) {
  const shape = shapeForOpenings(zone)
  if (!shape.openings[index]) return null
  const openings = shape.openings.map((o, i) => (i === index ? { ...o, ...change } : o))
  return { map_shape: { ...shape, openings } }
}

export function removeOpening(zone, index) {
  const shape = shapeForOpenings(zone)
  if (!shape.openings[index]) return null
  return { map_shape: { ...shape, openings: shape.openings.filter((_, i) => i !== index) } }
}

// A small handle on the middle of each opening, to drag it along the wall (plan coordinates).
export function openingHandles(zone) {
  const shape = shapeOfZone(zone)
  if (!shape) return []
  const z = n(zone.pos_z)
  return shape.openings.map((o, i) => ({
    id: `d:${i}`, kind: 'opening', ...toPlan(zone, { x: o.x - n(zone.map_width) / 2, y: o.y - n(zone.map_depth) / 2 }), z: z + Math.min(o.sill + o.height / 2, 120),
  }))
}
export const parseOpeningHandle = id => {
  const match = /^d:(\d+)$/.exec(String(id))
  return match ? Number(match[1]) : null
}

// The walls of a shape, cut where an opening is: pieces { x1, y1, x2, y2, length, angle, z0, z1 }
// that stand from z0 to z1 (a full wall is one piece from 0 to `height`). An opening leaves the
// wall above it (and below it, for a window); an opening that is no longer by a wall is ignored.
export function wallPieces(shape, height) {
  const segments = wallSegments(shape)
  const perWall = segments.map(() => [])
  for (const o of shape.openings || []) {
    const hit = nearestWall(segments, { x: o.x, y: o.y })
    if (!hit || hit.distance > WALL_REACH_CM) continue
    const width = Math.min(o.width, hit.length)
    const from = Math.min(Math.max(hit.t - width / 2, 0), hit.length - width)
    perWall[hit.index].push({ from, to: from + width, z0: Math.min(o.sill, height), z1: Math.min(o.sill + o.height, height) })
  }
  const out = []
  segments.forEach((seg, i) => {
    const part = (a, b, z0, z1) => {
      if (b - a < 0.5 || z1 - z0 < 0.5) return
      const ux = (seg.x2 - seg.x1) / seg.length
      const uy = (seg.y2 - seg.y1) / seg.length
      out.push({ x1: seg.x1 + ux * a, y1: seg.y1 + uy * a, x2: seg.x1 + ux * b, y2: seg.y1 + uy * b, length: b - a, angle: seg.angle, z0, z1 })
    }
    let cursor = 0
    for (const gap of perWall[i].sort((p, q) => p.from - q.from)) {
      const from = Math.max(gap.from, cursor) // overlapping openings share the wall between them
      part(cursor, from, 0, height)
      if (gap.to > from) {
        part(from, gap.to, 0, gap.z0) // under a window
        part(from, gap.to, gap.z1, height) // over a door or window
      }
      cursor = Math.max(cursor, gap.to)
    }
    part(cursor, seg.length, 0, height)
  })
  return out
}

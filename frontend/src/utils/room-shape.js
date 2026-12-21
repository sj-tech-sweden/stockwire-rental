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

// --- Reading a shape -------------------------------------------------------------------------

const validRing = ring => Array.isArray(ring) && ring.length >= 3 && ring.length <= MAX_POINTS
  && ring.every(p => Array.isArray(p) && p.length === 2 && Number.isFinite(Number(p[0])) && Number.isFinite(Number(p[1])))
const cleanRing = ring => ring.map(p => [Number(p[0]), Number(p[1])])

// The shape of a zone as { outline, holes } (cm from the box corner), or null for a rectangle or
// something that cannot be drawn.
export function shapeOfZone(zone) {
  const shape = zone?.map_shape
  if (!shape || !validRing(shape.outline)) return null
  return {
    outline: cleanRing(shape.outline),
    holes: (Array.isArray(shape.holes) ? shape.holes : []).filter(validRing).slice(0, MAX_HOLES).map(cleanRing),
  }
}

export const rectangleRing = (w, d) => [[0, 0], [w, 0], [w, d], [0, d]]

// The outline and holes in centred local coordinates; a rectangle when the zone has no shape.
export function centredShape(zone) {
  const w = n(zone.map_width)
  const d = n(zone.map_depth)
  const shape = shapeOfZone(zone) || { outline: rectangleRing(w, d), holes: [] }
  const shift = ring => ring.map(([x, y]) => [x - w / 2, y - d / 2])
  return { outline: shift(shape.outline), holes: shape.holes.map(shift) }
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
export function shapePatch(zone, outline, holes = []) {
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
  const shape = { outline: relative(outline).map(([x, y]) => [Math.min(x, width), Math.min(y, depth)]), holes: holes.map(relative) }
  return { pos_x: posX, pos_y: posY, map_width: width, map_depth: depth, map_shape: shape }
}

// The rings of a zone by key: 'o' is the outline, 'h0', 'h1'… the holes.
export function ringsOf(shape) {
  return [['o', shape.outline], ...shape.holes.map((hole, i) => [`h${i}`, hole])]
}
const withRing = (shape, key, ring) => (key === 'o'
  ? { outline: ring, holes: shape.holes }
  : { outline: shape.outline, holes: shape.holes.map((hole, i) => (`h${i}` === key ? ring : hole)) })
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
  return shapePatch(zone, changed.outline, changed.holes)
}

// Takes a point out of a ring (a ring keeps at least three).
export function removeVertex(zone, key, index) {
  const shape = centredShape(zone)
  const ring = ringOf(shape, key)
  if (!ring || ring.length <= 3) return null
  const changed = withRing(shape, key, ring.filter((_, i) => i !== index))
  return shapePatch(zone, changed.outline, changed.holes)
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
  return best ? shapePatch(zone, shape.outline, [...shape.holes, best.hole]) : null
}

export function removeHole(zone, key) {
  const shape = centredShape(zone)
  const index = Number(String(key).slice(1))
  if (!(index >= 0) || index >= shape.holes.length) return null
  return shapePatch(zone, shape.outline, shape.holes.filter((_, i) => i !== index))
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
  return { outline: scale(shape.outline), holes: shape.holes.map(scale) }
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

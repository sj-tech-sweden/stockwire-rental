// Reading a CAD drawing (ASCII DXF) for the layout editor: the lines, polylines, arcs and circles
// become paths, paths that close become candidate rooms. No Vue and no libraries. Not read:
// binary DXF, DWG, blocks (INSERT), splines and ellipses; the parser counts what it skipped.

const CIRCLE_SEGMENTS = 48
const ARC_STEP_DEG = 7.5

// Drawing units ($INSUNITS) as centimetres per unit.
export const UNIT_CM = { mm: 0.1, cm: 1, m: 100, inch: 2.54, feet: 30.48 }
const INSUNITS = { 1: 'inch', 2: 'feet', 4: 'mm', 5: 'cm', 6: 'm' }

const num = value => Number.parseFloat(value)

export function isBinaryDxf(text) {
  return /^AutoCAD Binary DXF/.test(text)
}

// Group code / value pairs.
function pairsOf(text) {
  const lines = text.split(/\r?\n/)
  const out = []
  for (let i = 0; i + 1 < lines.length; i += 2) out.push([Number.parseInt(lines[i].trim(), 10), lines[i + 1].trim()])
  return out
}

function arcPoints(cx, cy, r, startDeg, endDeg) {
  let sweep = endDeg - startDeg
  while (sweep <= 0) sweep += 360
  const steps = Math.max(2, Math.ceil(sweep / ARC_STEP_DEG))
  return Array.from({ length: steps + 1 }, (_, i) => {
    const a = ((startDeg + (sweep * i) / steps) * Math.PI) / 180
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)]
  })
}

// The points of the arc between two polyline vertices with a bulge (tan of a quarter of its angle).
function bulgePoints(p, q, bulge) {
  const theta = 4 * Math.atan(bulge)
  const chord = Math.hypot(q[0] - p[0], q[1] - p[1])
  if (!chord || !Number.isFinite(theta) || Math.abs(theta) < 1e-6) return []
  const radius = chord / (2 * Math.sin(Math.abs(theta) / 2))
  const mx = (p[0] + q[0]) / 2
  const my = (p[1] + q[1]) / 2
  const offset = Math.sqrt(Math.max(radius * radius - (chord / 2) ** 2, 0)) * (Math.abs(theta) > Math.PI ? -1 : 1) * Math.sign(theta)
  const cx = mx - (offset * (q[1] - p[1])) / chord
  const cy = my + (offset * (q[0] - p[0])) / chord
  const a0 = Math.atan2(p[1] - cy, p[0] - cx)
  const steps = Math.max(2, Math.ceil((Math.abs(theta) * 180) / Math.PI / ARC_STEP_DEG))
  const out = []
  for (let i = 1; i < steps; i += 1) {
    const a = a0 + (theta * i) / steps
    out.push([cx + radius * Math.cos(a), cy + radius * Math.sin(a)])
  }
  return out
}

function withBulges(vertices, closed) {
  const points = []
  vertices.forEach((v, i) => {
    points.push([v.x, v.y])
    const next = vertices[i + 1] || (closed ? vertices[0] : null)
    if (v.bulge && next) points.push(...bulgePoints([v.x, v.y], [next.x, next.y], v.bulge))
  })
  return points
}

// { units, paths: [{ layer, closed, points: [[x, y]] }], skipped } from DXF text.
export function parseDxf(text) {
  if (isBinaryDxf(text)) throw new Error('binary')
  const pairs = pairsOf(text)
  let units = null
  for (let i = 0; i < pairs.length - 1; i += 1) {
    if (pairs[i][0] === 9 && pairs[i][1] === '$INSUNITS') { units = INSUNITS[Number.parseInt(pairs[i + 1][1], 10)] || null; break }
  }
  const start = pairs.findIndex((pair, i) => pair[0] === 2 && pair[1] === 'ENTITIES' && pairs[i - 1]?.[1] === 'SECTION')
  if (start < 0) throw new Error('empty')
  const paths = []
  const skipped = {}
  let current = null // the entity being read
  let polyline = null // an old-style POLYLINE collecting its VERTEX entities
  const finish = () => {
    if (!current) return
    const e = current
    current = null
    const layer = e.layer || '0'
    if (e.type === 'LINE' && e.a && e.b) paths.push({ layer, closed: false, points: [e.a, e.b] })
    else if (e.type === 'LWPOLYLINE' && e.vertices.length >= 2) paths.push({ layer, closed: e.closed, points: withBulges(e.vertices, e.closed) })
    else if (e.type === 'ARC' && e.c && e.r > 0) paths.push({ layer, closed: false, points: arcPoints(e.c[0], e.c[1], e.r, e.start, e.end) })
    else if (e.type === 'CIRCLE' && e.c && e.r > 0) paths.push({ layer, closed: true, points: arcPoints(e.c[0], e.c[1], e.r, 0, 360).slice(0, CIRCLE_SEGMENTS) })
    else if (e.type === 'POLYLINE') polyline = { layer, closed: e.closed, vertices: [] }
    else if (e.type === 'VERTEX' && polyline) polyline.vertices.push(e.v)
    else if (e.type === 'SEQEND' && polyline) {
      if (polyline.vertices.length >= 2) paths.push({ layer: polyline.layer, closed: polyline.closed, points: withBulges(polyline.vertices, polyline.closed) })
      polyline = null
    } else if (!['LINE', 'LWPOLYLINE', 'ARC', 'CIRCLE', 'VERTEX', 'SEQEND', 'POLYLINE'].includes(e.type)) skipped[e.type] = (skipped[e.type] || 0) + 1
  }
  for (let i = start + 1; i < pairs.length; i += 1) {
    const [code, value] = pairs[i]
    if (code === 0) {
      finish()
      if (value === 'ENDSEC') break
      current = { type: value, vertices: [], closed: false, v: { x: 0, y: 0, bulge: 0 } }
      continue
    }
    if (!current) continue
    const e = current
    if (code === 8) e.layer = value
    else if (e.type === 'LINE') {
      if (code === 10) e.a = [num(value), 0]
      else if (code === 20 && e.a) e.a[1] = num(value)
      else if (code === 11) e.b = [num(value), 0]
      else if (code === 21 && e.b) e.b[1] = num(value)
    } else if (e.type === 'LWPOLYLINE') {
      if (code === 70) e.closed = (Number.parseInt(value, 10) & 1) === 1
      else if (code === 10) e.vertices.push({ x: num(value), y: 0, bulge: 0 })
      else if (code === 20 && e.vertices.length) e.vertices[e.vertices.length - 1].y = num(value)
      else if (code === 42 && e.vertices.length) e.vertices[e.vertices.length - 1].bulge = num(value)
    } else if (e.type === 'POLYLINE') {
      if (code === 70) e.closed = (Number.parseInt(value, 10) & 1) === 1
    } else if (e.type === 'VERTEX') {
      if (code === 10) e.v.x = num(value)
      else if (code === 20) e.v.y = num(value)
      else if (code === 42) e.v.bulge = num(value)
    } else if (e.type === 'ARC' || e.type === 'CIRCLE') {
      if (code === 10) e.c = [num(value), 0]
      else if (code === 20 && e.c) e.c[1] = num(value)
      else if (code === 40) e.r = num(value)
      else if (code === 50) e.start = num(value)
      else if (code === 51) e.end = num(value)
    }
  }
  finish()
  return { units, paths: paths.filter(p => p.points.every(pt => pt.every(Number.isFinite))), skipped }
}

export const layersOf = paths => [...paths.reduce((map, p) => map.set(p.layer, (map.get(p.layer) || 0) + 1), new Map())].map(([name, count]) => ({ name, count }))

// --- Loops -----------------------------------------------------------------------------------

const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1])

// Open paths that meet end to end (within `tol`) become one; the ones that come back to where they
// started are closed. Closed paths are kept as they are.
export function joinPaths(paths, tol = 1) {
  const closed = paths.filter(p => p.closed).map(p => p.points)
  const open = paths.filter(p => !p.closed && p.points.length >= 2).map(p => p.points)
  const used = new Array(open.length).fill(false)
  const cell = tol * 2
  const key = (x, y) => `${Math.round(x / cell)}:${Math.round(y / cell)}`
  const index = new Map()
  open.forEach((points, i) => {
    for (const end of [0, 1]) {
      const p = end === 0 ? points[0] : points[points.length - 1]
      const k = key(p[0], p[1])
      if (!index.has(k)) index.set(k, [])
      index.get(k).push({ i, end })
    }
  })
  const find = (point) => {
    const cx = Math.round(point[0] / cell)
    const cy = Math.round(point[1] / cell)
    for (let dx = -1; dx <= 1; dx += 1) {
      for (let dy = -1; dy <= 1; dy += 1) {
        for (const hit of index.get(`${cx + dx}:${cy + dy}`) || []) {
          const p = hit.end === 0 ? open[hit.i][0] : open[hit.i][open[hit.i].length - 1]
          if (!used[hit.i] && dist(p, point) <= tol) return hit
        }
      }
    }
    return null
  }
  for (let i = 0; i < open.length; i += 1) {
    if (used[i]) continue
    used[i] = true
    let chain = [...open[i]]
    for (let grow = 0; grow < 100000; grow += 1) {
      const hit = find(chain[chain.length - 1])
      if (!hit) break
      used[hit.i] = true
      const next = hit.end === 0 ? open[hit.i] : [...open[hit.i]].reverse()
      chain = chain.concat(next.slice(1))
    }
    if (chain.length >= 4 && dist(chain[0], chain[chain.length - 1]) <= tol) closed.push(chain.slice(0, -1))
  }
  return closed
}

const area = ring => Math.abs(ring.reduce((sum, p, i) => { const q = ring[(i + 1) % ring.length]; return sum + (p[0] * q[1] - q[0] * p[1]) }, 0)) / 2

// Douglas-Peucker on an open run of points, with an explicit stack (a noisy outline recurses far
// too deep otherwise): the first and last points stay, and so does every point further than
// `tolerance` from the line that would replace it.
function rdp(points, tolerance) {
  const keep = new Array(points.length).fill(false)
  keep[0] = true
  keep[points.length - 1] = true
  const stack = [[0, points.length - 1]]
  while (stack.length) {
    const [from, to] = stack.pop()
    const a = points[from]
    const b = points[to]
    const dx = b[0] - a[0]
    const dy = b[1] - a[1]
    const len2 = dx * dx + dy * dy
    let worst = -1
    let at = -1
    for (let i = from + 1; i < to; i += 1) {
      const p = points[i]
      const t = len2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2)) : 0
      const d = (p[0] - a[0] - t * dx) ** 2 + (p[1] - a[1] - t * dy) ** 2
      if (d > worst) { worst = d; at = i }
    }
    if (at > 0 && worst > tolerance * tolerance) {
      keep[at] = true
      stack.push([from, at], [at, to])
    }
  }
  return points.filter((_, i) => keep[i])
}

// The same on a closed ring: split at the point furthest from the first, simplify both halves.
function simplify(ring, tolerance) {
  let far = 1
  for (let i = 1; i < ring.length; i += 1) if (dist(ring[0], ring[i]) > dist(ring[0], ring[far])) far = i
  const first = rdp(ring.slice(0, far + 1), tolerance)
  const second = rdp([...ring.slice(far), ring[0]], tolerance)
  return [...first.slice(0, -1), ...second.slice(0, -1)]
}

// Tidies a ring (cm): no repeated or collinear points, at most `maxPoints` of them.
export function tidyRing(ring, maxPoints = 200) {
  let out = ring.filter((p, i) => i === 0 || dist(p, ring[i - 1]) > 0.5)
  if (out.length > 1 && dist(out[0], out[out.length - 1]) <= 0.5) out = out.slice(0, -1)
  const straight = out.filter((p, i) => {
    const a = out[(i + out.length - 1) % out.length]
    const b = out[(i + 1) % out.length]
    return Math.abs((p[0] - a[0]) * (b[1] - p[1]) - (p[1] - a[1]) * (b[0] - p[0])) > 1e-6 * (1 + dist(a, p) * dist(p, b))
  })
  out = straight.length >= 3 ? straight : out
  for (let tol = 1; out.length > maxPoints && tol < 500; tol *= 2) out = simplify(out, tol)
  if (out.length > maxPoints) {
    // Still too many (a hatched or noisy outline): keep an even share of the points.
    const stride = out.length / maxPoints
    out = Array.from({ length: maxPoints }, (_, i) => out[Math.floor(i * stride)])
  }
  return out
}

// The rooms a drawing offers: the closed loops of the chosen layers, scaled to centimetres (a
// metre drawing with `cmPerUnit` 100), turned so that up on the drawing is up on the plan, and
// moved so the whole drawing starts at (offsetX, offsetY). Each is { points: [{x, y}], area (cm²), layer }.
export function roomsFromPaths(paths, { layers = null, cmPerUnit = 1, offsetX = 0, offsetY = 0, minAreaCm2 = 10000 } = {}) {
  const chosen = paths.filter(p => !layers || layers.includes(p.layer))
  const scale = ([x, y]) => [x * cmPerUnit, -y * cmPerUnit]
  const scaled = chosen.map(p => ({ ...p, points: p.points.map(scale) }))
  const byLayer = new Map()
  for (const p of scaled) { if (!byLayer.has(p.layer)) byLayer.set(p.layer, []); byLayer.get(p.layer).push(p) }
  const loops = []
  for (const [layer, list] of byLayer) for (const ring of joinPaths(list, 1)) loops.push({ layer, ring: tidyRing(ring) })
  const valid = loops.filter(l => l.ring.length >= 3 && area(l.ring) >= minAreaCm2)
  if (!valid.length) return []
  // The drawing's own corner, so a drawing far from its origin still lands near the plan's origin.
  let minX = Infinity
  let minY = Infinity
  for (const p of scaled) for (const [x, y] of p.points) { if (x < minX) minX = x; if (y < minY) minY = y }
  return valid
    .map(l => ({ layer: l.layer, area: area(l.ring), points: l.ring.map(([x, y]) => ({ x: Math.round(x - minX + offsetX), y: Math.round(y - minY + offsetY) })) }))
    .sort((a, b) => b.area - a.area)
}

// The size of the drawing in cm, for showing what a unit choice comes to.
export function extentOf(paths, cmPerUnit = 1) {
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  for (const p of paths) {
    for (const [x, y] of p.points) {
      if (x < minX) minX = x
      if (x > maxX) maxX = x
      if (y < minY) minY = y
      if (y > maxY) maxY = y
    }
  }
  if (minX === Infinity) return { width: 0, depth: 0 }
  return { width: (maxX - minX) * cmPerUnit, depth: (maxY - minY) * cmPerUnit }
}

// The models that come with the app, built from simple shapes at the real size of the thing they
// stand for: no files to ship, license or cache, and a metal edge stays three centimetres wide on
// a small case and on a big one. No WebGL here; warehouse-models.js turns the shapes into meshes.
//
// Coordinates are centimetres from the middle of the item's floor: x to the right, y to the front
// (down on the 2D map), z up from 0. Nothing may stick out of the item's width, depth and height.
//
// Shapes: box { x, y, z, sx, sy, sz }, ball { x, y, z, sx, sy, sz } (an ellipsoid with those
// outer sizes), bar { from, to, r, r2 } (a round bar, or a cone when r2 differs) and wedge
// { x, sx, side } (four corners [y, z] seen from the side, from the lower back by the lower front
// and the upper front to the upper back, sx wide). x, y, z is the centre. `finish` picks the surface: laminate, metal, grille, screen or plain.

const METAL = '#c3c8ce'
const DARK = '#17181b'
const LAMINATE = '#4a4e55'
const CABINET = '#2b2d31'

const clamp = (value, lo, hi) => Math.min(Math.max(value, lo), hi)
const box = (x, y, z, sx, sy, sz, color, finish = 'plain') => ({ form: 'box', x, y, z, sx, sy, sz, color, finish })
const ball = (x, y, z, sx, sy, sz, color, finish = 'plain') => ({ form: 'ball', x, y, z, sx, sy, sz, color, finish })
const bar = (from, to, r, color, finish = 'plain', r2 = r) => ({ form: 'bar', from, to, r, r2, color, finish })
const wedge = (x, sx, side, color, finish = 'plain') => ({ form: 'wedge', x, sx, side, color, finish })
const LENS = '#9fc4e8'
const WARM = '#f2d58a'
const TOUCH = '#5b8fc7'

// A sloping surface seen from the side, from its lower front `a` to its upper back `b`. Gives a
// function that lays a flat piece on it: from and to are how far up the slope it reaches (0 to 1),
// `under` how far its face lies below the line, so that nothing sticks out of it.
function slope(a, b) {
  const length = Math.hypot(b[0] - a[0], b[1] - a[1])
  const up = [(b[0] - a[0]) / length, (b[1] - a[1]) / length]
  const at = (t, under) => [a[0] + up[0] * t * length - up[1] * under, a[1] + up[1] * t * length + up[0] * under]
  return (x, sx, from, to, under, thick, color, finish) => wedge(x, sx, [at(from, under + thick), at(from, under), at(to, under), at(to, under + thick)], color, finish)
}

// The bracket a lamp hangs in: an arm on each side from its middle at z up to the top.
function yoke(w, d, h, z) {
  const arm = Math.min(w * 0.06, (h - z) * 0.5)
  return [
    ...[-1, 1].map(side => box(side * (w - arm) / 2, 0, (z + h) / 2, arm, d * 0.12, h - z, METAL, 'metal')),
    box(0, 0, h - arm / 2, w, d * 0.12, arm, METAL, 'metal'),
  ]
}

// A recessed butterfly lock on the front or back of a case: a dish across the lid seam with the
// two wings of the twist latch in it. `out` is where the dish's face is, `side` which way it looks.
function butterflyLock(x, out, side, z, size) {
  const at = depth => side * (out - depth)
  return [
    box(x, at(0.35), z, size, 0.3, size * 0.9, METAL, 'metal'),
    box(x, at(0.25), z, size * 0.8, 0.3, size * 0.7, DARK),
    ball(x - size * 0.17, at(0.2), z, size * 0.32, 0.4, size * 0.46, METAL, 'metal'),
    ball(x + size * 0.17, at(0.2), z, size * 0.32, 0.4, size * 0.46, METAL, 'metal'),
    box(x, at(0.2), z, size * 0.1, 0.4, size * 0.56, METAL, 'metal'),
  ]
}

// The aluminium of a case between z0 and z1: an angle along every edge and a ball corner at each end.
function caseFrame(w, d, z0, z1, inset) {
  const small = Math.min(w, d, z1 - z0)
  const edge = clamp(small / 12, 0.3, 3)
  const corner = clamp(small / 7, 0.6, 6)
  const x = w / 2 - inset - edge / 2
  const y = d / 2 - inset - edge / 2
  const lo = z0 + inset + edge / 2
  const hi = z1 - inset - edge / 2
  const out = []
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) out.push(box(sx * x, sy * y, (lo + hi) / 2, edge, edge, hi - lo, METAL, 'metal'))
    for (const z of [lo, hi]) out.push(box(sx * x, 0, z, edge, 2 * y, edge, METAL, 'metal'))
  }
  for (const sy of [-1, 1]) for (const z of [lo, hi]) out.push(box(0, sy * y, z, 2 * x, edge, edge, METAL, 'metal'))
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      for (const z of [z0 + corner / 2, z1 - corner / 2]) {
        out.push(ball(sx * (w - corner) / 2, sy * (d - corner) / 2, z, corner, corner, corner, METAL, 'metal'))
      }
    }
  }
  return out
}

const CASTOR_CM = 11
// How high a case stands on its wheels; only a case big enough to need them has any.
export const caseLift = (w, d, h) => (h < 60 || Math.min(w, d) < 40 ? 0 : CASTOR_CM)

function castors(w, d, h) {
  const lift = caseLift(w, d, h)
  if (!lift) return { lift, parts: [] }
  const parts = []
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      const x = sx * (w / 2 - 12)
      const y = sy * (d / 2 - 12)
      parts.push(box(x, y, lift - 0.6, 9, 9, 1.2, METAL, 'metal'), bar([x - 1.8, y, 4.8], [x + 1.8, y, 4.8], 4.8, '#2563a8'))
    }
  }
  return { lift, parts }
}

const caseInset = (w, d, h) => clamp(Math.min(w, d, h) / 40, 0.1, 0.8)

function endHandles(w, d, z, height, inset) {
  const width = Math.min(16, d * 0.5)
  const tall = Math.min(11, height * 0.4)
  return [-1, 1].flatMap(side => [
    box(side * (w / 2 - inset * 0.6), 0, z, inset * 0.6, width, tall, METAL, 'metal'),
    box(side * (w / 2 - inset * 0.45), 0, z, inset * 0.6, width * 0.82, tall * 0.74, DARK),
    box(side * (w / 2 - inset * 0.3), 0, z, inset * 0.6, width * 0.62, tall * 0.26, '#3a3d42'),
  ])
}

function flightCase(w, d, h) {
  const { lift, parts } = castors(w, d, h)
  const body = h - lift
  const inset = caseInset(w, d, body)
  const lid = Math.min(body * 0.38, 45)
  const seam = h - lid
  const out = [
    ...parts,
    box(0, 0, lift + body / 2, w - 2.6 * inset, d - 2.6 * inset, body - 2.6 * inset, LAMINATE, 'laminate'),
    ...caseFrame(w, d, lift, h, inset),
    // The lid's tongue and groove: an aluminium band all the way round with a dark gap in it.
    box(0, 0, seam, w - 1.6 * inset, d - 1.6 * inset, clamp(body / 18, 0.5, 2.6), METAL, 'metal'),
    box(0, 0, seam, w - 1.4 * inset, d - 1.4 * inset, clamp(body / 110, 0.1, 0.4), DARK),
  ]
  const size = Math.min(11, w / 5, body * 0.3)
  const places = w >= 110 ? [-0.32, 0, 0.32] : (w >= 30 ? [-0.27, 0.27] : [0])
  for (const side of [-1, 1]) for (const at of places) out.push(...butterflyLock(at * w, d / 2, side, seam, size))
  out.push(...endHandles(w, d, lift + (body - lid) * 0.55, body - lid, inset))
  return out
}

// An opened case: only its metal frame, so what is in it shows.
function flightCaseFrame(w, d, h) {
  const { lift, parts } = castors(w, d, h)
  return [...parts, ...caseFrame(w, d, lift, h, caseInset(w, d, h - lift))]
}

function rackCase(w, d, h) {
  const { lift, parts } = castors(w, d, h)
  const body = h - lift
  const inset = caseInset(w, d, body)
  const out = [
    ...parts,
    box(0, -inset, lift + body / 2, w - 2.6 * inset, d - 4.6 * inset, body - 2.6 * inset, LAMINATE, 'laminate'),
    ...caseFrame(w, d, lift, h, inset),
    ...endHandles(w, d, lift + body * 0.6, body, inset),
  ]
  // What is mounted in it: panels of one to three rack units (4.45 cm) with knobs.
  const front = d / 2 - 2 * inset
  const room = body - 2 * Math.max(body * 0.08, 0.5)
  const count = clamp(Math.round(room / 8.9), 1, 10)
  const unit = room / count
  for (let i = 0; i < count; i += 1) {
    const z = lift + (body - room) / 2 + unit * (i + 0.5)
    out.push(box(0, front, z, w * 0.84, inset, unit * 0.92, i % 3 === 1 ? '#8b9097' : DARK, i % 3 === 1 ? 'metal' : 'plain'))
    for (const at of [-0.28, -0.14, 0.2]) out.push(box(at * w, front + inset * 0.6, z, w * 0.05, inset * 0.4, Math.min(unit * 0.4, w * 0.05), i % 3 === 1 ? DARK : METAL))
  }
  return out
}

function speaker(w, d, h) {
  const skin = clamp(d / 30, 0.2, 1.5)
  return [
    box(0, -skin / 2, h / 2, w, d - skin, h, CABINET),
    box(0, d / 2 - skin / 2, h / 2, w * 0.92, skin, h * 0.95, '#4a4d52', 'grille'),
    box(0, d / 2 - skin * 0.45, h * 0.07, w * 0.16, skin * 0.9, h * 0.025, METAL, 'metal'),
  ]
}

function subwoofer(w, d, h) {
  const skin = clamp(d / 30, 0.2, 1.5)
  const r = Math.min(w, h) * 0.38
  return [
    box(0, -skin, h / 2, w, d - 2 * skin, h, CABINET),
    bar([0, d / 2 - 2 * skin, h / 2], [0, d / 2 - skin, h / 2], r, '#6a6e74', 'grille'),
    bar([0, d / 2 - skin, h / 2], [0, d / 2, h / 2], r * 0.35, DARK),
    ...[-1, 1].map(side => box(side * w * 0.44, d / 2 - skin, h / 2, w * 0.04, 2 * skin, h * 0.5, METAL, 'metal')),
  ]
}

// The base and the two arms of a moving light. `middle` is how high its head turns.
function movingBase(w, d, h) {
  const base = h * 0.22
  const arm = w * 0.14
  const head = Math.min(d, (h - base) * 0.72)
  const middle = h - head / 2
  const parts = [
    box(0, 0, base / 2, w * 0.9, d * 0.8, base, CABINET),
    box(0, d * 0.4, base * 0.55, w * 0.4, d * 0.02, base * 0.5, '#3f6fb0', 'screen'),
    box(0, 0, base + h * 0.02, w, d * 0.36, h * 0.04, CABINET),
    ...[-1, 1].map(side => box(side * (w - arm) / 2, 0, (base + middle) / 2 + head * 0.12, arm, d * 0.34, middle - base + head * 0.24, '#34373c')),
  ]
  return { parts, head, middle }
}

function movingHead(w, d, h) {
  const { parts, head, middle } = movingBase(w, d, h)
  return [
    ...parts,
    ball(0, 0, middle, w * 0.7, head * 0.92, head, '#3b3e44'),
    bar([0, head * 0.3, middle], [0, head / 2, middle], Math.min(w * 0.28, head * 0.36), LENS, 'screen'),
  ]
}

// The points of a lamp with many lenses: one in the middle and rings of six and twelve around it.
function lensRings(r) {
  const out = [[0, 0]]
  for (const [count, reach] of [[6, 0.4], [12, 0.78]]) {
    for (let i = 0; i < count; i += 1) {
      const angle = (i * 2 * Math.PI) / count
      out.push([Math.cos(angle) * r * reach, Math.sin(angle) * r * reach])
    }
  }
  return out
}

function movingWash(w, d, h) {
  const { parts, head, middle } = movingBase(w, d, h)
  const r = Math.min(w * 0.35, head * 0.5)
  return [
    ...parts,
    bar([0, -head * 0.4, middle], [0, head * 0.12, middle], r * 0.7, '#3b3e44', 'plain', r),
    bar([0, head * 0.12, middle], [0, head * 0.42, middle], r, '#3b3e44'),
    bar([0, head * 0.42, middle], [0, head * 0.44, middle], r * 0.96, DARK),
    ...lensRings(r).map(([x, z], i) => bar([x, head * 0.44, middle + z], [x, head * 0.47, middle + z], r * 0.17, ['#e58fc0', LENS, '#b79bea'][i % 3], 'screen')),
  ]
}

function parLight(w, d, h) {
  const r = Math.min(w * 0.42, h * 0.38)
  const z = r + (h - 2 * r) * 0.2
  return [
    bar([0, -d / 2, z], [0, d * 0.42, z], r * 0.8, CABINET, 'plain', r),
    bar([0, d * 0.42, z], [0, d / 2, z], r * 0.92, WARM, 'screen'),
    ...yoke(w, d, h, z),
  ]
}

function profileSpot(w, d, h) {
  const r = Math.min(w * 0.4, h * 0.34)
  const z = r + (h - 2 * r) * 0.2
  const tube = (from, to, size, color, finish, end = size) => bar([0, from * d, z], [0, to * d, z], size * r, color, finish, end * r)
  return [
    tube(-0.5, -0.44, 0.7, DARK, 'plain', 0.95),
    tube(-0.44, -0.12, 0.95, CABINET),
    ...[-0.4, -0.33, -0.26].map(at => tube(at, at + 0.025, 1, '#4a4d52')), // cooling fins
    tube(-0.12, -0.02, 0.95, CABINET, 'plain', 0.7),
    ...[-1, 1].map(side => box(side * r * 0.72, -d * 0.03, z, r * 0.5, d * 0.012, r * 0.3, METAL, 'metal')), // shutters
    box(0, -d * 0.03, z + r * 0.72, r * 0.3, d * 0.012, r * 0.5, METAL, 'metal'),
    tube(-0.02, 0.42, 0.62, '#34373c'),
    tube(0.12, 0.2, 0.7, DARK),
    box(0, d * 0.44, z, r * 1.6, d * 0.03, r * 1.6, DARK), // the frame for a colour filter
    tube(0.455, 0.5, 0.62, LENS, 'screen'),
    ...yoke(w, d, h, z),
  ]
}

function fresnel(w, d, h) {
  const half = Math.min(w * 0.38, h * 0.34)
  const z = half + (h - 2 * half) * 0.2
  const lid = Math.min(half * 0.06, d * 0.02)
  const door = [[d * 0.2, z + half * 0.72], [d * 0.5, z + half]]
  const flip = ([y, at]) => [y, 2 * z - at]
  return [
    box(0, -d * 0.16, z, half * 1.7, d * 0.68, half * 1.7, CABINET),
    ...[-0.4, -0.3, -0.2, -0.1].map(at => box(0, at * d, z + half * 0.86, half * 1.3, d * 0.04, half * 0.06, DARK)), // vents
    bar([0, d * 0.18, z], [0, d * 0.21, z], half * 0.82, METAL, 'metal'),
    ball(0, d * 0.21, z, half * 1.4, d * 0.1, half * 1.4, WARM, 'screen'),
    // Barn doors: the upper and lower one opened a little, the ones at the sides straight ahead.
    wedge(0, half * 1.4, [[door[0][0], door[0][1] - lid], [door[1][0], door[1][1] - lid], door[1], door[0]], DARK),
    wedge(0, half * 1.4, [flip(door[0]), flip(door[1]), flip([door[1][0], door[1][1] - lid]), flip([door[0][0], door[0][1] - lid])], DARK),
    ...[-1, 1].map(side => box(side * half * 0.82, d * 0.33, z, lid, d * 0.26, half * 1.2, DARK)),
    ...yoke(w, d, h, z),
  ]
}

function ledBar(w, d, h) {
  const count = clamp(Math.round(w / h), 3, 18)
  const step = (w * 0.96) / count
  const r = Math.min(step, h * 0.7) * 0.44
  const z = h * 0.6
  const lamps = ['#e0564a', '#58b36b', '#4f86d9', WARM]
  const out = [
    box(0, 0, z, w, d * 0.84, h * 0.8, CABINET),
    box(0, d * 0.43, z, w * 0.98, d * 0.02, h * 0.72, DARK),
    ...[-1, 1].map(side => box(side * w * 0.36, 0, h * 0.1, Math.min(w * 0.05, 6), d, h * 0.2, METAL, 'metal')),
  ]
  for (let i = 0; i < count; i += 1) {
    const x = -w * 0.48 + step * (i + 0.5)
    out.push(bar([x, d * 0.44, z], [x, d * 0.48, z], r, lamps[i % lamps.length], 'screen'))
  }
  return out
}

function blinder(w, d, h) {
  const wide = w * 0.86
  const tall = h * 0.84
  const across = clamp(Math.round(wide / tall), 1, 4)
  const rows = clamp(Math.round(tall / wide), 1, 4)
  const step = [wide / across, tall / rows]
  const r = Math.min(...step) * 0.42
  const out = [box(0, -d * 0.05, tall / 2, wide, d * 0.7, tall, CABINET)]
  for (let i = 0; i < across; i += 1) {
    for (let j = 0; j < rows; j += 1) {
      const x = -wide / 2 + step[0] * (i + 0.5)
      const z = step[1] * (j + 0.5)
      out.push(
        bar([x, d * 0.3, z], [x, d * 0.42, z], r, METAL, 'metal'),
        bar([x, d * 0.42, z], [x, d * 0.44, z], r * 0.9, WARM, 'screen'),
        ball(x, d * 0.44, z, r * 0.7, d * 0.1, r * 0.7, '#fff3cf', 'screen'),
      )
    }
  }
  return [...out, ...yoke(w, d, h, tall / 2)]
}

function strobe(w, d, h) {
  const wide = w * 0.86
  const tall = h * 0.84
  const plate = tall * 0.32
  const out = [
    box(0, -d * 0.05, tall / 2, wide, d * 0.7, tall, CABINET),
    bar([-wide * 0.44, d * 0.34, tall / 2], [wide * 0.44, d * 0.34, tall / 2], Math.min(tall * 0.07, d * 0.1), '#ffffff', 'screen'),
  ]
  const cells = clamp(Math.round((wide / plate) * 1.5), 2, 10)
  for (const row of [0.23, 0.77]) {
    for (let i = 0; i < cells; i += 1) {
      out.push(box(-wide * 0.46 + (wide * 0.92 * (i + 0.5)) / cells, d * 0.31, tall * row, (wide * 0.84) / cells, d * 0.02, plate, '#dfe6ee', 'screen'))
    }
  }
  return [...out, ...yoke(w, d, h, tall / 2)]
}

function followSpot(w, d, h) {
  const r = Math.min(w * 0.22, d * 0.14, h * 0.1)
  const z = h - r * 1.2
  const tube = (from, to, size, color, finish, end = size) => bar([0, from * d, z], [0, to * d, z], size * r, color, finish, end * r)
  return [
    ...tripod(w, d, z - r * 0.6),
    box(0, -d * 0.28, z, r * 2.2, d * 0.32, r * 2.2, CABINET),
    box(0, -d * 0.445, z, r * 1.8, d * 0.01, r * 1.8, DARK, 'grille'),
    ...[-1, 1].map(side => bar([side * r * 0.8, -d * 0.5 + r * 0.1, z - r * 0.7], [side * r * 0.8, -d * 0.43, z - r * 0.7], r * 0.1, METAL, 'metal')),
    tube(-0.12, 0.3, 0.8, '#34373c'),
    box(0, d * 0.02, z + r * 0.85, r * 0.8, d * 0.12, r * 0.5, DARK), // colour changer
    tube(0.3, 0.48, 1, CABINET),
    tube(0.48, 0.5, 0.9, LENS, 'screen'),
  ]
}

// A soft panel: one even surface of light in a flat housing.
function panelLight(w, d, h) {
  const wide = w * 0.88
  const tall = h * 0.86
  return [
    box(0, -d * 0.06, tall / 2, wide, d * 0.72, tall, CABINET),
    box(0, d * 0.31, tall / 2, wide * 0.94, d * 0.04, tall * 0.9, '#fff3cf', 'screen'),
    ...[-1, 1].map(side => box(side * wide * 0.485, d * 0.36, tall / 2, wide * 0.02, d * 0.14, tall * 0.96, DARK)),
    ...[0.02, 0.98].map(z => box(0, d * 0.36, tall * z, wide * 0.98, d * 0.14, tall * 0.03, DARK)),
    ...[-0.24, 0, 0.24].map(x => box(x * wide, -d * 0.44, tall / 2, wide * 0.12, d * 0.06, tall * 0.7, '#4a4d52')), // cooling
    ...yoke(w, d, h, tall / 2),
  ]
}

function laser(w, d, h) {
  const wide = w * 0.88
  const tall = h * 0.8
  return [
    box(0, -d * 0.02, tall / 2, wide, d * 0.92, tall, CABINET),
    box(0, d * 0.445, tall / 2, wide * 0.96, d * 0.02, tall * 0.9, '#3a3d42', 'metal'),
    box(0, d * 0.46, tall * 0.56, wide * 0.3, d * 0.02, tall * 0.4, DARK),
    box(0, d * 0.475, tall * 0.56, wide * 0.24, d * 0.02, tall * 0.3, '#5fe08a', 'screen'),
    box(-wide * 0.33, d * 0.46, tall * 0.3, wide * 0.16, d * 0.01, tall * 0.2, '#e0b020'), // warning label
    ...[-0.32, -0.22, -0.12, -0.02, 0.08].map(at => box(0, at * d, tall * 1.005, wide * 0.7, d * 0.04, tall * 0.02, DARK)),
    ...yoke(w, d, h, tall / 2),
  ]
}

function lampBulb(w, d, h) {
  const { part, round } = lengthwise(w, d, h)
  return [
    part(0, 0.04, 0.2, 0.3, DARK),
    ...[0.04, 0.1, 0.16, 0.22].flatMap(at => [part(at, at + 0.04, 0.46, 0.46, METAL, 'metal'), part(at + 0.04, at + 0.06, 0.42, 0.42, METAL, 'metal')]),
    part(0.28, 0.56, 0.46, 0.86, WARM, 'screen'),
    round(0.38, 1, WARM, 'screen'),
  ]
}

// Rows of small mirrors around a dark ball, under the motor it hangs from.
function mirrorBall(w, d, h) {
  const size = Math.min(w, d, h * 0.86)
  const r = size / 2
  const out = [
    ball(0, 0, r, size * 0.95, size * 0.95, size * 0.95, '#7d848c', 'metal'),
    bar([0, 0, size * 0.96], [0, 0, h * 0.93], size * 0.025, METAL, 'metal'),
    bar([0, 0, h * 0.92], [0, 0, h], size * 0.13, DARK),
  ]
  const shades = ['#eef3f8', '#b9c4d0', '#d5dee8', '#98a6b5', '#c9d8ea']
  const tile = r * 0.2
  for (let row = 1; row < 10; row += 1) {
    const up = Math.PI * (row / 10 - 0.5)
    const around = Math.max(4, Math.round(18 * Math.cos(up)))
    for (let i = 0; i < around; i += 1) {
      const turn = (2 * Math.PI * i) / around
      const out3 = [Math.cos(up) * Math.cos(turn), Math.cos(up) * Math.sin(turn), Math.sin(up)]
      const at = reach => [out3[0] * r * reach, out3[1] * r * reach, r + out3[2] * r * reach]
      out.push(bar(at(0.9), at(0.97), tile * 0.6, shades[(i * 3 + row * 2) % shades.length], 'screen'))
    }
  }
  return out
}

function hazer(w, d, h) {
  const body = h * 0.8
  const r = Math.min(w, body) * 0.16
  return [
    box(0, -d * 0.03, h * 0.04 + (body - h * 0.04) / 2, w, d * 0.86, body - h * 0.04, CABINET),
    ...[-1, 1].flatMap(sx => [-1, 1].map(sy => box(sx * w * 0.42, sy * d * 0.36, h * 0.02, w * 0.08, d * 0.08, h * 0.04, DARK))),
    bar([-w * 0.2, d * 0.4, body * 0.55], [-w * 0.2, d * 0.5, body * 0.55], r, DARK, 'plain', r * 0.8),
    bar([-w * 0.2, d * 0.49, body * 0.55], [-w * 0.2, d * 0.498, body * 0.55], r * 0.6, '#cfd6dd'),
    box(w * 0.24, d * 0.405, body * 0.6, w * 0.34, d * 0.01, body * 0.3, TOUCH, 'screen'),
    ...[0.12, 0.24, 0.36].map(at => box(w * at, d * 0.405, body * 0.28, w * 0.07, d * 0.01, body * 0.1, METAL, 'metal')),
    ...[-0.3, -0.18, -0.06, 0.06, 0.18].map(at => box(w * 0.22, at * d, body + h * 0.004, w * 0.4, d * 0.04, h * 0.01, DARK)), // vents
    bar([-w * 0.25, -d * 0.12, body], [-w * 0.25, -d * 0.12, body + h * 0.04], Math.min(w, d) * 0.09, '#d9822b'), // fluid cap
    ...[-1, 1].map(side => box(side * w * 0.46, 0, (body + h) / 2, w * 0.04, d * 0.1, h - body, METAL, 'metal')),
    box(0, 0, h * 0.98, w * 0.96, d * 0.1, h * 0.04, DARK),
  ]
}

function confettiCannon(w, d, h) {
  const { part } = lengthwise(w, d, h)
  return [
    part(0, 0.16, 1, 1, DARK), // the part to twist
    part(0.16, 0.2, 0.86, 0.86, METAL, 'metal'),
    part(0.2, 0.96, 0.9, 0.9, '#b8327a'),
    ...[[0.3, '#e0b020'], [0.42, TOUCH], [0.54, '#58b36b'], [0.66, '#e0b020'], [0.78, TOUCH]].map(([at, color]) => part(at, at + 0.05, 0.93, 0.93, color)),
    part(0.96, 1, 1, 1, '#d5d9de'),
  ]
}

function fan(w, d, h) {
  const foot = h * 0.05
  const r = Math.min(w, h - foot) / 2
  const z = h - r
  const wire = Math.min(r * 0.03, d * 0.05)
  const blade = Math.min(r * 0.17, d * 0.22)
  const turn = angle => [Math.cos(angle), Math.sin(angle)]
  const out = [
    ...[-0.38, 0.38].flatMap(y => arc(1, [0, y * d, z], [r - wire, r - wire], wire, METAL, { finish: 'metal' })),
    ...arc(1, [0, d * 0.38, z], [r * 0.55, r * 0.55], wire * 0.6, METAL, { finish: 'metal' }),
    bar([0, -d * 0.4, z], [0, d * 0.2, z], r * 0.18, DARK),
    ...[-1, 1].map(side => box(side * r * 0.6, 0, foot / 2, r * 0.12, d, foot, DARK)),
    ...[-1, 1].map(side => box(side * r * 0.6, 0, (foot + z - r * 0.72) / 2, r * 0.08, d * 0.14, Math.max(z - r * 0.72 - foot, foot * 0.5) + foot, DARK)),
  ]
  for (let i = 0; i < 5; i += 1) {
    const [x, up] = turn((i * 2 * Math.PI) / 5 + 0.3)
    out.push(bar([x * r * 0.12, 0, z + up * r * 0.12], [x * r * 0.84, 0, z + up * r * 0.84], blade * 0.4, TOUCH, 'plain', blade))
  }
  for (let i = 0; i < 12; i += 1) {
    const [x, up] = turn((i * Math.PI) / 6)
    out.push(bar([0, d * 0.4, z], [x * (r - wire), d * 0.38, z + up * (r - wire)], wire * 0.6, METAL, 'metal'))
  }
  for (let i = 0; i < 4; i += 1) {
    const [x, up] = turn((i * Math.PI) / 2 + Math.PI / 4)
    out.push(bar([x * (r - wire), -d * 0.38, z + up * (r - wire)], [x * (r - wire), d * 0.38, z + up * (r - wire)], wire, METAL, 'metal'))
  }
  return out
}

function fluidCan(w, d, h) {
  const body = h * 0.8
  const white = '#dfe3e8'
  return [
    box(0, 0, body / 2, w, d * 0.96, body, white),
    wedge(0, w * 0.94, [[-d * 0.47, body], [d * 0.47, body], [d * 0.3, h * 0.88], [-d * 0.3, h * 0.88]], white),
    box(0, d * 0.487, body * 0.48, w * 0.76, d * 0.02, body * 0.56, TOUCH),
    box(0, d * 0.493, body * 0.6, w * 0.6, d * 0.012, body * 0.1, '#ffffff'),
    bar([w * 0.3, 0, h * 0.86], [w * 0.3, 0, h], Math.min(w * 0.13, d * 0.3), '#c23b34'),
    ...[-0.4, 0.04].map(x => box(x * w, 0, h * 0.92, w * 0.08, d * 0.24, h * 0.1, white)),
    box(-w * 0.18, 0, h * 0.97, w * 0.52, d * 0.24, h * 0.05, white),
  ]
}

// Box truss along its longest side: four chords and a zigzag of braces on each face.
function truss(w, d, h) {
  const size = [w, d, h]
  const along = size.indexOf(Math.max(...size))
  const [a, b] = [0, 1, 2].filter(axis => axis !== along)
  const r = Math.min(size[a], size[b]) * 0.085
  const reach = [size[a] / 2 - r, size[b] / 2 - r]
  const length = size[along]
  const point = (t, u, v) => {
    const p = [0, 0, 0]
    p[along] = t
    p[a] = u * reach[0]
    p[b] = v * reach[1]
    return [p[0], p[1], p[2] + h / 2]
  }
  const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]]
  const out = corners.map(([u, v]) => bar(point(-length / 2, u, v), point(length / 2, u, v), r, METAL, 'metal'))
  const bays = clamp(Math.round(length / Math.max(size[a], size[b])), 1, 8)
  const end = length / 2 - r
  const stepLength = (2 * end) / bays
  corners.forEach((from, i) => {
    const to = corners[(i + 1) % 4]
    for (const t of [-end, end]) out.push(bar(point(t, ...from), point(t, ...to), r * 0.5, METAL, 'metal'))
    for (let bay = 0; bay < bays; bay += 1) {
      const [p, q] = bay % 2 ? [to, from] : [from, to]
      out.push(bar(point(-end + bay * stepLength, ...p), point(-end + (bay + 1) * stepLength, ...q), r * 0.45, METAL, 'metal'))
    }
  })
  return out
}

function mixer(w, d, h) {
  const deck = h * 0.55
  const out = [
    box(0, 0, deck / 2, w, d, deck, CABINET),
    box(0, -d * 0.36, (deck + h * 0.98) / 2, w, d * 0.28, h * 0.98 - deck, '#34373c'),
    box(0, -d * 0.215, deck + (h - deck) * 0.5, w * 0.5, d * 0.02, (h - deck) * 0.75, '#5b8fc7', 'screen'),
  ]
  const strips = clamp(Math.round(w / 6), 4, 24)
  for (let i = 0; i < strips; i += 1) {
    const x = -w / 2 + (w * (i + 0.5)) / strips
    out.push(
      box(x, d * 0.22, deck + h * 0.005, (w / strips) * 0.14, d * 0.34, h * 0.01, DARK),
      box(x, d * (0.12 + 0.2 * ((i * 7) % 5) / 5), deck + h * 0.03, (w / strips) * 0.5, d * 0.05, h * 0.05, METAL),
      box(x, -d * 0.08, deck + h * 0.015, (w / strips) * 0.5, d * 0.06, h * 0.03, i % 4 ? '#6a6e74' : '#c0564a'),
    )
  }
  return out
}

// Two big tilted touch screens behind a sloping deck with playback faders, keys and encoders.
function lightingDesk(w, d, h) {
  const deck = [[d * 0.5, h * 0.16], [-d * 0.16, h * 0.42]]
  const back = [deck[1], [-d * 0.38, h]]
  const thin = Math.min(d, h) * 0.02
  const onDeck = slope(...deck)
  const onBack = slope(...back)
  const deep = d * 0.66
  const under = 2.5 * thin
  const lower = ([y, z]) => [y, z - under * 1.2]
  const out = [
    wedge(0, w * 0.96, [[-d * 0.16, 0], [d * 0.5, 0], lower(deck[0]), lower(deck[1])], CABINET),
    onDeck(0, w * 0.96, 0, 1, under, thin, '#34373c'),
    wedge(0, w * 0.96, [[-d * 0.5, 0], [-d * 0.16, 0], [-d * 0.16, h * 0.4], [-d * 0.4, h * 0.97]], CABINET),
    ...[-1, 1].map(side => wedge(side * w * 0.485, w * 0.03, [[-d * 0.16, 0], [d * 0.5, 0], ...deck], '#4a4d52')),
  ]
  const screens = clamp(Math.round(w / (h * 1.6)), 1, 3)
  for (let i = 0; i < screens; i += 1) {
    const x = -w * 0.47 + (w * 0.94 * (i + 0.5)) / screens
    out.push(onBack(x, (w * 0.9) / screens, 0.1, 0.96, thin, thin, '#31506e', 'screen'))
    for (const [at, color] of [[-0.3, '#d9822b'], [0, '#58b36b'], [0.3, '#8a63c9']]) {
      out.push(onBack(x + (at * w * 0.9) / screens, (w * 0.22) / screens, 0.58, 0.84, thin * 0.5, thin, color, 'screen'))
    }
  }
  // Encoders under the screens.
  for (const at of [-0.4, -0.31, -0.22, -0.13]) out.push(onDeck(at * w, Math.min(w * 0.05, deep * 0.1), 0.84, 0.94, 0, under, METAL, 'metal'))
  // Playback faders on the left, keys on the right.
  const faders = clamp(Math.round(w / 9), 4, 12)
  const step = (w * 0.5) / faders
  for (let i = 0; i < faders; i += 1) {
    const x = -w * 0.44 + step * (i + 0.5)
    const at = 0.24 + 0.18 * (((i * 5) % 7) / 7)
    out.push(
      onDeck(x, step * 0.12, 0.2, 0.56, under * 0.8, thin, DARK),
      onDeck(x, step * 0.5, at, at + 0.07, 0, under, '#d5d9de'),
      onDeck(x, step * 0.6, 0.62, 0.7, under * 0.5, under, i % 3 ? '#6a6e74' : '#d9822b'),
      onDeck(x, step * 0.6, 0.06, 0.14, under * 0.5, under, '#6a6e74'),
    )
  }
  for (let row = 0; row < 5; row += 1) {
    for (let i = 0; i < 6; i += 1) {
      const color = row === 0 && i > 3 ? '#58b36b' : (i === 0 ? TOUCH : '#6a6e74')
      out.push(onDeck(w * (0.14 + i * 0.056), w * 0.042, 0.08 + row * 0.155, 0.19 + row * 0.155, under * 0.4, under, color))
    }
  }
  return out
}

function djController(w, d, h) {
  const deck = h * 0.72
  const jog = Math.min(w * 0.15, d * 0.27)
  const out = [box(0, 0, deck / 2, w, d, deck, CABINET), box(0, 0, deck + h * 0.01, w * 0.98, d * 0.97, h * 0.02, '#34373c')]
  for (const side of [-1, 1]) {
    const x = side * w * 0.31
    out.push(
      bar([x, -d * 0.1, deck], [x, -d * 0.1, h * 0.86], jog, DARK),
      bar([x, -d * 0.1, h * 0.86], [x, -d * 0.1, h * 0.92], jog * 0.88, METAL, 'metal'),
      bar([x, -d * 0.1, h * 0.92], [x, -d * 0.1, h * 0.94], jog * 0.4, TOUCH, 'screen'),
      box(x, -d * 0.43, deck + h * 0.04, w * 0.2, d * 0.07, h * 0.06, '#31506e', 'screen'),
      box(side * w * 0.475, d * 0.05, deck + h * 0.03, w * 0.012, d * 0.4, h * 0.03, DARK),
      box(side * w * 0.475, d * 0.08, deck + h * 0.12, w * 0.03, d * 0.05, h * 0.2, METAL, 'metal'),
    )
    for (let i = 0; i < 8; i += 1) {
      const pad = ['#e0564a', '#d9822b', '#58b36b', '#4f86d9'][i % 4]
      out.push(box(x + ((i % 4) - 1.5) * w * 0.055, d * (i < 4 ? 0.29 : 0.4), deck + h * 0.05, w * 0.045, d * 0.08, h * 0.08, pad, 'screen'))
    }
  }
  for (const at of [-0.09, -0.03, 0.03, 0.09]) {
    out.push(
      ...[-0.38, -0.27, -0.16, -0.05].map(y => bar([at * w, y * d, deck], [at * w, y * d, deck + h * 0.2], Math.min(w, d) * 0.017, METAL, 'metal')),
      box(at * w, d * 0.16, deck + h * 0.03, w * 0.008, d * 0.22, h * 0.03, DARK),
      box(at * w, d * (0.1 + 0.04 * Math.abs(at * 30 % 3)), deck + h * 0.1, w * 0.03, d * 0.04, h * 0.16, '#d5d9de'),
    )
  }
  out.push(box(0, d * 0.4, deck + h * 0.03, w * 0.16, d * 0.02, h * 0.03, DARK), box(-w * 0.02, d * 0.4, deck + h * 0.1, w * 0.025, d * 0.09, h * 0.16, '#d5d9de'))
  return out
}

// Something round that lies on its floor along its longest side, or stands when that is its height.
// `part` is a piece of it from one share of the length to another, with radii as shares of its own.
function lengthwise(w, d, h) {
  const size = [w, d, h]
  const along = size.indexOf(Math.max(...size))
  const length = size[along]
  const r = Math.min(...size.filter((_, axis) => axis !== along)) / 2
  const at = t => (along === 2 ? [0, 0, t * length] : [0, 1].map(axis => (axis === along ? (t - 0.5) * length : 0)).concat(r))
  const part = (from, to, size1, size2, color, finish) => bar(at(from), at(to), r * size1, color, finish, r * size2)
  const round = (from, to, color, finish) => ball(...at((from + to) / 2), ...[0, 1, 2].map(axis => (axis === along ? (to - from) * length : 2 * r)), color, finish)
  return { length, r, part, round }
}

// From the cable end to the grille.
function microphone(w, d, h) {
  const { length, r, part, round } = lengthwise(w, d, h)
  const head = Math.min(2 * r, length * 0.4) / length
  return [
    part(0, 0.03, 0.42, 0.42, METAL, 'metal'),
    part(0.03, 1 - head * 0.72, 0.5, 0.72, '#2b2d31'),
    part(0.46, 0.52, 0.68, 0.7, '#6a6e74', 'metal'),
    part(1 - head * 0.72, 1 - head * 0.62, 0.74, 0.86, DARK),
    part(1 - head * 0.6, 1 - head * 0.4, 1, 1, METAL, 'metal'),
    round(1 - head, 1, '#a4a9af', 'grille'),
  ]
}

// A half rack receiver with its two antennas up.
function wirelessReceiver(w, d, h) {
  const r = Math.min(w, d, h) * 0.02
  return [
    ...rackUnit(w, d, h * 0.45),
    ...[-1, 1].map(side => bar([side * w * 0.4, -d * 0.46, h * 0.3], [side * w * 0.46, -d * 0.46, h * 0.98], r, DARK)),
  ]
}

function audioInterface(w, d, h) {
  const foot = h * 0.06
  const body = h - foot
  const z = foot + body * 0.5
  const r = Math.min(w * 0.08, body * 0.3)
  const knob = (x, size, color) => bar([x * w, d * 0.44, z], [x * w, d / 2, z], r * size, color, color === METAL ? 'metal' : 'plain')
  return [
    box(0, -d * 0.04, z, w, d * 0.92, body, '#a33a33', 'metal'),
    box(0, d * 0.43, z, w * 0.97, d * 0.03, body * 0.92, DARK),
    ...[-1, 1].flatMap(sx => [-1, 1].map(sy => box(sx * w * 0.4, sy * d * 0.36, foot / 2, w * 0.06, d * 0.06, foot, DARK))),
    ...[-0.38, -0.12].map(x => bar([x * w, d * 0.44, z], [x * w, d * 0.47, z], r * 1.2, METAL, 'metal')),
    ...[-0.38, -0.12].map(x => bar([x * w, d * 0.46, z], [x * w, d * 0.48, z], r * 0.8, '#26282c')),
    ...[-0.25, 0.01].map(x => knob(x, 0.45, METAL)),
    knob(0.2, 1.1, METAL),
    knob(0.4, 0.5, '#6a6e74'),
  ]
}

function headphones(w, d, h) {
  const r = Math.min(w, h) * 0.035
  const thick = Math.min(d, h * 0.42)
  return [
    ...arc(1, [0, 0, h * 0.4], [w * 0.4, h * 0.6 - r], r, '#2b2d31', { from: 0, to: 180, pieces: 12 }),
    ...arc(1, [0, 0, h * 0.4], [w * 0.36, h * 0.55 - r], r * 0.9, '#4a4d52', { from: 35, to: 145, pieces: 8 }),
    ...[-1, 1].flatMap(side => [
      box(side * w * 0.42, 0, h * 0.36, w * 0.03, thick * 0.2, h * 0.2, METAL, 'metal'),
      ball(side * w * 0.38, 0, h * 0.25, w * 0.22, thick, h * 0.48, '#34373c'),
      ball(side * w * 0.3, 0, h * 0.25, w * 0.14, thick * 0.9, h * 0.42, DARK),
    ]),
  ]
}

function keyboard(w, d, h) {
  const deck = h * 0.7
  const white = clamp(Math.round(w / 2.4), 14, 52)
  const step = (w * 0.94) / white
  const out = [
    box(0, 0, deck / 2, w, d, deck, CABINET),
    box(0, -d * 0.26, (deck + h * 0.96) / 2, w, d * 0.46, h * 0.96 - deck, '#34373c'),
    box(0, d * 0.22, deck + h * 0.05, w * 0.94, d * 0.46, h * 0.1, '#e9edf2'),
    box(0, -d * 0.3, h * 0.97, w * 0.16, d * 0.2, h * 0.02, TOUCH, 'screen'),
    ...[-0.4, -0.34, -0.28, -0.22, 0.16, 0.22, 0.28].map(x => bar([x * w, -d * 0.3, h * 0.95], [x * w, -d * 0.3, h], Math.min(w * 0.012, d * 0.06), METAL, 'metal')),
  ]
  for (let i = 1; i < white; i += 1) {
    const x = -w * 0.47 + step * i
    out.push(box(x, d * 0.22, deck + h * 0.101, step * 0.08, d * 0.46, h * 0.006, '#6a6e74'))
    if (![0, 3].includes(i % 7)) out.push(box(x, d * 0.13, deck + h * 0.15, step * 0.55, d * 0.28, h * 0.12, DARK))
  }
  return out
}

function guitarAmp(w, d, h) {
  const top = h * 0.95
  const skin = clamp(d / 30, 0.2, 1.5)
  const corner = Math.min(w, d, h) * 0.09
  const knobs = [-0.36, -0.26, -0.16, -0.06, 0.04, 0.14, 0.24]
  return [
    box(0, -skin, top / 2, w * 0.99, d - 2 * skin, top * 0.99, CABINET),
    box(0, d / 2 - 1.5 * skin, top * 0.4, w * 0.9, skin, top * 0.7, '#6f6a5c', 'grille'),
    box(0, d / 2 - 1.5 * skin, top * 0.86, w * 0.9, skin, top * 0.14, '#c9b27a', 'metal'),
    ...knobs.map(x => bar([x * w, d / 2 - skin, top * 0.86], [x * w, d / 2, top * 0.86], Math.min(w * 0.03, top * 0.045), DARK)),
    box(w * 0.36, d / 2 - 0.7 * skin, top * 0.86, w * 0.03, skin * 0.8, top * 0.05, '#e0564a', 'screen'),
    ...[-1, 1].flatMap(sx => [-1, 1].flatMap(sy => [corner / 2, top - corner / 2].map(z => ball(sx * (w - corner) / 2, sy * (d - corner) / 2, z, corner, corner, corner, METAL, 'metal')))),
    ...[-1, 1].map(side => box(side * w * 0.15, 0, (top + h) / 2, w * 0.03, d * 0.1, h - top, METAL, 'metal')),
    box(0, 0, h * 0.99, w * 0.33, d * 0.1, h * 0.02, DARK),
  ]
}

// Seen from the audience: the bass drum in front, and the stool behind it.
function drumKit(w, d, h) {
  const size = Math.min(w, d)
  const tube = Math.min(size, h) * 0.008
  const drum = (x, y, z0, z1, r) => [
    bar([x * w, y * d, z0 * h], [x * w, y * d, z1 * h], r * size, '#a33a33'),
    ...[z0, z1].map(z => bar([x * w, y * d, (z - 0.012) * h], [x * w, y * d, (z + 0.012) * h], r * size * 1.04, METAL, 'metal')),
    bar([x * w, y * d, (z1 + 0.012) * h], [x * w, y * d, (z1 + 0.018) * h], r * size * 0.97, '#e9edf2'),
  ]
  const cymbal = (x, y, z, r) => [
    bar([x * w, y * d, 0], [x * w, y * d, (z + 0.03) * h], tube, METAL, 'metal'),
    bar([x * w, y * d, z * h], [x * w, y * d, (z + 0.02) * h], r * size, '#c9a23a', 'metal', r * size * 0.2),
    ...[90, 210, 330].map(angle => bar([x * w + Math.cos(angle * Math.PI / 180) * size * 0.08, y * d + Math.sin(angle * Math.PI / 180) * size * 0.08, tube], [x * w, y * d, h * 0.14], tube, METAL, 'metal')),
  ]
  const kick = Math.min(w * 0.17, h * 0.24)
  const across = (from, to, r, color, finish) => bar([0, from * d, kick], [0, to * d, kick], r * kick, color, finish)
  return [
    across(-0.02, 0.4, 0.95, '#a33a33'),
    ...[-0.02, 0.4].map(y => across(y - 0.015, y + 0.015, 1, METAL, 'metal')),
    across(0.415, 0.42, 0.93, '#e9edf2'),
    across(0.42, 0.425, 0.3, DARK),
    ...[-0.12, 0.12].flatMap(x => drum(x, 0.08, 0.55, 0.7, 0.1)),
    bar([0, d * 0.08, 2 * kick * 0.95], [0, d * 0.08, h * 0.62], tube * 2, METAL, 'metal'),
    bar([-w * 0.12, d * 0.08, h * 0.6], [w * 0.12, d * 0.08, h * 0.6], tube * 1.5, METAL, 'metal'),
    ...drum(0.3, -0.16, 0.16, 0.46, 0.13),
    ...[60, 180, 300].map(angle => [w * 0.3 + Math.cos(angle * Math.PI / 180) * size * 0.13, -d * 0.16 + Math.sin(angle * Math.PI / 180) * size * 0.13]).map(([x, y]) => bar([x, y, 0], [x, y, h * 0.3], tube, METAL, 'metal')),
    ...drum(-0.26, -0.18, 0.4, 0.5, 0.11),
    bar([-w * 0.26, -d * 0.18, 0], [-w * 0.26, -d * 0.18, h * 0.4], tube * 2, METAL, 'metal'),
    ...cymbal(-0.34, 0.12, 0.9, 0.14), ...cymbal(0.34, 0.12, 0.95, 0.15), ...cymbal(-0.38, -0.3, 0.62, 0.11),
    bar([0, -d * 0.38, 0], [0, -d * 0.38, h * 0.36], tube * 2.5, METAL, 'metal'),
    bar([0, -d * 0.38, h * 0.36], [0, -d * 0.38, h * 0.42], size * 0.1, DARK),
  ]
}

function twoWayRadio(w, d, h) {
  const body = h * 0.62
  const r = Math.min(w * 0.12, d * 0.3)
  return [
    box(0, 0, body / 2, w * 0.92, d * 0.86, body, '#2b2d31'),
    box(0, d * 0.44, body * 0.3, w * 0.7, d * 0.03, body * 0.42, '#4a4d52', 'grille'),
    box(0, d * 0.44, body * 0.72, w * 0.62, d * 0.03, body * 0.22, TOUCH, 'screen'),
    box(-w * 0.48, 0, body * 0.66, w * 0.04, d * 0.4, body * 0.26, '#d9822b'), // push to talk
    bar([-w * 0.28, 0, body], [-w * 0.28, 0, h], r, DARK, 'plain', r * 0.7),
    bar([w * 0.24, 0, body], [w * 0.24, 0, body + h * 0.06], r, '#6a6e74'),
  ]
}

// A floor monitor: its grille leans back towards whoever stands in front of it.
function stageMonitor(w, d, h) {
  const face = [[d * 0.5, h * 0.2], [-d * 0.2, h]]
  const skin = Math.min(d, h) * 0.03
  const lay = slope(...face)
  const inner = ([y, z]) => [y, z - skin * 1.5]
  return [
    wedge(0, w, [[-d * 0.42, 0], [d * 0.5, 0], inner(face[0]), inner(face[1])], CABINET),
    ...[-1, 1].map(side => wedge(side * w * 0.485, w * 0.03, [[-d * 0.42, 0], [d * 0.5, 0], ...face], CABINET)),
    lay(0, w * 0.93, 0.03, 0.97, skin * 0.4, skin, '#4a4d52', 'grille'),
    lay(0, w * 0.14, 0.06, 0.11, 0, skin, METAL, 'metal'),
  ]
}

// One element of a line array: narrower at the back, with the rigging on its sides.
function lineArray(w, d, h) {
  const skin = clamp(d / 30, 0.2, 1.5)
  const face = d / 2 - skin
  const wide = w * 0.94
  return [
    wedge(0, wide, [[-d / 2, h * 0.16], [face, 0], [face, h], [-d / 2, h * 0.84]], CABINET),
    ...[-1, 1].map(side => box(side * wide * 0.33, d / 2 - skin / 2, h / 2, wide * 0.31, skin, h * 0.9, '#4a4d52', 'grille')),
    box(0, d / 2 - skin * 0.6, h / 2, wide * 0.3, skin * 0.8, h * 0.94, DARK), // the horn
    ...[-0.1, 0, 0.1].map(at => box(at * wide, d / 2 - skin * 0.5, h / 2, wide * 0.02, skin, h * 0.94, '#5a5e64')),
    ...[-1, 1].flatMap(side => [
      box(side * (w - w * 0.03) / 2, d * 0.32, h / 2, w * 0.03, d * 0.12, h, METAL, 'metal'),
      box(side * (w - w * 0.03) / 2, -d * 0.3, h / 2, w * 0.03, d * 0.1, h * 0.76, METAL, 'metal'),
      box(side * (w - w * 0.03) / 2, 0, h / 2, w * 0.03, d * 0.6, h * 0.14, METAL, 'metal'),
    ]),
  ]
}

function stageBox(w, d, h) {
  const skin = clamp(d / 40, 0.1, 0.6)
  const bumper = Math.min(w * 0.05, 3)
  const face = d * 0.46
  const out = [
    box(0, -d * 0.02, h / 2, w - 2 * bumper, d * 0.96 - 2 * skin, h * 0.94, '#3a3d42', 'metal'),
    ...[-1, 1].map(side => box(side * (w - bumper) / 2, 0, h / 2, bumper, d, h, DARK)),
  ]
  const across = clamp(Math.round((w * 0.88) / 4.2), 3, 12)
  const rows = clamp(Math.round((h * 0.9) / 4.6), 1, 4)
  const step = [(w * 0.88) / across, (h * 0.88) / rows]
  const r = Math.min(...step) * 0.4
  const front = d * 0.46 - skin
  for (let i = 0; i < across; i += 1) {
    for (let j = 0; j < rows; j += 1) {
      const x = -w * 0.44 + step[0] * (i + 0.5)
      const z = h * 0.06 + step[1] * (j + 0.5)
      out.push(bar([x, front, z], [x, front + skin * 0.6, z], r, METAL, 'metal'), bar([x, front + skin * 0.6, z], [x, face + skin * 0.2, z], r * 0.72, j === 0 && rows > 1 ? '#2563a8' : DARK))
    }
  }
  return out
}

function screen(w, d, h) {
  const thick = Math.min(d, w * 0.08)
  const stand = d > thick * 1.8 ? h * 0.12 : 0
  const panel = h - stand
  const out = [
    box(0, 0, stand + panel / 2, w, thick * 0.96, panel, DARK),
    box(0, thick * 0.47, stand + panel / 2, w * 0.96, thick * 0.06, panel * 0.93, '#31506e', 'screen'),
  ]
  if (stand) out.push(box(0, 0, h * 0.01, w * 0.45, d, h * 0.02, DARK), box(0, 0, stand / 2, w * 0.08, thick * 0.5, stand, DARK))
  return out
}

function rackUnit(w, d, h) {
  const face = clamp(d / 40, 0.2, 1)
  return [
    box(0, -face, h / 2, w * 0.91, d - 2 * face, h * 0.96, '#3a3d42', 'metal'),
    box(0, d / 2 - 1.5 * face, h / 2, w, face, h, DARK),
    box(-w * 0.1, d / 2 - 0.8 * face, h / 2, w * 0.22, face * 0.5, h * 0.5, '#5b8fc7', 'screen'),
    ...[0.12, 0.2, 0.28, 0.36].map(at => bar([at * w, d / 2 - face, h / 2], [at * w, d / 2, h / 2], Math.min(h * 0.25, w * 0.028), METAL, 'metal')),
    ...[-1, 1].map(side => box(side * w * 0.44, d / 2 - face / 2, h / 2, w * 0.02, face, h * 0.7, METAL, 'metal')),
  ]
}

function projector(w, d, h) {
  const foot = h * 0.06
  const body = h * 0.9
  const r = Math.min(w * 0.16, body * 0.38)
  const x = w * 0.16
  const z = foot + body * 0.5
  return [
    box(0, -d * 0.05, foot + body / 2, w, d * 0.9, body, '#d5d9de'),
    ...[-1, 1].flatMap(sx => [-1, 1].map(sy => box(sx * w * 0.4, sy * d * 0.36, foot / 2, w * 0.06, d * 0.06, foot, DARK))),
    bar([x, d * 0.38, z], [x, d * 0.46, z], r * 1.15, '#3a3d42'),
    bar([x, d * 0.46, z], [x, d * 0.49, z], r, DARK),
    bar([x, d * 0.49, z], [x, d * 0.5, z], r * 0.8, LENS, 'screen'),
    ...[0.28, 0.42, 0.56, 0.7].map(at => box(-w * 0.25, d * 0.402, foot + body * at, w * 0.36, d * 0.01, body * 0.06, '#6a6e74')),
    box(-w * 0.2, -d * 0.25, foot + body + h * 0.01, w * 0.3, d * 0.16, h * 0.02, '#3a3d42'),
  ]
}

// A sloping panel with rows of lit keys and a T-bar.
function videoSwitcher(w, d, h) {
  const face = [[d * 0.5, h * 0.3], [-d * 0.44, h * 0.7]]
  const lay = slope(...face)
  const thin = Math.min(d, h) * 0.03
  const lower = ([y, z]) => [y, z - thin * 2]
  const out = [
    wedge(0, w * 0.96, [[-d * 0.5, 0], [d * 0.5, 0], lower(face[0]), lower(face[1])], CABINET),
    lay(0, w * 0.96, 0.03, 0.96, thin * 1.5, thin, '#34373c'),
    ...[-1, 1].map(side => wedge(side * w * 0.49, w * 0.02, [[-d * 0.5, 0], [d * 0.5, 0], ...face], '#4a4d52')),
    lay(-w * 0.14, w * 0.6, 0.8, 0.94, thin, thin, '#31506e', 'screen'),
    lay(w * 0.36, w * 0.03, 0.16, 0.74, thin, thin, DARK),
    bar([w * 0.36, 0, h * 0.44], [w * 0.36, 0, h * 0.94], Math.min(w * 0.01, h * 0.05), METAL, 'metal'),
    bar([w * 0.29, 0, h * 0.95], [w * 0.43, 0, h * 0.95], Math.min(d, h) * 0.05, DARK),
  ]
  const keys = clamp(Math.round((w * 0.66) / 3), 6, 16)
  const step = (w * 0.66) / keys
  for (const [from, lit, color] of [[0.1, 1, '#58b36b'], [0.32, 3, '#e0564a'], [0.54, 5, TOUCH]]) {
    for (let i = 0; i < keys; i += 1) out.push(lay(-w * 0.44 + step * (i + 0.5), step * 0.76, from, from + 0.16, thin * 0.2, thin * 1.4, i === lit ? color : '#8b9097', i === lit ? 'screen' : 'plain'))
  }
  return out
}

// A small metal box with sockets: a video converter, a DI box or an adapter.
function converter(w, d, h) {
  const r = Math.min(w * 0.14, h * 0.28)
  const z = h * 0.52
  const socket = (x, side) => [
    bar([x * w, side * d * 0.4, z], [x * w, side * d * 0.485, z], r, METAL, 'metal'),
    bar([x * w, side * d * 0.48, z], [x * w, side * d * 0.5, z], r * 0.6, DARK),
  ]
  return [
    box(0, 0, h * 0.5, w * 0.94, d * 0.8, h * 0.94, '#3f6fb0', 'metal'),
    ...[-1, 1].map(side => box(side * w * 0.47, 0, h * 0.5, w * 0.06, d * 0.88, h, DARK)),
    ...socket(-0.24, 1), ...socket(0.1, 1), ...socket(-0.2, -1), ...socket(0.2, -1),
    box(w * 0.32, d * 0.405, z, w * 0.06, d * 0.02, h * 0.12, '#58b36b', 'screen'),
    box(0, 0, h * 0.975, w * 0.6, d * 0.4, h * 0.02, '#d5d9de'),
  ]
}

function camera(w, d, h) {
  const z = h * 0.42
  const r = Math.min(w * 0.36, h * 0.24)
  const tube = (from, to, size, color, finish, end = size) => bar([0, from * d, z], [0, to * d, z], size * r, color, finish, end * r)
  return [
    box(0, -d * 0.12, h * 0.4, w * 0.62, d * 0.46, h * 0.52, CABINET),
    box(0, -d * 0.4, h * 0.4, w * 0.5, d * 0.14, h * 0.4, '#4a4d52'), // battery
    box(0, -d * 0.05, h * 0.09, w * 0.5, d * 0.4, h * 0.1, DARK), // shoulder rest
    tube(0.1, 0.32, 0.8, '#34373c'),
    tube(0.15, 0.19, 0.9, METAL, 'metal'),
    tube(0.25, 0.29, 0.9, '#6a6e74'),
    tube(0.32, 0.46, 0.85, DARK, 'plain', 1),
    tube(0.46, 0.465, 0.8, LENS, 'screen'),
    ...[-0.24, 0.04].map(at => box(0, at * d, h * 0.76, w * 0.1, d * 0.05, h * 0.22, DARK)),
    box(0, -d * 0.08, h * 0.88, w * 0.14, d * 0.46, h * 0.08, DARK), // handle
    bar([0, d * 0.16, h * 0.96], [0, d * 0.34, h * 0.96], Math.min(w * 0.06, h * 0.04), '#6a6e74', 'grille'), // microphone
    box(0, d * 0.13, h * 0.94, w * 0.08, d * 0.06, h * 0.06, DARK),
    box(-w * 0.38, d * 0.02, h * 0.66, w * 0.24, d * 0.14, h * 0.16, DARK), // viewfinder
    box(-w * 0.38, -d * 0.055, h * 0.66, w * 0.2, d * 0.01, h * 0.12, TOUCH, 'screen'),
    box(w * 0.312, -d * 0.12, h * 0.44, w * 0.01, d * 0.2, h * 0.2, TOUCH, 'screen'),
  ]
}

// One cabinet of an LED wall: square modules with a picture on them, and a frame behind.
function ledPanel(w, d, h) {
  const skin = clamp(d * 0.25, 0.2, 2)
  const edge = Math.min(w, h) * 0.06
  const out = [
    box(0, d / 2 - skin, h / 2, w, skin, h, DARK),
    ...[-1, 1].map(side => box(side * (w - edge) / 2, -skin, h / 2, edge, d - 2 * skin, h, '#3a3d42', 'metal')),
    ...[edge / 2, h - edge / 2].map(z => box(0, -skin, z, w, d - 2 * skin, edge, '#3a3d42', 'metal')),
    box(0, -skin / 2, h / 2, w * 0.4, d - 3 * skin, h * 0.4, '#4a4d52'),
    box(0, -d / 2 + skin * 0.6, h / 2, w * 0.12, skin * 0.4, h * 0.2, METAL, 'metal'),
  ]
  const across = clamp(Math.round((w / Math.min(w, h)) * 2), 2, 6)
  const rows = clamp(Math.round((h / Math.min(w, h)) * 2), 2, 6)
  const colors = ['#2f5f9e', '#3f7fc0', '#5a5fb8', '#7f56b0', '#b0559a', '#d0637a']
  for (let i = 0; i < across; i += 1) {
    for (let j = 0; j < rows; j += 1) {
      out.push(box(-w / 2 + (w * (i + 0.5)) / across, d / 2 - skin * 0.3, (h * (j + 0.5)) / rows, (w / across) * 0.98, skin * 0.4, (h / rows) * 0.98, colors[(i + j) % colors.length], 'screen'))
    }
  }
  return out
}

// Drawn open when its height leaves room for the screen, and closed when it is flat.
function laptop(w, d, h) {
  if (h < d * 0.3) {
    return [
      box(0, 0, h * 0.24, w, d, h * 0.48, '#8b9097', 'metal'),
      box(0, 0, h * 0.5, w * 0.99, d * 0.98, h * 0.05, DARK),
      box(0, 0, h * 0.76, w, d, h * 0.48, '#a4a9af', 'metal'),
      box(0, 0, h * 0.99, w * 0.12, d * 0.12, h * 0.02, '#e3e7eb'),
    ]
  }
  const thick = Math.min(h * 0.07, d * 0.07)
  const lid = slope([-d * 0.36, thick], [-d * 0.5 + thick, h])
  const out = [
    box(0, 0, thick * 0.45, w, d, thick * 0.9, '#a4a9af', 'metal'),
    box(0, d * 0.3, thick * 0.92, w * 0.32, d * 0.24, thick * 0.1, '#8b9097'),
    wedge(0, w, [[-d * 0.5, thick * 0.9], [-d * 0.36 - thick * 0.4, thick * 0.9], [-d * 0.5 + thick * 0.6, h], [-d * 0.5, h]], '#8b9097', 'metal'),
    lid(0, w * 0.94, 0.06, 0.95, thick * 0.3, thick * 0.3, '#31506e', 'screen'),
  ]
  for (let row = 0; row < 4; row += 1) for (let i = 0; i < 10; i += 1) out.push(box(w * (-0.405 + i * 0.09), d * (-0.24 + row * 0.11), thick * 0.95, w * 0.075, d * 0.085, thick * 0.1, DARK))
  return out
}

// A stage deck: plywood in an aluminium frame, on legs when it is higher than a deck is thick.
function stageDeck(w, d, h) {
  const frame = Math.min(h, clamp(Math.min(w, d) * 0.1, 0.5, 9))
  const top = frame * 0.2
  const rail = Math.min(w, d) * 0.04
  const legs = h - frame
  const out = [
    box(0, 0, h - top / 2, w - rail, d - rail, top, '#6f5a45', 'laminate'),
    ...[-1, 1].map(side => box(0, side * (d - rail) / 2, h - frame / 2, w, rail, frame, METAL, 'metal')),
    ...[-1, 1].map(side => box(side * (w - rail) / 2, 0, h - frame / 2, rail, d, frame, METAL, 'metal')),
    ...[-0.25, 0, 0.25].map(at => box(at * w, 0, h - frame * 0.6, rail * 0.6, d - rail, frame * 0.6, METAL, 'metal')),
  ]
  if (legs > frame * 0.5) {
    const r = Math.min(rail * 0.7, 3)
    for (const sx of [-1, 1]) for (const sy of [-1, 1]) out.push(bar([sx * (w / 2 - rail - r), sy * (d / 2 - rail - r), 0], [sx * (w / 2 - rail - r), sy * (d / 2 - rail - r), h - top], r, METAL, 'metal'))
  }
  return out
}

function barrier(w, d, h) {
  const r = Math.min(w * 0.03, h * 0.03, d * 0.4, 2.2)
  const x = w / 2 - r
  const low = h * 0.14
  const out = [
    bar([-w / 2, 0, h - r], [w / 2, 0, h - r], r, METAL, 'metal'),
    bar([-w / 2, 0, low], [w / 2, 0, low], r, METAL, 'metal'),
  ]
  for (const side of [-1, 1]) out.push(bar([side * x, 0, r], [side * x, 0, h - r], r, METAL, 'metal'))
  for (const side of [-1, 1]) out.push(bar([side * w * 0.36, -d / 2, r], [side * w * 0.36, d / 2, r], r, METAL, 'metal'), bar([side * w * 0.36, 0, r], [side * w * 0.36, 0, low], r, METAL, 'metal'))
  const count = clamp(Math.round(w / 12), 3, 20)
  for (let i = 1; i < count; i += 1) out.push(bar([-x + (2 * x * i) / count, 0, low], [-x + (2 * x * i) / count, 0, h - r], r * 0.45, METAL, 'metal'))
  return out
}

function chainHoist(w, d, h) {
  const r = Math.min(d * 0.42, h * 0.2)
  const z = h * 0.62
  const link = Math.min(w, d) * 0.02
  const hook = (from, to) => [
    bar([0, 0, from], [0, 0, to], link * 2.5, METAL, 'metal'),
    ball(0, 0, (from + to) / 2, link * 9, link * 5, Math.abs(to - from) * 0.5, '#d9822b'),
  ]
  return [
    bar([-w * 0.5, 0, z], [-w * 0.44, 0, z], r * 0.8, DARK, 'plain', r * 0.95),
    bar([-w * 0.44, 0, z], [-w * 0.08, 0, z], r * 0.95, '#d9a21b'),
    ...[-0.38, -0.3, -0.22, -0.14].map(at => bar([at * w, 0, z], [(at + 0.02) * w, 0, z], r, '#b98a14')), // cooling fins
    box(w * 0.05, 0, z, w * 0.26, r * 2, r * 2, '#3a3d42'),
    bar([w * 0.18, 0, z], [w * 0.5, 0, z], r * 0.8, '#d9a21b'),
    ...hook(z + r, h),
    ...[-0.03, 0.03].map(at => bar([at * w, 0, h * 0.12], [at * w, 0, z - r * 0.9], link, METAL, 'metal')),
    ...hook(0, h * 0.14),
    bar([w * 0.24, 0, h * 0.14], [w * 0.24, 0, z - r * 0.7], Math.min(w * 0.12, d * 0.3), DARK, 'plain', Math.min(w * 0.16, d * 0.4)), // chain bag
  ]
}

// Around a tube: two half rings with the bolt that closes them and the one that holds the lamp.
function pipeClamp(w, d, h) {
  const r = Math.min(w, h) * 0.06
  const wide = Math.min(d * 0.5 - r, r * 2)
  const thick = Math.min(d, w * 0.3)
  const z = h * 0.64
  return [
    ...[-1, 0, 1].flatMap(y => arc(1, [0, y * Math.max(wide, d * 0.05), z], [w * 0.32, h * 0.29], Math.min(r, d * 0.3), METAL, { finish: 'metal' })),
    box(w * 0.42, 0, z, w * 0.12, thick * 0.9, h * 0.16, METAL, 'metal'),
    box(-w * 0.42, 0, z, w * 0.12, thick * 0.9, h * 0.16, METAL, 'metal'),
    bar([w * 0.42, 0, h * 0.42], [w * 0.42, 0, h * 0.82], Math.min(w * 0.03, thick * 0.3), DARK),
    box(w * 0.42, 0, h * 0.84, w * 0.14, thick * 0.3, h * 0.08, DARK),
    box(0, 0, h * 0.26, w * 0.3, thick, h * 0.12, METAL, 'metal'),
    bar([0, 0, 0], [0, 0, h * 0.24], Math.min(w * 0.05, thick * 0.4), '#8b9097', 'metal'),
    bar([0, 0, h * 0.05], [0, 0, h * 0.11], Math.min(w * 0.11, d * 0.5), DARK),
  ]
}

function shackle(w, d, h) {
  const r = Math.min(w * 0.08, d * 0.35, h * 0.08)
  const pin = h * 0.02 + Math.min(d * 0.5, h * 0.14, w * 0.14)
  const eye = pin - h * 0.02
  const legs = w * 0.3
  const middle = h * 0.58
  return [
    ...arc(1, [0, 0, middle], [w * 0.4, h * 0.42 - r], r, METAL, { from: -35, to: 215, pieces: 14, finish: 'metal' }),
    ...[-1, 1].flatMap(side => [
      bar([side * w * 0.4 * Math.cos(35 * Math.PI / 180), 0, middle - (h * 0.42 - r) * Math.sin(35 * Math.PI / 180)], [side * legs, 0, pin], r, METAL, 'metal'),
      bar([side * (legs - w * 0.05), 0, pin], [side * (legs + w * 0.05), 0, pin], eye, METAL, 'metal'),
    ]),
    bar([-w * 0.42, 0, pin], [w * 0.42, 0, pin], eye * 0.55, '#d9822b'),
    bar([w * 0.42, 0, pin], [w * 0.5, 0, pin], eye * 0.9, '#d9822b'),
  ]
}

// A leg for a deck, with its foot, or any loose tube.
function stageLeg(w, d, h) {
  const { part } = lengthwise(w, d, h)
  return [
    part(0, 0.03, 1, 1, DARK),
    part(0.03, 0.97, 0.8, 0.8, METAL, 'metal'),
    ...[0.2, 0.8].map(at => part(at, at + 0.03, 0.92, 0.92, '#8b9097', 'metal')),
    part(0.97, 1, 0.7, 0.7, DARK),
  ]
}

function drape(w, d, h) {
  const pipe = Math.min(w, d, h) * 0.05
  const folds = clamp(Math.round(w / 12), 6, 26)
  const step = (w * 0.92) / folds
  const r = Math.min(step * 0.62, d * 0.22)
  const cloth = '#7a2633'
  const out = [
    ...[-1, 1].flatMap(side => [
      box(side * w * 0.45, 0, h * 0.01, w * 0.1, d, h * 0.02, DARK),
      bar([side * (w / 2 - pipe), 0, h * 0.02], [side * (w / 2 - pipe), 0, h], pipe, METAL, 'metal'),
    ]),
    bar([-w / 2 + pipe, 0, h - 2 * pipe], [w / 2 - pipe, 0, h - 2 * pipe], pipe, METAL, 'metal'),
    box(0, 0, h * 0.5, w * 0.92, d * 0.06, h * 0.92, cloth),
  ]
  for (let i = 0; i < folds; i += 1) out.push(bar([-w * 0.46 + step * (i + 0.5), 0, h * 0.03], [-w * 0.46 + step * (i + 0.5), 0, h * 0.95], r, i % 2 ? cloth : '#672030', 'plain', r * 0.8))
  return out
}

function table(w, d, h) {
  const top = Math.min(h * 0.08, 4)
  const r = Math.min(w, d) * 0.02
  const x = w * 0.42
  const y = d * 0.4
  return [
    box(0, 0, h - top / 2, w, d, top, '#b99c74', 'laminate'),
    box(0, 0, h - top * 1.2, w * 0.94, d * 0.9, top * 0.4, '#4a4d52'),
    ...[-1, 1].flatMap(sx => [
      ...[-1, 1].map(sy => bar([sx * x, sy * y, 0], [sx * x, sy * y, h - top], r, METAL, 'metal')),
      bar([sx * x, -y, h * 0.2], [sx * x, y, h * 0.2], r * 0.8, METAL, 'metal'),
      bar([sx * x, 0, h * 0.2], [sx * w * 0.16, 0, h - top * 1.2], r * 0.7, METAL, 'metal'),
    ]),
  ]
}

// It faces the front, so its back is behind.
function chair(w, d, h) {
  const r = Math.min(w, d) * 0.03
  const seat = h * 0.52
  const x = w * 0.5 - r
  const y = d * 0.5 - r
  return [
    box(0, d * 0.03, seat, w * 0.9, d * 0.9, h * 0.06, '#34506e'),
    box(0, -d * 0.44, h * 0.8, w * 0.86, d * 0.06, h * 0.34, '#34506e'),
    ...[-1, 1].flatMap(side => [
      bar([side * x, -y, 0], [side * x, -y, h], r, METAL, 'metal'),
      bar([side * x, y, 0], [side * x, y, seat], r, METAL, 'metal'),
      bar([side * x, -y, seat - h * 0.04], [side * x, y, seat - h * 0.04], r, METAL, 'metal'),
    ]),
    bar([-x, -y, h * 0.2], [x, -y, h * 0.2], r * 0.7, METAL, 'metal'),
    bar([-x, y, h * 0.2], [x, y, h * 0.2], r * 0.7, METAL, 'metal'),
  ]
}

function ladder(w, d, h) {
  const r = Math.min(w, d, h) * 0.035
  const rail = (side, front, t) => [side * (w * 0.5 - r - t * w * 0.08), front * (d * 0.5 - r - t * (d * 0.44 - r)), r + t * (h * 0.95 - 2 * r)]
  const steps = clamp(Math.round(h / 28), 3, 10)
  const out = [box(0, 0, h * 0.97, w * 0.84, Math.min(d, w) * 0.24, h * 0.06, '#c23b34')]
  for (const front of [1, -1]) {
    for (const side of [-1, 1]) out.push(bar(rail(side, front, 0), rail(side, front, 1), r, METAL, 'metal'))
    for (let i = 1; i < steps; i += front > 0 ? 1 : 2) {
      const [left, right] = [-1, 1].map(side => rail(side, front, i / steps))
      if (front > 0) out.push(box(0, left[1], left[2], right[0] - left[0], Math.min(d * 0.1, r * 4), r, '#8b9097', 'metal'))
      else out.push(bar(left, right, r * 0.7, METAL, 'metal'))
    }
  }
  return out
}

// Short bars along a circle or a part of it. `flat` is the axis it lies across, reach its radius
// along the two others, and from and to are in degrees.
function arc(flat, middle, reach, r, color, { from = 0, to = 360, pieces = 18, finish = 'plain' } = {}) {
  const [a, b] = [0, 1, 2].filter(axis => axis !== flat)
  const at = (i) => {
    const angle = ((from + ((to - from) * i) / pieces) * Math.PI) / 180
    const p = [...middle]
    p[a] += Math.cos(angle) * reach[0]
    p[b] += Math.sin(angle) * reach[1]
    return p
  }
  return Array.from({ length: pieces }, (_, i) => bar(at(i), at(i + 1), r, color, finish))
}

// A coiled cable, lying across its thinnest side and tied together in two places.
function cableCoil(w, d, h) {
  const size = [w, d, h]
  const flat = size.lastIndexOf(Math.min(...size))
  const [a, b] = [0, 1, 2].filter(axis => axis !== flat)
  const layers = 3
  const r = Math.min(size[flat] / (2 * layers), Math.min(size[a], size[b]) * 0.06)
  const step = (size[flat] - 2 * r) / (layers - 1)
  const out = []
  for (let layer = 0; layer < layers; layer += 1) {
    const middle = [0, 0, h / 2]
    middle[flat] += -size[flat] / 2 + r + step * layer
    // Each turn lies a little differently, as they do.
    for (const inward of [layer % 2 ? 0.7 : 0, 2.3 + layer * 0.3]) {
      out.push(...arc(flat, middle, [size[a] / 2 - r * (1 + inward), size[b] / 2 - r * (1 + inward)], r, inward > 1 ? '#26282c' : '#33363b'))
    }
  }
  for (const side of [-1, 1]) {
    const at = [0, 0, h / 2]
    at[a] = side * (size[a] / 2 - r * 2.4)
    const across = [0, 0, 0]
    across[a] = r * 4.7
    across[b] = Math.min(size[b] * 0.08, r * 3)
    across[flat] = size[flat]
    out.push(box(...at, ...across, '#d9822b'))
  }
  return out
}

function cableReel(w, d, h) {
  const r = Math.min(d * 0.46, h * 0.4)
  const z = h * 0.08 + r
  const tube = Math.min(w, d, h) * 0.035
  const disc = (from, to, size, color, finish) => bar([from * w, 0, z], [to * w, 0, z], size * r, color, finish)
  return [
    disc(-0.32, -0.26, 1, '#d9822b'),
    disc(0.26, 0.32, 1, '#d9822b'),
    disc(-0.26, 0.26, 0.78, DARK),
    ...[-0.2, -0.1, 0, 0.1, 0.2].map(at => disc(at - 0.035, at + 0.035, 0.84, '#33363b')),
    disc(0.32, 0.36, 0.5, '#3a3d42'),
    ...[[0, 0.25], [-0.22, -0.13], [0.22, -0.13]].map(([y, up]) => bar([w * 0.36, y * r, z + up * r], [w * 0.38, y * r, z + up * r], r * 0.14, TOUCH)), // sockets
    disc(-0.42, 0.42, 0.1, METAL, 'metal'),
    // The frame it turns in, with the handle on top.
    ...[-1, 1].flatMap(side => [
      bar([side * w * 0.42, -d / 2 + tube, tube], [side * w * 0.42, d / 2 - tube, tube], tube, METAL, 'metal'),
      bar([side * w * 0.42, -d * 0.4, tube], [side * w * 0.42, 0, h - tube], tube, METAL, 'metal'),
      bar([side * w * 0.42, d * 0.4, tube], [side * w * 0.42, 0, h - tube], tube, METAL, 'metal'),
    ]),
    bar([-w * 0.45, 0, h - tube], [w * 0.45, 0, h - tube], tube, METAL, 'metal'),
    bar([-w * 0.16, 0, h - tube * 1.1], [w * 0.16, 0, h - tube * 1.1], tube * 1.1, DARK),
  ]
}

// An engine in a tube frame, with its tank on top and the sockets in front.
function generator(w, d, h) {
  const r = Math.min(w, d, h) * 0.03
  const x = w * 0.5 - r
  const y = d * 0.5 - r
  const low = h * 0.08
  const out = [
    box(-w * 0.1, -d * 0.04, h * 0.36, w * 0.62, d * 0.62, h * 0.46, '#34373c'),
    ...[-0.34, -0.26, -0.18, -0.1].map(at => box(at * w, d * 0.275, h * 0.36, w * 0.03, d * 0.03, h * 0.36, '#6a6e74', 'metal')),
    bar([w * 0.22, 0, h * 0.34], [w * 0.42, 0, h * 0.34], Math.min(d * 0.26, h * 0.2), '#8b9097', 'metal'),
    box(0, 0, h * 0.78, w * 0.84, d * 0.78, h * 0.24, '#c23b34'),
    bar([-w * 0.2, 0, h * 0.9], [-w * 0.2, 0, h * 0.94], Math.min(w, d) * 0.08, DARK), // fuel cap
    box(w * 0.14, d * 0.36, h * 0.44, w * 0.42, d * 0.1, h * 0.34, '#d5d9de'),
    ...[0.04, 0.16, 0.28].map(at => bar([at * w, d * 0.4, h * 0.38], [at * w, d * 0.44, h * 0.38], Math.min(w * 0.045, h * 0.07), '#2f6fb5')),
    box(w * 0.14, d * 0.415, h * 0.54, w * 0.2, d * 0.02, h * 0.08, TOUCH, 'screen'),
  ]
  for (const sy of [-1, 1]) {
    for (const z of [low, h - r]) out.push(bar([-x, sy * y, z], [x, sy * y, z], r, DARK))
    for (const sx of [-1, 1]) out.push(bar([sx * x, sy * y, 0], [sx * x, sy * y, h - r], r, DARK))
  }
  for (const sx of [-1, 1]) for (const z of [low, h - r]) out.push(bar([sx * x, -y, z], [sx * x, y, z], r, DARK))
  return out
}

function battery(w, d, h) {
  const { part } = lengthwise(w, d, h)
  return [
    part(0, 0.03, 0.9, 0.9, METAL, 'metal'),
    part(0.03, 0.66, 1, 1, '#2b2d31'),
    part(0.66, 0.93, 1, 1, '#c07a3a', 'metal'),
    part(0.93, 0.95, 0.9, 0.9, METAL, 'metal'),
    part(0.95, 1, 0.35, 0.35, METAL, 'metal'),
  ]
}

function toolbox(w, d, h) {
  const body = h * 0.8
  const red = '#c23b34'
  return [
    box(0, 0, body * 0.35, w, d * 0.94, body * 0.7, red),
    box(0, 0, body * 0.7, w * 0.99, d * 0.92, body * 0.04, DARK),
    wedge(0, w, [[-d * 0.47, body * 0.72], [d * 0.47, body * 0.72], [d * 0.36, body], [-d * 0.36, body]], red),
    ...[-0.3, 0.3].flatMap(x => [
      box(x * w, d * 0.48, body * 0.66, w * 0.08, d * 0.04, body * 0.2, METAL, 'metal'),
      box(x * w * 0.7, 0, (body + h) / 2, w * 0.04, d * 0.1, h - body, METAL, 'metal'),
    ]),
    bar([-w * 0.25, 0, h * 0.955], [w * 0.25, 0, h * 0.955], Math.min(d * 0.1, h * 0.045), DARK),
  ]
}

// A roll of tape lies on its side, across its thinnest direction.
function tapeRoll(w, d, h) {
  const { disc } = flatRound(w, d, h)
  return [disc(0.02, 0.98, 1, '#34373c'), disc(0.01, 0.99, 0.66, '#c9a26a'), disc(0, 1, 0.58, DARK)]
}

function flatRound(w, d, h) {
  const size = [w, d, h]
  const flat = size.lastIndexOf(Math.min(...size))
  const r = Math.min(...size.filter((_, axis) => axis !== flat)) / 2
  const at = t => [0, 0, h / 2].map((v, axis) => (axis === flat ? v + (t - 0.5) * size[flat] : v))
  return { r, disc: (from, to, share, color, finish, end = share) => bar(at(from), at(to), r * share, color, finish, r * end) }
}

// Dance floor, carpet, foil or colour filter on a tube.
function roll(w, d, h) {
  const { part } = lengthwise(w, d, h)
  return [
    part(0.01, 0.99, 0.95, 0.95, '#4a4e55'),
    part(0, 1, 0.32, 0.32, '#c9a26a'),
    ...[0.2, 0.77].map(at => part(at, at + 0.03, 1, 1, '#d9822b')),
  ]
}

// Two rows of network ports in a rack panel.
function networkSwitch(w, d, h) {
  const face = clamp(d / 40, 0.2, 1)
  const front = d / 2 - face
  const out = [
    box(0, -face, h / 2, w * 0.91, d - 2 * face, h * 0.96, '#3a3d42', 'metal'),
    box(0, front - face * 0.5, h / 2, w, face, h, '#26282c'),
    box(-w * 0.4, front + face * 0.1, h * 0.5, w * 0.05, face * 0.4, h * 0.4, TOUCH, 'screen'),
  ]
  const ports = clamp(Math.round((w * 0.74) / 1.9), 6, 24)
  const step = (w * 0.74) / ports
  for (let i = 0; i < ports; i += 1) {
    const x = -w * 0.34 + step * (i + 0.5)
    for (const z of [0.28, 0.66]) {
      out.push(box(x, front + face * 0.2, h * z, step * 0.8, face * 0.6, h * 0.28, '#8b9097', 'metal'), box(x, front + face * 0.5, h * z, step * 0.56, face * 0.3, h * 0.18, DARK))
      if ((i * 3 + (z > 0.5 ? 1 : 0)) % 4) out.push(box(x, front + face * 0.4, h * (z + 0.17), step * 0.3, face * 0.4, h * 0.04, '#58b36b', 'screen'))
    }
  }
  return out
}

function accessPoint(w, d, h) {
  const { disc } = flatRound(w, d, h)
  return [
    disc(0, 0.25, 0.8, '#8b9097'),
    disc(0.25, 0.7, 1, '#e9edf2'),
    disc(0.7, 0.92, 1, '#e9edf2', 'plain', 0.86),
    disc(0.92, 0.96, 0.5, TOUCH, 'screen'),
    disc(0.96, 1, 0.42, '#e9edf2'),
  ]
}

// A rubber power box: breakers behind a window, and CEE and ordinary sockets under them.
function powerDistro(w, d, h) {
  const rim = Math.min(w, h) * 0.05
  const body = h * 0.88
  const front = d * 0.44
  const out = [
    box(0, -d * 0.04, body / 2, w * 0.96, d * 0.92, body, '#26282c'),
    ...[rim / 2, body - rim / 2].map(z => box(0, 0, z, w, d * 0.96, rim, DARK)),
    ...[-1, 1].map(side => bar([side * w * 0.36, 0, body], [side * w * 0.36, 0, h - rim * 0.6], rim * 0.4, METAL, 'metal')),
    bar([-w * 0.38, 0, h - rim * 0.6], [w * 0.38, 0, h - rim * 0.6], rim * 0.6, DARK),
    box(0, front - d * 0.005, body * 0.8, w * 0.8, d * 0.03, body * 0.2, '#8b9097'),
  ]
  const breakers = clamp(Math.round(w / 4), 4, 12)
  for (let i = 0; i < breakers; i += 1) {
    const x = -w * 0.38 + (w * 0.76 * (i + 0.5)) / breakers
    out.push(box(x, front + d * 0.015, body * 0.8, ((w * 0.76) / breakers) * 0.8, d * 0.02, body * 0.15, '#e3e7eb'), box(x, front + d * 0.028, body * 0.79, ((w * 0.76) / breakers) * 0.4, d * 0.012, body * 0.05, i ? DARK : TOUCH))
  }
  const socket = (x, z, r, color) => [bar([x, front - d * 0.02, z], [x, d * 0.485, z], r, color), bar([x, d * 0.48, z], [x, d / 2, z], r * 0.72, DARK)]
  const big = Math.min(w * 0.13, body * 0.13)
  for (const at of [-0.28, 0.28]) out.push(...socket(at * w, body * 0.5, big, '#c23b34'))
  out.push(...socket(0, body * 0.5, big * 0.8, '#c23b34'))
  for (const at of [-0.36, -0.12, 0.12, 0.36]) out.push(...socket(at * w, body * 0.2, big * 0.72, '#2f6fb5'))
  return out
}

function cableRamp(w, d, h) {
  const top = d * 0.24
  const end = w * 0.98
  const lay = slope([d / 2, h * 0.08], [top, h * 0.92])
  const thick = Math.min(h * 0.16, d * 0.05)
  const out = [
    wedge(0, end, [[-d / 2, 0], [d / 2, 0], [top, h * 0.86], [-top, h * 0.86]], '#26282c'),
    box(0, 0, h * 0.93, end, 2 * top, h * 0.14, '#e0b020'),
    ...[-0.6, -0.2, 0.2, 0.6].map(at => box(0, at * top, h * 0.985, end * 0.96, top * 0.12, h * 0.03, '#b98a14')),
    ...[-1, 1].map(side => box(side * w * 0.495, side * top * 0.4, h * 0.4, w * 0.01, top * 0.5, h * 0.4, '#e0b020')), // connectors
  ]
  const count = clamp(Math.round(w / 9), 4, 14)
  for (let i = 0; i < count; i += 1) {
    const rib = lay(-end / 2 + (end * (i + 0.5)) / count, (end / count) * 0.5, 0.15, 0.85, 0, thick, '#3a3d42')
    const [lowBack, lowFront, highFront, highBack] = rib.side.map(([y, z]) => [-y, z])
    out.push(rib, { ...rib, side: [lowFront, lowBack, highBack, highFront] }) // the same on the other slope
  }
  return out
}

function micStand(w, d, h) {
  const r = Math.min(w, d) / 2
  const pole = clamp(r * 0.08, 0.2, 1.3)
  const clutch = h * 0.8
  return [
    bar([0, 0, 0], [0, 0, h * 0.02], r, DARK, 'plain', r * 0.92),
    bar([0, 0, h * 0.02], [0, 0, clutch], pole, METAL, 'metal'),
    bar([0, 0, h * 0.45], [0, 0, h * 0.5], pole * 1.8, DARK),
    ball(0, 0, clutch, pole * 4, pole * 4, pole * 4, DARK),
    bar([0, -d / 2 + pole * 2, h * 0.7], [0, d / 2 - pole * 2, h - pole * 2], pole * 0.75, DARK),
  ]
}

function tripod(w, d, h) {
  const pole = clamp(Math.min(w, d) * 0.03, 0.3, 2.5)
  const out = [bar([0, 0, h * 0.12], [0, 0, h], pole, DARK), bar([0, 0, h * 0.4], [0, 0, h * 0.46], pole * 1.7, METAL, 'metal')]
  for (const angle of [90, 210, 330]) {
    const x = Math.cos((angle * Math.PI) / 180) * (w / 2 - pole)
    const y = Math.sin((angle * Math.PI) / 180) * (d / 2 - pole)
    out.push(bar([x, y, pole], [0, 0, h * 0.42], pole * 0.7, DARK), bar([x * 0.5, y * 0.5, h * 0.21 + pole * 0.5], [0, 0, h * 0.14], pole * 0.5, METAL, 'metal'))
  }
  return out
}

// Every model that can be chosen, by group and in the order they are listed.
const GROUPS = {
  cases: { flight_case: flightCase, rack_case: rackCase, rack_unit: rackUnit },
  sound: {
    speaker, subwoofer, line_array: lineArray, stage_monitor: stageMonitor, mixer, dj_controller: djController,
    stage_box: stageBox, microphone, mic_stand: micStand, wireless_receiver: wirelessReceiver, audio_interface: audioInterface,
    headphones, two_way_radio: twoWayRadio, keyboard, guitar_amp: guitarAmp, drum_kit: drumKit,
  },
  lighting: {
    lighting_desk: lightingDesk, moving_head: movingHead, moving_wash: movingWash, par_light: parLight, profile_spot: profileSpot,
    fresnel, panel_light: panelLight, led_bar: ledBar, blinder, strobe, follow_spot: followSpot, laser, mirror_ball: mirrorBall,
    lamp_bulb: lampBulb,
  },
  effects: { hazer, confetti_cannon: confettiCannon, fan, fluid_can: fluidCan },
  video: { screen, led_panel: ledPanel, projector, camera, video_switcher: videoSwitcher, converter, laptop },
  stage: {
    truss, chain_hoist: chainHoist, clamp: pipeClamp, shackle, stage_deck: stageDeck, stage_leg: stageLeg, drape, barrier, tripod,
    table, chair,
  },
  power: { power_distro: powerDistro, generator, battery, cable_reel: cableReel, cable_coil: cableCoil, cable_ramp: cableRamp },
  network: { network_switch: networkSwitch, access_point: accessPoint },
  tools: { toolbox, ladder, tape_roll: tapeRoll, roll },
}

export const PLAIN_BOX = 'box' // chosen on purpose: a box, even when the category or type has a model
export const DEFAULT_CASE = 'flight_case'
export const CASE_FRAME = 'flight_case_frame' // not a choice: how an opened flight case is drawn

const BUILDERS = { ...Object.assign({}, ...Object.values(GROUPS)), [CASE_FRAME]: flightCaseFrame }
const GROUP_OF = new Map(Object.entries(GROUPS).flatMap(([group, models]) => Object.keys(models).map(key => [key, group])))
export const BASE_MODELS = [PLAIN_BOX, ...GROUP_OF.keys()]
export const groupOfModel = key => GROUP_OF.get(key) || null

// A usual size (width, depth, height) to show a model at when the product has none of its own.
const TYPICAL_CM = {
  flight_case: [100, 60, 70], rack_case: [55, 60, 70], rack_unit: [48, 35, 9], speaker: [36, 35, 60], subwoofer: [60, 60, 55], mixer: [80, 60, 20],
  screen: [120, 20, 75], moving_head: [35, 30, 55], par_light: [25, 30, 32], truss: [200, 29, 29], mic_stand: [30, 60, 130], tripod: [100, 100, 150],
  line_array: [75, 45, 25], stage_monitor: [60, 45, 36], dj_controller: [70, 40, 8], stage_box: [48, 25, 14], microphone: [5, 17, 5],
  lighting_desk: [85, 60, 32], moving_wash: [35, 30, 45], profile_spot: [32, 70, 45], fresnel: [32, 38, 42], led_bar: [100, 11, 14], blinder: [45, 20, 28],
  strobe: [45, 18, 28], follow_spot: [90, 120, 150], mirror_ball: [50, 50, 58], hazer: [35, 55, 32],
  led_panel: [50, 8, 50], projector: [50, 45, 20], camera: [24, 50, 32], laptop: [35, 27, 23],
  chain_hoist: [50, 26, 70], stage_deck: [200, 100, 40], barrier: [200, 60, 110],
  wireless_receiver: [22, 18, 14], audio_interface: [21, 16, 5], headphones: [18, 9, 20], two_way_radio: [6, 4, 20],
  keyboard: [125, 35, 12], guitar_amp: [60, 28, 50], drum_kit: [170, 150, 120],
  panel_light: [70, 16, 48], laser: [38, 34, 26], lamp_bulb: [6, 6, 11],
  confetti_cannon: [5, 5, 40], fan: [55, 24, 60], fluid_can: [28, 16, 32], video_switcher: [55, 32, 16], converter: [10, 12, 4],
  clamp: [12, 5, 14], shackle: [10, 3.5, 12], stage_leg: [5, 5, 60], drape: [300, 45, 300], table: [180, 75, 74], chair: [48, 50, 85],
  generator: [70, 50, 52], battery: [1.5, 1.5, 5], network_switch: [48, 25, 4.5], access_point: [20, 20, 4],
  toolbox: [45, 22, 24], ladder: [50, 100, 160], tape_roll: [11, 11, 5], roll: [150, 22, 22],
  power_distro: [45, 30, 45], cable_reel: [34, 30, 42], cable_coil: [36, 36, 8], cable_ramp: [90, 50, 7],
}
export function typicalSize(key) {
  const [w, d, h] = TYPICAL_CM[key] || [50, 50, 50]
  return { w, d, h }
}

export const hasBaseModel = key => Object.hasOwn(BUILDERS, key)

export function baseModelShapes(key, { w, d, h }) {
  return hasBaseModel(key) ? BUILDERS[key](w, d, h) : []
}

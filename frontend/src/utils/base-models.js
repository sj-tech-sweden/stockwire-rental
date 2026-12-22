// The models that come with the app, built from simple shapes at the real size of the thing they
// stand for: no files to ship, license or cache, and a metal edge stays three centimetres wide on
// a small case and on a big one. No WebGL here; warehouse-models.js turns the shapes into meshes.
//
// Coordinates are centimetres from the middle of the item's floor: x to the right, y to the front
// (down on the 2D map), z up from 0. Nothing may stick out of the item's width, depth and height.
//
// Shapes: box { x, y, z, sx, sy, sz }, ball { x, y, z, sx, sy, sz } (an ellipsoid with those
// outer sizes) and bar { from, to, r, r2 } (a round bar, or a cone when r2 differs). x, y, z is the
// centre. `finish` picks the surface: laminate, metal, grille, screen or plain.

const METAL = '#c3c8ce'
const DARK = '#17181b'
const LAMINATE = '#4a4e55'
const CABINET = '#2b2d31'

const clamp = (value, lo, hi) => Math.min(Math.max(value, lo), hi)
const box = (x, y, z, sx, sy, sz, color, finish = 'plain') => ({ form: 'box', x, y, z, sx, sy, sz, color, finish })
const ball = (x, y, z, sx, sy, sz, color, finish = 'plain') => ({ form: 'ball', x, y, z, sx, sy, sz, color, finish })
const bar = (from, to, r, color, finish = 'plain', r2 = r) => ({ form: 'bar', from, to, r, r2, color, finish })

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

function movingHead(w, d, h) {
  const base = h * 0.22
  const arm = w * 0.14
  const head = Math.min(d, (h - base) * 0.72)
  const middle = h - head / 2
  return [
    box(0, 0, base / 2, w * 0.9, d * 0.8, base, CABINET),
    box(0, d * 0.4, base * 0.55, w * 0.4, d * 0.02, base * 0.5, '#3f6fb0', 'screen'),
    box(0, 0, base + h * 0.02, w, d * 0.36, h * 0.04, CABINET),
    ...[-1, 1].map(side => box(side * (w - arm) / 2, 0, (base + middle) / 2 + head * 0.12, arm, d * 0.34, middle - base + head * 0.24, '#34373c')),
    ball(0, 0, middle, w * 0.7, head * 0.92, head, '#3b3e44'),
    bar([0, head * 0.3, middle], [0, head / 2, middle], Math.min(w * 0.28, head * 0.36), '#9fc4e8', 'screen'),
  ]
}

function parLight(w, d, h) {
  const r = Math.min(w * 0.42, h * 0.38)
  const z = r + (h - 2 * r) * 0.2
  const arm = w * 0.06
  return [
    bar([0, -d / 2, z], [0, d * 0.42, z], r * 0.8, CABINET, 'plain', r),
    bar([0, d * 0.42, z], [0, d / 2, z], r * 0.92, '#f2d58a', 'screen'),
    ...[-1, 1].map(side => box(side * (w - arm) / 2, 0, (z + h) / 2, arm, d * 0.12, h - z, METAL, 'metal')),
    box(0, 0, h - arm / 2, w, d * 0.12, arm, METAL, 'metal'),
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

const BUILDERS = {
  flight_case: flightCase, rack_case: rackCase, rack_unit: rackUnit, speaker, subwoofer, mixer, screen,
  moving_head: movingHead, par_light: parLight, truss, mic_stand: micStand, tripod,
  flight_case_frame: flightCaseFrame,
}

export const PLAIN_BOX = 'box' // chosen on purpose: a box, even when the category or type has a model
export const DEFAULT_CASE = 'flight_case'
export const CASE_FRAME = 'flight_case_frame' // not a choice: how an opened flight case is drawn
export const BASE_MODELS = [PLAIN_BOX, ...Object.keys(BUILDERS).filter(key => key !== CASE_FRAME)]

// A usual size (width, depth, height) to show a model at when the product has none of its own.
const TYPICAL_CM = {
  flight_case: [100, 60, 70], rack_case: [55, 60, 70], rack_unit: [48, 35, 9], speaker: [36, 35, 60], subwoofer: [60, 60, 55], mixer: [80, 60, 20],
  screen: [120, 20, 75], moving_head: [35, 30, 55], par_light: [25, 30, 32], truss: [200, 29, 29], mic_stand: [30, 60, 130], tripod: [100, 100, 150],
}
export function typicalSize(key) {
  const [w, d, h] = TYPICAL_CM[key] || [50, 50, 50]
  return { w, d, h }
}

export const hasBaseModel = key => Object.hasOwn(BUILDERS, key)

export function baseModelShapes(key, { w, d, h }) {
  return hasBaseModel(key) ? BUILDERS[key](w, d, h) : []
}

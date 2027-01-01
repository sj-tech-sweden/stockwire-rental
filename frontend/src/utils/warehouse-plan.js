// Turns a warehouse scene (see warehouse-scene.js) into the list of boxes the 3D view draws:
// open shelf units, bins with an open top, flight cases with lids and latches, and so on. Still
// no WebGL, so what gets drawn is testable. Coordinates stay in the scene's centimetres (x, y on
// the floor, z up); the renderer maps them to its own axes.
import { isChosen, pileOf, productDims, WALL_CM, BOARD_THICKNESS_CM } from './warehouse-scene'
import { TEXTURE_OF } from './warehouse-textures'
import { rectangleRing, wallPieces } from './room-shape'
import { partColor } from './zone-colors'
import { CASE_FRAME, DEFAULT_CASE, caseLift } from '@sj-tech-sweden/3d-models'

export const MAX_ITEMS = 400 // items drawn at once; the rest stay in the device list
// Triangles of uploaded models drawn at once. Past this the rest are boxes, so a phone keeps up.
export const MAX_MODEL_TRIANGLES = 1_500_000
export const MAX_PILE_MODELS = 24 // units drawn of a product counted by quantity, in one place
export const MAX_UNIT_MODELS = 1200 // and in all places at once, so a phone keeps up
const POST_CM = 4
const BOARD_CM = 3
const CASE_RADIUS_CM = 2
const SLAB_CM = 20 // how thick an upper floor is drawn, below the height you stand on
const STEP_CM = 18

const ROLE_OPACITY = { solid: 1, dim: 0.3, shell: 0.12, highlight: 1 }
export const HIGHLIGHT_COLOR = '#ffb300'

const FLOOR_PARTS = new Set(['floor', 'storey'])

const part = (fields) => ({ kind: 'box', rotation: 0, rounded: 0, ...fields })

// A box given in the location's own frame (corner offset and size from its unrotated corner),
// placed on the floor plan with the location's rotation about its centre.
function local(box, ox, oy, oz, sx, sy, sz, extra) {
  const cx = ox + sx / 2 - box.w / 2
  const cy = oy + sy / 2 - box.d / 2
  const a = (box.rotation * Math.PI) / 180
  const mx = box.x + box.w / 2 + cx * Math.cos(a) - cy * Math.sin(a)
  const my = box.y + box.d / 2 + cx * Math.sin(a) + cy * Math.cos(a)
  return part({ cx: mx, cy: my, cz: box.z + oz + sz / 2, sx, sy, sz, rotation: box.rotation, ...extra })
}

// A floor as one polygon: its outline, with its own holes and those that stairs and elevators need.
function floorSlab(box, extra, thickness = 1, cz = box.z + 0.5, name = 'floor') {
  const { w, d } = box
  const centred = ring => ring.map(([x, y]) => [x - w / 2, y - d / 2])
  return part({
    kind: 'poly', cx: box.x + w / 2, cy: box.y + d / 2, cz, sz: thickness, rotation: box.rotation,
    outline: centred(box.shape?.outline || rectangleRing(w, d)), holes: [...(box.shape?.holes || []), ...(box.cuts || [])].map(centred), ...extra, part: name, opacity: 0.6,
  })
}

// A room that is not a rectangle: the floor as one polygon and a wall along each edge of the
// outline and of the holes. Points are given from the box centre so the mesh turns with the room.
function shapedFloor(box, extra, wall) {
  const { w, d, h } = box
  const floor = floorSlab(box, extra)
  const a = (box.rotation * Math.PI) / 180
  const walls = wallPieces(box.shape, h).map((segment) => {
    const mx = (segment.x1 + segment.x2) / 2 - w / 2
    const my = (segment.y1 + segment.y2) / 2 - d / 2
    return part({
      cx: box.x + w / 2 + mx * Math.cos(a) - my * Math.sin(a), cy: box.y + d / 2 + mx * Math.sin(a) + my * Math.cos(a), cz: box.z + (segment.z0 + segment.z1) / 2,
      sx: segment.length, sy: WALL_CM, sz: segment.z1 - segment.z0, rotation: box.rotation + segment.angle, ...extra, part: 'wall', opacity: wall,
    })
  })
  return [floor, ...walls]
}

// A floor with see-through walls: a room, or a truck, stage or workshop with something in it.
function roomPieces(box, extra, wall = 0.12) {
  if (box.shape) return shapedFloor(box, extra, wall)
  const { w, d, h } = box
  return [
    box.cuts?.length ? floorSlab(box, extra) : local(box, 0, 0, 0, w, d, 1, { ...extra, part: 'floor', opacity: 0.6 }),
    local(box, 0, 0, 0, w, WALL_CM, h, { ...extra, part: 'wall', opacity: wall }),
    local(box, 0, d - WALL_CM, 0, w, WALL_CM, h, { ...extra, part: 'wall', opacity: wall }),
    local(box, 0, 0, 0, WALL_CM, d, h, { ...extra, part: 'wall', opacity: wall }),
    local(box, w - WALL_CM, 0, 0, WALL_CM, d, h, { ...extra, part: 'wall', opacity: wall }),
  ]
}

// A stage, truck or workshop with an outline: one solid block of that shape.
function shapedBlock(box, extra) {
  const centred = ring => ring.map(([x, y]) => [x - box.w / 2, y - box.d / 2])
  return part({
    kind: 'poly', cx: box.x + box.w / 2, cy: box.y + box.d / 2, cz: box.z + box.h / 2, sz: box.h, rotation: box.rotation,
    outline: centred(box.shape.outline), holes: box.shape.holes.map(centred), ...extra, part: 'block',
  })
}

function zonePrimitives(box, extra, holds) {
  const { w, d, h } = box
  const post = Math.min(POST_CM, w / 2, d / 2)
  switch (box.kind) {
    case 'storey':
      return [floorSlab(box, extra, SLAB_CM, box.z - SLAB_CM / 2, 'storey')]
    case 'stairs': {
      // Up towards the back: the first step is at the front.
      const steps = Math.min(Math.max(Math.round(h / STEP_CM), 2), 60)
      return Array.from({ length: steps }, (_, i) => {
        const rise = h / steps
        const deep = d / steps
        return local(box, 0, d - (i + 1) * deep, (i + 1) * rise - Math.min(rise, 5), w, deep, Math.min(rise, 5), { ...extra, part: 'step' })
      })
    }
    case 'elevator': {
      const posts = [[0, 0], [w - post, 0], [0, d - post], [w - post, d - post]].map(([ox, oy]) => local(box, ox, oy, 0, post, post, h, { ...extra, part: 'post' }))
      const walls = [[0, 0, w, WALL_CM], [0, 0, WALL_CM, d], [w - WALL_CM, 0, WALL_CM, d]].map(([ox, oy, sx, sy]) => local(box, ox, oy, 0, sx, sy, h, { ...extra, part: 'shaft', opacity: 0.25 }))
      const plates = (box.stops || []).map(stop => local(box, 0, 0, stop.z - box.z, w, d, 2, { ...extra, part: 'board', opacity: 0.8 }))
      return [...posts, ...walls, ...plates]
    }
    case 'floor':
      return roomPieces(box, extra)
    case 'rack':
    case 'shelf_unit': {
      const posts = [[0, 0], [w - post, 0], [0, d - post], [w - post, d - post]]
        .map(([ox, oy]) => local(box, ox, oy, 0, post, post, h, { ...extra, part: 'post' }))
      const levels = box.kind === 'rack' ? [0, h - BOARD_CM] : [0, h / 3, (2 * h) / 3, h - BOARD_CM]
      const boards = levels.map(oz => local(box, 0, 0, oz, w, d, BOARD_CM, { ...extra, part: 'board', opacity: 0.8 }))
      return [...posts, ...boards]
    }
    case 'bin':
      return [
        local(box, 0, 0, 0, w, d, WALL_CM, { ...extra, part: 'bin-floor' }),
        local(box, 0, 0, 0, w, WALL_CM, h, { ...extra, part: 'bin-wall' }),
        local(box, 0, d - WALL_CM, 0, w, WALL_CM, h, { ...extra, part: 'bin-wall' }),
        local(box, 0, 0, 0, WALL_CM, d, h, { ...extra, part: 'bin-wall' }),
        local(box, w - WALL_CM, 0, 0, WALL_CM, d, h, { ...extra, part: 'bin-wall' }),
      ]
    case 'pallet': {
      const deck = Math.min(2, h / 3)
      const runner = Math.max(h - deck, 1)
      return [
        local(box, 0, 0, runner, w, d, deck, { ...extra, part: 'deck' }),
        ...[0, (w - 8) / 2, w - 8].map(ox => local(box, ox, 0, 0, 8, d, runner, { ...extra, part: 'runner' })),
      ]
    }
    case 'board':
      return [local(box, 0, 0, 0, w, d, Math.min(Math.max(h, 2), BOARD_THICKNESS_CM), { ...extra, part: 'board' })]
    default:
      // A solid block would hide what is in it.
      if (holds) return roomPieces(box, extra, 0.25)
      if (box.shape) return [shapedBlock(box, extra)]
      return [local(box, 0, 0, 0, w, d, h, { ...extra, part: 'block' })]
  }
}

const hue = id => `hsl(${(Number(id) * 137) % 360}, 45%, 55%)`

function boxOf(item, extra) {
  return part({ cx: item.x + item.w / 2, cy: item.y + item.d / 2, cz: item.z + item.h / 2, sx: item.w, sy: item.d, sz: item.h, ...extra })
}

const CASE_COLOR = '#33373d'

// An item drawn as a model: one part, whatever it is made of. The renderer turns `base` (a model
// that comes with the app) or `fileId` (an uploaded one) into meshes and shares them between items.
function modelOf(item, draw, extra) {
  return boxOf(item, {
    turn: 0, fileId: null, fit: 'contain', ...extra, kind: 'model', base: draw.base || null,
    ...(draw.paint ? { paint: draw.paint } : {}), ...(draw.turn ? { turn: draw.turn } : {}), ...(draw.fileId ? { fileId: draw.fileId, fit: draw.fit } : {}),
  })
}

// What is in an opened case: one block per product, side by side along the case.
function caseContents(item, devices, products, lift) {
  const zoneId = item.zoneId
  const productById = new Map((products || []).map(p => [p.id, p]))
  const deviceById = new Map((devices || []).map(d => [d.id, d]))
  const counts = new Map()
  for (const id of item.deviceIds.slice(1)) {
    const device = deviceById.get(id)
    if (device) counts.set(device.product_id, (counts.get(device.product_id) || 0) + 1)
  }
  let x = item.x + WALL_CM
  const out = []
  const room = Math.max(item.w - 2 * WALL_CM, 1)
  const share = room / Math.max(counts.size, 1)
  for (const [productId, count] of [...counts].sort((a, b) => a[0] - b[0])) {
    const dims = productDims(productById.get(productId))
    const w = Math.min(dims?.w ?? share, share)
    const d = Math.min(dims?.d ?? item.d - 2 * WALL_CM, item.d - 2 * WALL_CM)
    const h = Math.min(dims?.h ?? item.h / 2, item.h - lift - WALL_CM)
    out.push(boxOf({ x, y: item.y + WALL_CM, z: item.z + lift + WALL_CM, w, d, h }, {
      part: 'case-content', color: hue(productId), role: 'solid', zoneId, deviceIds: item.deviceIds, count, defaulted: !dims, badge: count > 1 ? String(count) : null,
    }))
    x += share
  }
  return out
}

// Turn what was drawn for an item about the item's centre, for a device that was rotated by hand.
function turn(parts, from, item) {
  if (!item.rotation) return
  const a = (item.rotation * Math.PI) / 180
  const ox = item.x + item.w / 2
  const oy = item.y + item.d / 2
  for (let i = from; i < parts.length; i += 1) {
    const p = parts[i]
    const dx = p.cx - ox
    const dy = p.cy - oy
    p.cx = ox + dx * Math.cos(a) - dy * Math.sin(a)
    p.cy = oy + dx * Math.sin(a) + dy * Math.cos(a)
    if (p.kind !== 'badge') p.rotation = (p.rotation || 0) + item.rotation
  }
}

// The units of a pile that are drawn as models: a smaller pile in the middle of the space of the
// whole one, when not every unit is drawn.
function unitsOf(item, wanted) {
  const { w, d, h } = item.unit
  const pile = pileOf(item.unit, wanted, item)
  const x0 = item.x + (item.w - pile.w) / 2
  const y0 = item.y + (item.d - pile.d) / 2
  return Array.from({ length: Math.min(wanted, pile.holds) }, (_, i) => ({
    ...item, w, d, h, x: x0 + (i % pile.nx) * w, y: y0 + (Math.floor(i / pile.nx) % pile.ny) * d, z: item.z + Math.floor(i / (pile.nx * pile.ny)) * h,
  }))
}

// Which model each item is drawn with. Only things drawn on their own get one (not a block of
// several devices, nor the fill of a bin), and only at a known size. A case is a case even at a
// guessed size, and so is what is counted by quantity, but then not with an uploaded model.
// Uploaded models share a budget of triangles, spent on what is selected or highlighted first.
function chooseModels(items, { products, modelFor, maxTriangles, first }) {
  const productById = new Map((products || []).map(p => [p.id, p]))
  const out = new Map()
  let left = maxTriangles
  let unitsLeft = MAX_UNIT_MODELS
  const ordered = [...items.filter(first), ...items.filter(item => !first(item))]
  for (const item of ordered) {
    if (item.kind !== 'case' && !item.stock && (item.kind !== 'device' || item.defaulted)) continue
    const draw = modelFor ? modelFor(productById.get(item.productId)) : (item.kind === 'case' ? { base: DEFAULT_CASE } : null)
    if (!draw) continue
    let units = 1
    if (item.stock) {
      // As many as there is room for in the budgets; with none left it is a block.
      units = Math.min(item.count, MAX_PILE_MODELS, unitsLeft, draw.fileId && draw.triangles ? Math.floor(left / draw.triangles) : Infinity)
      if (!units) continue
    }
    if (draw.fileId && (item.defaulted || draw.triangles * units > left)) {
      if (draw.base) out.set(item.id, { base: draw.base, units })
      continue
    }
    if (draw.fileId) left -= draw.triangles * units
    if (item.stock) unitsLeft -= units
    out.set(item.id, { ...draw, units })
  }
  return out
}

function ancestorSet(ids, boxById) {
  const result = new Set()
  for (const id of ids) {
    let current = boxById.get(id)
    while (current?.parentId != null && !result.has(current.parentId)) {
      result.add(current.parentId)
      current = boxById.get(current.parentId)
    }
  }
  return result
}

function descendantSet(ids, scene) {
  const result = new Set(ids)
  let grew = true
  while (grew) {
    grew = false
    for (const box of scene.boxes) {
      if (box.parentId != null && result.has(box.parentId) && !result.has(box.zoneId)) {
        result.add(box.zoneId)
        grew = true
      }
    }
  }
  return result
}

export function drawPlan(scene, {
  highlightZoneIds = [], selectedDeviceIds = [], selectedStockKeys = [], openCaseIds = [], devices = [], products = [], maxItems = MAX_ITEMS,
  modelFor = null, maxTriangles = MAX_MODEL_TRIANGLES,
  // Which floor is shown, from levelParts(): what is above it is left out and what is below it faded.
  level = null, levelZ = 0,
  solidFloors = false, // walking: a floor you stand on is not see-through
} = {}) {
  const boxById = new Map(scene.boxes.map(box => [box.zoneId, box]))
  const highlighted = new Set(highlightZoneIds.filter(id => boxById.has(id)))
  const shells = ancestorSet(highlighted, boxById)
  const inside = descendantSet(highlighted, scene)
  const focusing = highlighted.size > 0
  const hidden = id => level?.above.has(id) && !highlighted.has(id)
  const faded = id => Boolean(level?.below.has(id))

  const holding = new Set([...scene.items.map(item => item.zoneId), ...scene.boxes.map(box => box.parentId)])
  const isSelected = isChosen(selectedDeviceIds, selectedStockKeys)
  // What is selected stands out from the floor it is on, so that floor keeps its colour.
  const plainFloor = new Set(scene.items.filter(isSelected).map(item => item.zoneId))
  const parts = []
  for (const box of scene.boxes) {
    if (hidden(box.zoneId)) continue
    let role = faded(box.zoneId) ? 'dim' : 'solid'
    if (highlighted.has(box.zoneId)) role = 'highlight'
    else if (focusing && shells.has(box.zoneId)) role = 'shell'
    else if (focusing && !inside.has(box.zoneId)) role = 'dim'
    let pieces = zonePrimitives(box, {
      zoneId: box.zoneId, role, color: role === 'highlight' ? HIGHLIGHT_COLOR : box.color, deviceIds: [],
    }, holding.has(box.zoneId))
    // The floor that is shown hides most of what is under it.
    if (box.kind === 'storey' && solidFloors) for (const p of pieces) Object.assign(p, { opacity: 1, role: p.role === 'dim' ? 'solid' : p.role })
    else if (box.kind === 'storey' && role === 'solid' && level?.own.has(box.zoneId)) for (const p of pieces) p.opacity = 0.85
    // The ground floor would cover a basement.
    if (level && levelZ < 0 && box.kind === 'floor') pieces = pieces.filter(p => p.part !== 'floor')
    if (role === 'highlight' && plainFloor.has(box.zoneId)) for (const p of pieces) if (FLOOR_PARTS.has(p.part)) Object.assign(p, { role: 'solid', color: box.color })
    if (!box.ownColor) for (const p of pieces) if (p.role !== 'highlight') p.color = partColor(box.kind, p.part) || p.color
    parts.push(...pieces)
  }

  // Items in a highlighted location always count; the rest are the nearest to the focus.
  let items = level ? scene.items.filter(item => !hidden(item.zoneId)) : scene.items
  const total = items.length
  if (total > maxItems) {
    const focus = [...highlighted].map(id => boxById.get(id)).filter(Boolean)
    const fx = focus.length ? focus.reduce((s, b) => s + b.x + b.w / 2, 0) / focus.length : (scene.bounds.min.x + scene.bounds.max.x) / 2
    const fy = focus.length ? focus.reduce((s, b) => s + b.y + b.d / 2, 0) / focus.length : (scene.bounds.min.y + scene.bounds.max.y) / 2
    const keep = item => highlighted.has(item.zoneId) || isSelected(item)
    const rest = items.filter(item => !keep(item))
      .sort((a, b) => Math.hypot(a.x - fx, a.y - fy) - Math.hypot(b.x - fx, b.y - fy) || a.id.localeCompare(b.id))
    items = [...items.filter(keep), ...rest].slice(0, maxItems)
  }

  const drawn = chooseModels(items, { products, modelFor, maxTriangles, first: item => isSelected(item) || highlighted.has(item.zoneId) })
  for (const item of items) {
    const zoneRole = faded(item.zoneId) ? 'dim' : focusing && !inside.has(item.zoneId) && !shells.has(item.zoneId) ? 'dim' : 'solid'
    const role = isSelected(item) ? 'highlight' : zoneRole
    const fields = { zoneId: item.zoneId, deviceIds: item.deviceIds, itemId: item.id, role }
    const from = parts.length
    const draw = drawn.get(item.id)
    const amber = role === 'highlight' ? HIGHLIGHT_COLOR : null
    if (item.kind === 'case') {
      const open = item.deviceIds.some(id => openCaseIds.includes(id)) && item.contents > 0
      if (open) {
        parts.push(boxOf(item, { ...fields, part: 'case-body', color: CASE_COLOR, role: 'shell', rounded: CASE_RADIUS_CM }))
        // The metal frame of the case stays, so it still reads as the case it is.
        const framed = draw?.base === DEFAULT_CASE && !draw.fileId
        if (framed) parts.push(modelOf(item, { ...draw, base: CASE_FRAME }, { ...fields, part: 'case-frame', color: amber || CASE_COLOR }))
        parts.push(...caseContents(item, devices, products, framed ? caseLift(item.w, item.d, item.h) : 0))
      } else {
        parts.push(draw
          ? modelOf(item, draw, { ...fields, part: 'case-body', color: amber || CASE_COLOR })
          : boxOf(item, { ...fields, part: 'case-body', color: amber || CASE_COLOR, rounded: Math.min(CASE_RADIUS_CM, item.h / 4) }))
        if (item.contents > 0 && role !== 'dim') parts.push({ kind: 'badge', text: String(item.contents), cx: item.x + item.w / 2, cy: item.y + item.d / 2, cz: item.z + item.h + 6, itemId: item.id })
      }
      turn(parts, from, item)
      continue
    }
    // Numbers on what is faded would draw the eye away from what is looked for.
    const badge = (top = item.z + item.h) => role !== 'dim' && parts.push({ kind: 'badge', text: String(item.count), cx: item.x + item.w / 2, cy: item.y + item.d / 2, cz: top + 6, itemId: item.id })
    if (draw && item.stock) {
      const units = unitsOf(item, draw.units)
      for (const unit of units) parts.push(modelOf(unit, draw, { ...fields, part: 'device', color: amber || hue(item.productId), count: 1 }))
      badge(units.at(-1).z + item.unit.h)
      turn(parts, from, item)
      continue
    }
    if (draw) {
      parts.push(modelOf(item, draw, { ...fields, part: item.kind, color: amber || hue(item.productId), count: item.count }))
      turn(parts, from, item)
      continue
    }
    parts.push(boxOf(item, {
      ...fields, part: item.kind,
      color: isSelected(item) ? HIGHLIGHT_COLOR : (item.kind === 'fill' ? '#7a9a8a' : hue(item.productId)),
      dashed: item.defaulted, count: item.count,
    }))
    if ((item.count > 1 || item.stock) && item.kind !== 'fill') badge()
    turn(parts, from, item)
  }
  for (const p of parts) if (p.kind === 'box' && p.texture == null && TEXTURE_OF[p.part]) p.texture = TEXTURE_OF[p.part]
  return { parts, shown: items.length, total, opacityOf: role => ROLE_OPACITY[role] ?? 1 }
}

const PREVIEW_MIN_CM = 40
// One model on its own, for the preview where it is chosen: drawn by the same code as the warehouse.
export function previewPlan(draw, realSize) {
  // The camera cannot come closer than a few centimetres, so something tiny is shown enlarged.
  const scale = Math.max(1, PREVIEW_MIN_CM / Math.max(realSize.w, realSize.d, realSize.h))
  const size = { w: realSize.w * scale, d: realSize.d * scale, h: realSize.h * scale }
  const item = { id: 'preview', x: 0, y: 0, z: 0, ...size, productId: 3 }
  const fields = { itemId: 'preview', deviceIds: [], role: 'solid', part: 'device', color: hue(3) }
  const radius = Math.hypot(size.w, size.d, size.h) / 2
  const target = { x: size.w / 2, y: size.d / 2, z: size.h / 2 }
  return {
    plan: { parts: [draw ? modelOf(item, draw, fields) : boxOf(item, fields)], shown: 1, total: 1 },
    bounds: { min: { x: 0, y: 0, z: 0 }, max: { x: size.w, y: size.d, z: size.h } },
    framing: { target, position: { x: target.x + radius * 1.4, y: target.y + radius * 1.9, z: target.z + radius * 1.1 } },
  }
}

export { ROLE_OPACITY }

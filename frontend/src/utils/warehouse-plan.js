// Turns a warehouse scene (see warehouse-scene.js) into the list of boxes the 3D view draws:
// open shelf units, bins with an open top, flight cases with lids and latches, and so on. Still
// no WebGL, so what gets drawn is testable. Coordinates stay in the scene's centimetres (x, y on
// the floor, z up); the renderer maps them to its own axes.
import { productDims, WALL_CM, BOARD_THICKNESS_CM } from './warehouse-scene'
import { TEXTURE_OF } from './warehouse-textures'
import { wallPieces } from './room-shape'

export const MAX_ITEMS = 400 // items drawn at once; the rest stay in the device list
const POST_CM = 4
const BOARD_CM = 3
const CASE_RADIUS_CM = 2

const ROLE_OPACITY = { solid: 1, dim: 0.3, shell: 0.12, highlight: 1 }
export const HIGHLIGHT_COLOR = '#ffb300'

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

// A room that is not a rectangle: the floor as one polygon and a wall along each edge of the
// outline and of the holes. Points are given from the box centre so the mesh turns with the room.
function shapedFloor(box, extra) {
  const { w, d, h } = box
  const centred = ring => ring.map(([x, y]) => [x - w / 2, y - d / 2])
  const floor = part({
    kind: 'poly', cx: box.x + w / 2, cy: box.y + d / 2, cz: box.z + 0.5, sz: 1, rotation: box.rotation,
    outline: centred(box.shape.outline), holes: box.shape.holes.map(centred), ...extra, part: 'floor', opacity: 0.6,
  })
  const a = (box.rotation * Math.PI) / 180
  const walls = wallPieces(box.shape, h).map((segment) => {
    const mx = (segment.x1 + segment.x2) / 2 - w / 2
    const my = (segment.y1 + segment.y2) / 2 - d / 2
    return part({
      cx: box.x + w / 2 + mx * Math.cos(a) - my * Math.sin(a), cy: box.y + d / 2 + mx * Math.sin(a) + my * Math.cos(a), cz: box.z + (segment.z0 + segment.z1) / 2,
      sx: segment.length, sy: WALL_CM, sz: segment.z1 - segment.z0, rotation: box.rotation + segment.angle, ...extra, part: 'wall', opacity: 0.12,
    })
  })
  return [floor, ...walls]
}

// A stage, truck or workshop with an outline: one solid block of that shape.
function shapedBlock(box, extra) {
  const centred = ring => ring.map(([x, y]) => [x - box.w / 2, y - box.d / 2])
  return part({
    kind: 'poly', cx: box.x + box.w / 2, cy: box.y + box.d / 2, cz: box.z + box.h / 2, sz: box.h, rotation: box.rotation,
    outline: centred(box.shape.outline), holes: box.shape.holes.map(centred), ...extra, part: 'block',
  })
}

function zonePrimitives(box, extra) {
  const { w, d, h } = box
  const post = Math.min(POST_CM, w / 2, d / 2)
  switch (box.kind) {
    case 'floor':
      if (box.shape) return shapedFloor(box, extra)
      return [
        local(box, 0, 0, 0, w, d, 1, { ...extra, part: 'floor', opacity: 0.6 }),
        local(box, 0, 0, 0, w, WALL_CM, h, { ...extra, part: 'wall', opacity: 0.12 }),
        local(box, 0, d - WALL_CM, 0, w, WALL_CM, h, { ...extra, part: 'wall', opacity: 0.12 }),
        local(box, 0, 0, 0, WALL_CM, d, h, { ...extra, part: 'wall', opacity: 0.12 }),
        local(box, w - WALL_CM, 0, 0, WALL_CM, d, h, { ...extra, part: 'wall', opacity: 0.12 }),
      ]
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
      if (box.shape) return [shapedBlock(box, extra)]
      return [local(box, 0, 0, 0, w, d, h, { ...extra, part: 'block' })]
  }
}

const hue = id => `hsl(${(Number(id) * 137) % 360}, 45%, 55%)`

function boxOf(item, extra) {
  return part({ cx: item.x + item.w / 2, cy: item.y + item.d / 2, cz: item.z + item.h / 2, sx: item.w, sy: item.d, sz: item.h, ...extra })
}

// A flight case: rounded body, a lid seam round the middle, caps on the corners, two latches on
// the front and a handle at the end.
function casePrimitives(item, extra) {
  const { x, y, z, w, d, h } = item
  const body = extra.role === 'highlight' ? HIGHLIGHT_COLOR : '#33373d'
  const cap = Math.min(4, w / 6, d / 6, h / 4)
  const metal = '#b8bec6'
  const fields = { ...extra, zoneId: item.zoneId, deviceIds: item.deviceIds, itemId: item.id }
  const out = [
    boxOf(item, { ...fields, part: 'case-body', color: body, rounded: Math.min(CASE_RADIUS_CM, h / 4) }),
    boxOf({ ...item, x: x - 0.2, y: y - 0.2, w: w + 0.4, d: d + 0.4, z: z + h * 0.62, h: 1 }, { ...fields, part: 'case-seam', color: '#1c1e22' }),
  ]
  for (const cx of [x, x + w - cap]) {
    for (const cy of [y, y + d - cap]) {
      for (const cz of [z, z + h - cap]) out.push(boxOf({ x: cx, y: cy, z: cz, w: cap, d: cap, h: cap }, { ...fields, part: 'case-cap', color: metal }))
    }
  }
  for (const fx of [0.25, 0.75]) {
    out.push(boxOf({ x: x + w * fx - 2, y: y + d, z: z + h * 0.62 - 3, w: 4, d: 1, h: 6 }, { ...fields, part: 'case-latch', color: metal }))
  }
  out.push(boxOf({ x: x + w, y: y + d / 2 - 6, z: z + h * 0.7, w: 2, d: 12, h: 3 }, { ...fields, part: 'case-handle', color: '#1c1e22' }))
  return out
}

// What is in an opened case: one block per product, side by side along the case.
function caseContents(item, devices, products) {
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
    const h = Math.min(dims?.h ?? item.h / 2, item.h - WALL_CM)
    out.push(boxOf({ x, y: item.y + WALL_CM, z: item.z + WALL_CM, w, d, h }, {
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
    if (p.kind === 'box') p.rotation = (p.rotation || 0) + item.rotation
  }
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
  highlightZoneIds = [], selectedDeviceIds = [], openCaseIds = [], devices = [], products = [], maxItems = MAX_ITEMS,
} = {}) {
  const boxById = new Map(scene.boxes.map(box => [box.zoneId, box]))
  const highlighted = new Set(highlightZoneIds.filter(id => boxById.has(id)))
  const shells = ancestorSet(highlighted, boxById)
  const inside = descendantSet(highlighted, scene)
  const selected = new Set(selectedDeviceIds)
  const focusing = highlighted.size > 0

  const parts = []
  for (const box of scene.boxes) {
    let role = 'solid'
    if (highlighted.has(box.zoneId)) role = 'highlight'
    else if (focusing && shells.has(box.zoneId)) role = 'shell'
    else if (focusing && !inside.has(box.zoneId)) role = 'dim'
    parts.push(...zonePrimitives(box, {
      zoneId: box.zoneId, role, color: role === 'highlight' ? HIGHLIGHT_COLOR : box.color, deviceIds: [],
    }))
  }

  // Items in a highlighted location always count; the rest are the nearest to the focus.
  let items = scene.items
  const total = items.length
  if (total > maxItems) {
    const focus = [...highlighted].map(id => boxById.get(id)).filter(Boolean)
    const fx = focus.length ? focus.reduce((s, b) => s + b.x + b.w / 2, 0) / focus.length : (scene.bounds.min.x + scene.bounds.max.x) / 2
    const fy = focus.length ? focus.reduce((s, b) => s + b.y + b.d / 2, 0) / focus.length : (scene.bounds.min.y + scene.bounds.max.y) / 2
    const keep = item => highlighted.has(item.zoneId) || item.deviceIds.some(id => selected.has(id))
    const rest = items.filter(item => !keep(item))
      .sort((a, b) => Math.hypot(a.x - fx, a.y - fy) - Math.hypot(b.x - fx, b.y - fy) || a.id.localeCompare(b.id))
    items = [...items.filter(keep), ...rest].slice(0, maxItems)
  }

  for (const item of items) {
    const isSelected = item.deviceIds.some(id => selected.has(id))
    const zoneRole = focusing && !inside.has(item.zoneId) && !shells.has(item.zoneId) ? 'dim' : 'solid'
    const role = isSelected ? 'highlight' : zoneRole
    const fields = { zoneId: item.zoneId, deviceIds: item.deviceIds, itemId: item.id, role }
    const from = parts.length
    if (item.kind === 'case') {
      const open = item.deviceIds.some(id => openCaseIds.includes(id)) && item.contents > 0
      if (open) {
        parts.push(boxOf(item, { ...fields, part: 'case-body', color: '#33373d', role: 'shell', rounded: CASE_RADIUS_CM }))
        parts.push(...caseContents(item, devices, products))
      } else {
        parts.push(...casePrimitives(item, { role }))
        if (item.contents > 0) parts.push({ kind: 'badge', text: String(item.contents), cx: item.x + item.w / 2, cy: item.y + item.d / 2, cz: item.z + item.h + 6, itemId: item.id })
      }
      turn(parts, from, item)
      continue
    }
    parts.push(boxOf(item, {
      ...fields, part: item.kind,
      color: isSelected ? HIGHLIGHT_COLOR : (item.kind === 'fill' ? '#7a9a8a' : hue(item.productId)),
      dashed: item.defaulted, count: item.count,
    }))
    if (item.count > 1 && item.kind !== 'fill') {
      parts.push({ kind: 'badge', text: String(item.count), cx: item.x + item.w / 2, cy: item.y + item.d / 2, cz: item.z + item.h + 6, itemId: item.id })
    }
    turn(parts, from, item)
  }
  for (const p of parts) if (p.kind === 'box' && p.texture == null && TEXTURE_OF[p.part]) p.texture = TEXTURE_OF[p.part]
  return { parts, shown: items.length, total, opacityOf: role => ROLE_OPACITY[role] ?? 1 }
}

export { ROLE_OPACITY }

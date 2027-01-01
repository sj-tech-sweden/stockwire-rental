// The data side of the 3D warehouse view: location and device data in, a plain description of the
// scene out (boxes, device groups, bounds) with the problems found in the data. No WebGL here,
// so all of it is testable; the renderer only draws what this returns.
//
// Coordinates are centimetres on the shared floor plan, as the 2D map stores them: x and y on the
// floor, z up. A location's `pos_*` is its corner at the lowest x, y and z; `rotation` turns it
// about its own centre. Children are stored in the same absolute coordinates as their parents.

import { FLOOR, connectorHoles, elevatorStops, insideOutline, isConnector, planShape, shapesOverlap, stairsArrive } from './building-floors'
import { alikeAreas, areaWith, mapAreas } from './map-areas'
import { rectInZone, shapeOfZone } from './room-shape'
import { typeColor } from './zone-colors'

export const LARGE_ITEM_CM = 30 // an item whose longest known side is at least this is drawn alone
export const WALL_CM = 2
export const BIN_CAPACITY = 20 // items a bin holds before it is drawn full
const PILE_CM = 120 // units counted by quantity are piled up to this wide, deep and high
const TOLERANCE_CM = 1
const MIN_FRAME_RADIUS_CM = 60 // a small target is shown with its surroundings, not filling the view
export const BOARD_THICKNESS_CM = 3 // how thick a shelf board is drawn, whatever height it is stored with
const BOARD_MAX_HEIGHT_CM = 10 // a "shelf" this thin is a board of a rack, not a standalone unit

// Height used when a location has none, by type (the same sizes the location presets use).
const TYPE_HEIGHT_CM = { warehouse: 230, rack: 230, shelf: 40, bin: 35, pallet: 15, stage: 100, truck: 250, workshop: 230, floor: 250, stairs: 300, elevator: 530 }
const DEFAULT_HEIGHT_CM = 230

// Sizes for things that have no dimensions (width, depth, height), flagged as defaults.
const DEFAULT_ITEM_CM = { case: [80, 50, 50], consumable: [10, 10, 5], accessory: [10, 10, 5], other: [30, 30, 15] }

const SOLID_KINDS = new Set(['rack', 'shelf_unit', 'bin', 'pallet', 'platform'])

// What a location is drawn as. A rack is a frame, a thin shelf inside a rack (or on its own) is a
// board, a taller shelf is a stand-alone open shelf unit.
export function shapeOf(zone, parent) {
  const type = zone.zone_type || 'rack'
  const height = Number(zone.map_height) || 0
  if (type === 'bin') return 'bin'
  if (type === 'rack') return 'rack'
  if (type === 'shelf') return parent?.zone_type === 'rack' || (height > 0 && height <= BOARD_MAX_HEIGHT_CM) ? 'board' : 'shelf_unit'
  if (type === 'pallet') return 'pallet'
  if (type === 'warehouse') return 'floor' // a room
  if (type === FLOOR) return 'storey' // a floor of a building with several
  if (isConnector(zone)) return type
  return 'platform' // stage, truck, workshop and any type added later
}

const num = value => (value == null || value === '' ? null : Number(value))
const positive = value => Number.isFinite(value) && value > 0

// --- Locations ---------------------------------------------------------------------

function zoneBox(zone, parent, depth) {
  const x = num(zone.pos_x)
  const y = num(zone.pos_y)
  const w = num(zone.map_width)
  const d = num(zone.map_depth)
  if (x == null || y == null || !positive(w) || !positive(d)) return null
  const type = zone.zone_type || 'rack'
  const z = num(zone.pos_z) ?? 0
  const rawHeight = num(zone.map_height)
  const h = positive(rawHeight) ? rawHeight : (TYPE_HEIGHT_CM[type] ?? DEFAULT_HEIGHT_CM)
  const rotation = ((Number(zone.rotation) || 0) % 360 + 360) % 360
  // The box round the turned rectangle (a quarter turn just swaps the sides).
  const turned = (rotation * Math.PI) / 180
  const sideOf = (a, b, sin, cos) => Math.round((Math.abs(a * cos) + Math.abs(b * sin)) * 1000) / 1000
  const cx = x + w / 2
  const cy = y + d / 2
  const fw = sideOf(w, d, Math.sin(turned), Math.cos(turned))
  const fd = sideOf(d, w, Math.sin(turned), Math.cos(turned))
  const kind = shapeOf(zone, parent)
  return {
    id: zone.id,
    zoneId: zone.id,
    parentId: zone.parent_id ?? null,
    kind,
    // A room that is not a rectangle: its outline (and holes), cm from the box corner.
    shape: kind === 'floor' || kind === 'platform' || kind === 'storey' ? shapeOfZone(zone) : null,
    type,
    depth,
    label: zone.name || zone.code || '',
    code: zone.code || '',
    color: zone.color || typeColor(type),
    ownColor: Boolean(zone.color), // chosen by the user, so every part of it gets that colour
    x, y, z, w, d, h, rotation,
    // The floor area it covers once turned, for fitting and overlap checks.
    footprint: { x0: cx - fw / 2, y0: cy - fd / 2, x1: cx + fw / 2, y1: cy + fd / 2 },
    heightKnown: positive(rawHeight),
  }
}

const overlaps = (a, b, slack = TOLERANCE_CM) => a.x0 < b.x1 - slack && b.x0 < a.x1 - slack && a.y0 < b.y1 - slack && b.y0 < a.y1 - slack
const inside = (inner, outer) => inner.x0 >= outer.x0 - TOLERANCE_CM && inner.y0 >= outer.y0 - TOLERANCE_CM
  && inner.x1 <= outer.x1 + TOLERANCE_CM && inner.y1 <= outer.y1 + TOLERANCE_CM
const zOverlap = (a, b) => a.z < b.z + b.h - TOLERANCE_CM && b.z < a.z + a.h - TOLERANCE_CM

const isConnectorBox = box => box.kind === 'stairs' || box.kind === 'elevator'
const zoneOfBox = box => ({ pos_x: box.x, pos_y: box.y, map_width: box.w, map_depth: box.d, rotation: box.rotation, map_shape: box.shape })

// What goes up through a floor it is under (a rack that is only fine where the building is open to the
// roof), and stairs and elevators that lead nowhere.
function checkFloors(zones, boxById, findings) {
  const boxes = [...boxById.values()]
  const storeys = boxes.filter(box => box.kind === 'storey')
  const chain = (box) => {
    const ids = [box.zoneId]
    for (let up = boxById.get(box.parentId); up && ids.length < 20; up = boxById.get(up.parentId)) ids.push(up.zoneId)
    return ids
  }
  const chains = storeys.length ? new Map(boxes.map(box => [box.zoneId, chain(box)])) : null
  const rootOf = box => chains.get(box.zoneId).at(-1)
  for (const floor of storeys) {
    const shape = planShape(zoneOfBox(floor))
    const through = new Set(boxes.filter(box => box !== floor && !isConnectorBox(box) && box.kind !== 'storey' && rootOf(box) === rootOf(floor)
      && box.z < floor.z - TOLERANCE_CM && box.z + box.h > floor.z + TOLERANCE_CM
      && !chains.get(box.zoneId).includes(floor.zoneId) && !chains.get(floor.zoneId).includes(box.zoneId)
      && overlaps(box.footprint, floor.footprint) && shapesOverlap(planShape(zoneOfBox(box), TOLERANCE_CM), shape)).map(box => box.zoneId))
    for (const id of through) {
      const box = boxById.get(id)
      if (through.has(box.parentId)) continue // said once, for the rack and not for each shelf
      findings.push({ code: 'zone_through_floor', severity: 'warning', zoneId: id, otherZoneId: floor.zoneId, name: box.label, otherName: floor.label })
    }
  }
  for (const zone of zones) {
    if (!isConnector(zone) || !boxById.has(zone.id)) continue
    const box = boxById.get(zone.id)
    const base = { severity: 'warning', zoneId: zone.id, name: box.label }
    if (box.kind === 'stairs' && !stairsArrive({ ...zone, map_height: box.h }, zones)) findings.push({ code: 'stairs_no_floor', ...base })
    if (box.kind === 'elevator' && box.stops.length < 2) findings.push({ code: 'elevator_one_stop', ...base })
  }
}

function checkLocations(zones, boxById, findings) {
  for (const zone of zones) {
    const box = boxById.get(zone.id)
    const base = { zoneId: zone.id, name: zone.name || zone.code }
    if (!box) {
      const hasPosition = num(zone.pos_x) != null && num(zone.pos_y) != null
      findings.push({ code: hasPosition ? 'zone_no_size' : 'zone_no_position', severity: 'warning', ...base })
      continue
    }
    if (!box.heightKnown) findings.push({ code: 'zone_no_height', severity: 'info', ...base })
    if (box.rotation % 90 !== 0) findings.push({ code: 'zone_rotation_not_right_angle', severity: 'warning', ...base, rotation: box.rotation })
    const parent = box.parentId != null ? boxById.get(box.parentId) : null
    if (parent) {
      const sticksOut = box.shape
        ? !insideOutline(zoneOfBox(box), zoneOfBox(parent), 2)
        : !inside(box.footprint, parent.footprint) || (parent.shape && !rectInZone(zoneOfBox(parent), box.footprint, TOLERANCE_CM))
      if (sticksOut) {
        findings.push({ code: 'zone_outside_parent', severity: 'warning', ...base, parentId: parent.zoneId })
      } else if (isConnectorBox(box)) {
        // Stairs and elevators reach other floors: their height is checked against those.
      } else if ((box.z < parent.z - TOLERANCE_CM && box.kind !== 'storey') || (parent.kind !== 'board' && box.z + box.h > parent.z + parent.h + TOLERANCE_CM)) {
        // A basement floor is below the building. A board is a surface things stand on, so what stands on it may be taller than the board.
        findings.push({ code: 'zone_taller_than_parent', severity: 'warning', ...base, parentId: parent.zoneId })
      }
    }
  }
  // With more than one address, each has a map of its own: say what that needs to be right.
  const areas = mapAreas(zones)
  if (areas.length > 1) {
    for (const zone of areas.find(area => !area.key)?.roots || []) findings.push({ code: 'zone_no_address', severity: 'warning', zoneId: zone.id, name: zone.name || zone.code })
    for (const [a, b] of alikeAreas(areas)) findings.push({ code: 'zone_address_alike', severity: 'info', zoneId: a.id, otherZoneId: b.id, name: a.name || a.code, otherName: b.name || b.code })
  }
  checkFloors(zones, boxById, findings)
  // Siblings that stand on each other: same parent (or address), same floor area and same heights.
  const byParent = new Map()
  for (const box of boxById.values()) {
    const key = box.parentId ?? `address ${areaWith(areas, box.zoneId)?.key}`
    if (!byParent.has(key)) byParent.set(key, [])
    byParent.get(key).push(box)
  }
  for (const siblings of byParent.values()) {
    for (let i = 0; i < siblings.length; i += 1) {
      for (let j = i + 1; j < siblings.length; j += 1) {
        const a = siblings[i]
        const b = siblings[j]
        // A floor and what stands below it is another check (see checkFloors).
        if ((a.kind === 'storey') !== (b.kind === 'storey')) continue
        if (a.kind === 'storey' && !shapesOverlap(planShape(zoneOfBox(a), TOLERANCE_CM), planShape(zoneOfBox(b), TOLERANCE_CM))) continue
        if (overlaps(a.footprint, b.footprint) && zOverlap(a, b)) {
          findings.push({ code: 'zone_overlap', severity: 'warning', zoneId: a.zoneId, otherZoneId: b.zoneId, name: a.label, otherName: b.label })
        }
      }
    }
  }
}

// --- Devices -----------------------------------------------------------------------

export function productDims(product) {
  const w = num(product?.width_cm)
  const d = num(product?.depth_cm)
  const h = num(product?.height_cm)
  if (!positive(w) || !positive(d) || !positive(h)) return null
  return { w, d, h }
}

function defaultDims(product) {
  const type = product?.product_type
  const key = type === 'case' ? 'case' : (type === 'consumable' || type === 'accessory' ? type : 'other')
  const [w, d, h] = DEFAULT_ITEM_CM[key]
  return { w, d, h }
}

const IN_STOCK = new Set(['available', 'reserved', 'maintenance', 'quarantine'])
export const isPlaced = device => IN_STOCK.has(device.status || 'available')

// The case a device stands in. None when that case is not there itself: out on a job without the
// device, or with no location. Then the device stands on its own.
export function carrierOf(device, devicesById, depth = 0) {
  const parent = device.case_device_id != null && depth < 10 ? devicesById.get(device.case_device_id) : null
  return parent && isPlaced(parent) && effectiveZoneId(parent, devicesById, depth + 1) != null ? parent : null
}

// How the units of a product in one location are named, to select and highlight them.
export const stockKey = (productId, zoneId) => `${productId}-${zoneId}`

// The location a device is drawn in: that of the case it is in, otherwise its own.
export function effectiveZoneId(device, devicesById, depth = 0) {
  const parent = carrierOf(device, devicesById, depth)
  if (parent) return effectiveZoneId(parent, devicesById, depth + 1)
  return device.location_zone_id ?? null
}

function sizeBucket(longest) {
  if (longest < 10) return '<10'
  if (longest < 30) return '10-30'
  if (longest < 60) return '30-60'
  if (longest < 100) return '60-100'
  if (longest < 200) return '100-200'
  return '200+'
}
export const SIZE_BUCKETS = ['<10', '10-30', '30-60', '60-100', '100-200', '200+']

// Lays items out in a location's floor area left to right, front to back, wrapping upward when
// the floor is full. Deterministic: the same items always land in the same places.
function layout(items, inner, floorZ) {
  let x = inner.x0
  let y = inner.y0
  let z = floorZ
  let rowDepth = 0
  let layerHeight = 0
  let overflow = false
  const width = Math.max(inner.x1 - inner.x0, 1)
  const depth = Math.max(inner.y1 - inner.y0, 1)
  for (const item of items) {
    if (x > inner.x0 && x + item.w > inner.x0 + width + TOLERANCE_CM) {
      x = inner.x0
      y += rowDepth
      rowDepth = 0
    }
    if (y > inner.y0 && y + item.d > inner.y0 + depth + TOLERANCE_CM) {
      z += layerHeight
      y = inner.y0
      x = inner.x0
      rowDepth = 0
      layerHeight = 0
      overflow = true
    }
    item.x = x
    item.y = y
    item.z = z
    x += item.w
    rowDepth = Math.max(rowDepth, item.d)
    layerHeight = Math.max(layerHeight, item.h)
  }
  return { overflow, top: z + layerHeight }
}

export const hasMapPosition = device => (device?.map_x != null && device?.map_y != null) || Boolean(device?.map_rotation) || Boolean(device?.map_z) || device?.map_on_device_id != null

// Things with no position of their own stand in the middle of the location: the block they make
// is centred on the floor area, not pushed into its corner.
function centerBlock(items, inner) {
  if (!items.length) return
  const x0 = Math.min(...items.map(item => item.x))
  const x1 = Math.max(...items.map(item => item.x + item.w))
  const y0 = Math.min(...items.map(item => item.y))
  const y1 = Math.max(...items.map(item => item.y + item.d))
  // A block bigger than the floor stays where the flow put it, instead of overhanging both walls.
  const dx = x1 - x0 > inner.x1 - inner.x0 ? 0 : (inner.x0 + inner.x1) / 2 - (x0 + x1) / 2
  const dy = y1 - y0 > inner.y1 - inner.y0 ? 0 : (inner.y0 + inner.y1) / 2 - (y0 + y1) / 2
  for (const item of items) {
    item.x += dx
    item.y += dy
  }
}

// A position is the offset (cm) of the device's centre from the centre of the location, kept inside
// the floor area when the device fits in it.
function placeManual(items, box, inner, floorZ) {
  const cx = (box.footprint.x0 + box.footprint.x1) / 2
  const cy = (box.footprint.y0 + box.footprint.y1) / 2
  const clamp = (value, lo, hi) => (hi < lo ? (lo + hi) / 2 : Math.min(Math.max(value, lo), hi))
  for (const item of items) {
    // A turned device takes up more room along each side: keep that extent inside the floor.
    const a = (item.rotation * Math.PI) / 180
    const ex = Math.abs(item.w * Math.cos(a)) + Math.abs(item.d * Math.sin(a))
    const ey = Math.abs(item.w * Math.sin(a)) + Math.abs(item.d * Math.cos(a))
    const mx = clamp(cx + item.mapX, inner.x0 + ex / 2, inner.x1 - ex / 2)
    const my = clamp(cy + item.mapY, inner.y0 + ey / 2, inner.y1 - ey / 2)
    item.x = mx - item.w / 2
    item.y = my - item.d / 2
    item.z = floorZ
  }
}

// Devices stacked on another (or raised) stand on top of it: z is the top of the supporting device
// plus how far it is raised, and with no spot of its own it is centred on the one it stands on.
// What it stands on is found among everything drawn in the same location; chains work, a loop or
// a missing support falls back to the floor.
function stackManual(manual, all, floorZ) {
  const byDevice = new Map()
  for (const item of all) {
    const ids = item.kind === 'group' ? item.deviceIds : [item.deviceIds[0]]
    for (const id of ids) if (!byDevice.has(id)) byDevice.set(id, item)
  }
  const done = new Set()
  const resolve = (item, seen) => {
    if (done.has(item)) return
    const support = item.supportId != null ? byDevice.get(item.supportId) : null
    if (support && support !== item && !seen.has(support)) {
      seen.add(item)
      if (manual.includes(support)) resolve(support, seen)
      item.z = support.z + support.h + item.mapZ
      if (!item.ownXY) {
        item.x = support.x + support.w / 2 - item.w / 2
        item.y = support.y + support.d / 2 - item.d / 2
      }
    } else {
      item.z = floorZ + item.mapZ
    }
    done.add(item)
  }
  for (const item of manual) resolve(item, new Set())
}

function groupSize(unit, count) {
  const columns = Math.max(1, Math.ceil(Math.sqrt(count)))
  const rows = Math.ceil(count / columns)
  return { w: unit.w * columns, d: unit.d * rows, h: unit.h }
}

// How the units of a product counted by quantity are piled: flat first, then upward, within the room
// there is. What does not fit is drawn as a full pile.
export function pileOf(unit, count, room) {
  const across = (size, space) => Math.max(1, Math.floor(Math.min(space, PILE_CM) / size))
  const [cx, cy, cz] = [across(unit.w, room.w), across(unit.d, room.d), across(unit.h, room.h)]
  let nx = 0
  let ny = 0
  let nz = 0
  do {
    nz += 1
    const layer = Math.ceil(count / nz)
    ny = Math.min(cy, Math.ceil(layer / Math.min(cx, Math.ceil(Math.sqrt((layer * unit.d) / unit.w)))))
    nx = Math.min(cx, Math.ceil(layer / ny))
  } while (nx * ny * nz < count && nz < cz)
  return { w: nx * unit.w, d: ny * unit.d, h: nz * unit.h, nx, ny, holds: nx * ny * nz }
}

// Where piles can stand next to what is already there: beside it or in front of it, whichever is
// larger. Null when they have to go on top.
function freeArea(items, inner, units, full) {
  if (!items.length) return inner
  if (full) return null
  const size = area => (area.x1 - area.x0) * (area.y1 - area.y0)
  const beside = { ...inner, x0: Math.max(...items.map(item => item.x + item.w)) }
  const front = { ...inner, y0: Math.max(...items.map(item => item.y + item.d)) }
  const width = Math.max(...units.map(unit => unit.w)) * units.length
  const depth = Math.max(...units.map(unit => unit.d))
  return [beside, front].filter(area => area.x1 - area.x0 >= width && area.y1 - area.y0 >= depth).sort((a, b) => size(b) - size(a))[0] || null
}

// How high things can be piled in a location: on a shelf board, up to the next one or the top of the rack.
function roomAbove(box, boxById) {
  if (box.kind === 'pallet') return PILE_CM
  if (box.kind !== 'board') return box.h
  const parent = boxById.get(box.parentId)
  const next = [...boxById.values()].filter(other => other.kind === 'board' && other.parentId === box.parentId && other.z > box.z + BOARD_THICKNESS_CM && overlaps(other.footprint, box.footprint))
  const top = Math.min(...next.map(other => other.z), parent && !next.length ? parent.z + parent.h : Infinity)
  return top - box.z - BOARD_THICKNESS_CM
}

function buildDeviceItems({ devices, products, stockLevels, boxById, zoneById, findings }) {
  const productById = new Map((products || []).map(product => [product.id, product]))
  const devicesById = new Map((devices || []).map(device => [device.id, device]))
  const stats = { devices: 0, placed: 0, undrawn: 0, unlocated: 0, defaulted: 0, longestSides: Object.fromEntries(SIZE_BUCKETS.map(b => [b, 0])) }
  const inCase = new Map() // case device id -> device ids inside it
  const perZone = new Map()
  const missingDims = new Map() // product id -> device count
  const unlocated = new Map() // product id -> devices with no location

  for (const device of devices || []) {
    if (!isPlaced(device)) continue
    stats.devices += 1
    const product = productById.get(device.product_id)
    const dims = productDims(product)
    if (dims) stats.longestSides[sizeBucket(Math.max(dims.w, dims.d, dims.h))] += 1
    else missingDims.set(device.product_id, (missingDims.get(device.product_id) || 0) + 1)

    let outer = carrierOf(device, devicesById)
    if (outer) {
      // It counts for the case it is in and for every case that one is in.
      for (let depth = 0; outer && depth < 10; depth += 1) {
        if (!inCase.has(outer.id)) inCase.set(outer.id, [])
        inCase.get(outer.id).push(device.id)
        outer = carrierOf(outer, devicesById)
      }
      // It sits where its case sits, whatever location it was last recorded in.
      continue
    }
    const zoneId = effectiveZoneId(device, devicesById)
    if (zoneId == null) {
      unlocated.set(device.product_id, (unlocated.get(device.product_id) || 0) + 1)
      continue
    }
    if (!perZone.has(zoneId)) perZone.set(zoneId, [])
    perZone.get(zoneId).push(device)
  }

  // Units counted by quantity, by location. One that is not drawn is in the data check itself.
  const stockIn = new Map()
  const stockNoDims = new Set()
  for (const level of stockLevels || []) {
    const product = productById.get(level.product_id)
    if (!product || !(level.on_hand > 0) || !zoneById.has(level.zone_id)) continue
    if (!productDims(product)) stockNoDims.add(product.id)
    if (!boxById.has(level.zone_id)) continue
    if (!stockIn.has(level.zone_id)) stockIn.set(level.zone_id, [])
    stockIn.get(level.zone_id).push({ product, count: level.on_hand, level })
    if (!perZone.has(level.zone_id)) perZone.set(level.zone_id, [])
  }

  const items = []
  for (const [zoneId, zoneDevices] of perZone) {
    const box = boxById.get(zoneId)
    if (!box) {
      stats.undrawn += zoneDevices.length
      if (zoneById.has(zoneId)) findings.push({ code: 'devices_in_undrawn_zone', severity: 'warning', zoneId, count: zoneDevices.length, name: zoneById.get(zoneId).name })
      continue
    }
    const stock = (stockIn.get(zoneId) || []).sort((a, b) => a.product.id - b.product.id)
    const placed = []
    const manual = [] // devices with a position of their own in the location
    const groups = new Map()
    for (const device of zoneDevices) {
      const product = productById.get(device.product_id)
      const known = productDims(product)
      const longest = known ? Math.max(known.w, known.d, known.h) : 0
      const isCase = product?.product_type === 'case'
      if (box.kind !== 'bin' && hasMapPosition(device)) {
        // Put there by hand (a case, or something standing on the floor): it keeps its own spot
        // and is not part of the group or the flow of the rest.
        const dims = known || defaultDims(product)
        manual.push({
          id: `device-${device.id}`, kind: isCase ? 'case' : 'device', zoneId, deviceId: device.id, deviceIds: [device.id, ...(inCase.get(device.id) || [])],
          productId: device.product_id, count: 1, contents: (inCase.get(device.id) || []).length, ...dims, defaulted: !known,
          mapX: Number(device.map_x ?? 0), mapY: Number(device.map_y ?? 0), rotation: Number(device.map_rotation || 0), positioned: true,
          mapZ: Number(device.map_z || 0), supportId: device.map_on_device_id ?? null, ownXY: device.map_x != null && device.map_y != null,
        })
        if (!known) stats.defaulted += 1
        continue
      }
      if (box.kind !== 'bin' && known && longest >= LARGE_ITEM_CM) {
        const dims = known
        placed.push({
          id: `device-${device.id}`, kind: isCase ? 'case' : 'device', zoneId, deviceId: device.id, deviceIds: [device.id, ...(inCase.get(device.id) || [])],
          productId: device.product_id, count: 1, contents: (inCase.get(device.id) || []).length, ...dims, defaulted: false,
        })
      } else if (isCase) {
        // A case in a bin or one with no size is still a case, at a size we guessed.
        const dims = known || defaultDims(product)
        placed.push({
          id: `device-${device.id}`, kind: 'case', zoneId, deviceId: device.id, deviceIds: [device.id, ...(inCase.get(device.id) || [])],
          productId: device.product_id, count: 1, contents: (inCase.get(device.id) || []).length, ...dims, defaulted: !known,
        })
        if (!known) {
          stats.defaulted += 1
          findings.push({ code: 'case_no_dimensions', severity: 'warning', productId: device.product_id, deviceId: device.id, name: product?.name || '' })
        }
      } else {
        const key = device.product_id
        if (!groups.has(key)) groups.set(key, { product, ids: [] })
        groups.get(key).ids.push(device.id)
      }
    }
    if (box.kind === 'bin') {
      // Contents of a bin are one fill, not a mesh per thing.
      const ids = [...groups.values()].flatMap(group => group.ids).concat(placed.flatMap(item => item.deviceIds))
      if (ids.length || stock.length) {
        const innerH = Math.max(box.h - WALL_CM, 1)
        const volume = Math.max(box.w - 2 * WALL_CM, 1) * Math.max(box.d - 2 * WALL_CM, 1) * innerH
        // Units counted by quantity can be many and tiny: go by their size when it is known.
        const filled = stock.reduce((sum, { product, count }) => {
          const dims = productDims(product)
          return sum + (dims ? (dims.w * dims.d * dims.h * count) / volume : count / BIN_CAPACITY)
        }, ids.length / BIN_CAPACITY)
        const fraction = Math.min(1, filled)
        placed.length = 0
        items.push({
          id: `fill-${zoneId}`, kind: 'fill', zoneId, deviceIds: ids, stockKeys: stock.map(({ product }) => stockKey(product.id, zoneId)), count: ids.length + stock.reduce((sum, row) => sum + row.count, 0), productId: null,
          x: box.footprint.x0 + WALL_CM, y: box.footprint.y0 + WALL_CM, z: box.z + WALL_CM,
          w: Math.max(box.footprint.x1 - box.footprint.x0 - 2 * WALL_CM, 1), d: Math.max(box.footprint.y1 - box.footprint.y0 - 2 * WALL_CM, 1),
          h: Math.max(innerH * fraction, 1), defaulted: false, fraction,
        })
      }
      continue
    }
    const groupItems = []
    for (const [productId, group] of groups) {
      const known = productDims(group.product)
      const unit = known || defaultDims(group.product)
      if (!known) stats.defaulted += group.ids.length
      groupItems.push({
        id: `group-${zoneId}-${productId}`, kind: 'group', zoneId, deviceIds: group.ids, productId, count: group.ids.length,
        ...groupSize(unit, group.ids.length), defaulted: !known,
      })
    }
    // On a board or a pallet the things stand on top of it; in a frame or box they stand on its floor.
    const surface = box.kind === 'board' || box.kind === 'pallet'
    const floorZ = box.kind === 'board' ? box.z + Math.min(box.h, BOARD_THICKNESS_CM) : box.z + (surface ? box.h : 0)
    const inner = { x0: box.footprint.x0 + WALL_CM, y0: box.footprint.y0 + WALL_CM, x1: box.footprint.x1 - WALL_CM, y1: box.footprint.y1 - WALL_CM }
    const ordered = [...placed.sort((a, b) => a.deviceId - b.deviceId), ...groupItems.sort((a, b) => a.productId - b.productId)]
    const result = layout(ordered, inner, floorZ)
    const pile = (product, count, unit, room) => {
      const { w, d, h } = pileOf(unit, count, room)
      return { id: `stock-${zoneId}-${product.id}`, kind: 'group', stock: true, stockKeys: [stockKey(product.id, zoneId)], zoneId, deviceIds: [], productId: product.id, count, unit, w, d, h, defaulted: !productDims(product) }
    }
    // Piles that were put somewhere by hand keep their own spot, like devices.
    for (const { product, count, level } of stock.filter(row => hasMapPosition(row.level))) {
      manual.push({
        ...pile(product, count, productDims(product) || defaultDims(product), { w: inner.x1 - inner.x0, d: inner.y1 - inner.y0, h: roomAbove(box, boxById) }),
        mapX: Number(level.map_x ?? 0), mapY: Number(level.map_y ?? 0), rotation: Number(level.map_rotation || 0), positioned: true, mapZ: 0, supportId: null, ownXY: true,
      })
    }
    const loose = stock.filter(row => !hasMapPosition(row.level))
    if (loose.length) {
      // One pile per product counted by quantity, side by side where the devices leave room.
      const units = loose.map(({ product }) => productDims(product) || defaultDims(product))
      const area = freeArea(ordered, inner, units, result.overflow)
      const from = area ? floorZ : result.top
      const room = { w: ((area || inner).x1 - (area || inner).x0) / loose.length, d: (area || inner).y1 - (area || inner).y0, h: roomAbove(box, boxById) - (from - floorZ) }
      const piles = loose.map(({ product, count }, i) => pile(product, count, units[i], room))
      const piled = layout(piles, area || inner, from)
      result.top = Math.max(result.top, piled.top)
      result.overflow ||= piled.overflow || !area
      ordered.push(...piles)
    }
    centerBlock(ordered, inner)
    placeManual(manual, box, inner, floorZ)
    stackManual(manual, [...ordered, ...manual], floorZ)
    if (result.overflow || result.top > box.z + box.h + (surface ? 200 : TOLERANCE_CM)) {
      findings.push({ code: 'items_do_not_fit', severity: 'info', zoneId, name: box.label, count: ordered.length })
    }
    for (const item of [...ordered, ...manual]) {
      if (item.defaulted) findings.push({ code: 'dimensions_assumed', severity: 'info', zoneId, productId: item.productId, deviceId: item.deviceId ?? null, count: item.count })
    }
    items.push(...ordered, ...manual)
  }
  stats.placed = items.reduce((sum, item) => sum + (item.kind === 'fill' ? item.deviceIds.length : item.stock ? 0 : item.count), 0)

  stats.unlocated = [...unlocated.values()].reduce((sum, count) => sum + count, 0)
  if (stats.unlocated) {
    // Worst first, so the products to place first are at the top.
    const products = [...unlocated].sort((a, b) => b[1] - a[1] || a[0] - b[0])
      .map(([productId, count]) => ({ productId, count, name: productById.get(productId)?.name || '' }))
    findings.push({ code: 'devices_no_location', severity: 'warning', count: stats.unlocated, products })
  }

  for (const [productId, count] of missingDims) {
    const product = productById.get(productId)
    findings.push({ code: 'product_no_dimensions', severity: 'info', productId, name: product?.name || '', count, isCase: product?.product_type === 'case' })
  }
  for (const productId of stockNoDims) {
    if (!missingDims.has(productId)) findings.push({ code: 'product_no_dimensions', severity: 'info', productId, name: productById.get(productId).name || '' })
  }
  return { items, stats }
}

// --- The scene ---------------------------------------------------------------------

export function buildWarehouseScene({ zones = [], devices = [], products = [], stockLevels = [], siteId = null, defaultSiteId = null } = {}) {
  const zoneById = new Map(zones.map(zone => [zone.id, zone]))
  const inSite = zone => siteId == null || (zone.effective_site_id ?? defaultSiteId) === siteId
  const siteZones = zones.filter(inSite)

  const depthOf = (zone) => {
    let depth = 0
    let current = zone
    while (current?.parent_id != null && depth < 20) {
      current = zoneById.get(current.parent_id)
      depth += 1
    }
    return depth
  }
  const boxById = new Map()
  const omitted = []
  for (const zone of siteZones) {
    const box = zoneBox(zone, zoneById.get(zone.parent_id), depthOf(zone))
    if (box) boxById.set(zone.id, box)
    else omitted.push(zone.id)
  }

  // The openings stairs and elevators make in the floors they go through, and where elevators stop.
  const connectors = siteZones.filter(zone => isConnector(zone) && boxById.has(zone.id)).map(zone => ({ ...zone, map_height: boxById.get(zone.id).h }))
  if (connectors.length) {
    for (const box of boxById.values()) {
      if (box.kind === 'storey' || box.kind === 'floor') box.cuts = connectorHoles({ ...zoneOfBox(box), pos_z: box.z }, connectors)
      if (box.kind === 'elevator') box.stops = elevatorStops({ ...zoneById.get(box.zoneId), map_height: box.h }, siteZones)
    }
  }

  const findings = []
  checkLocations(siteZones, boxById, findings)

  const deviceById = new Map((devices || []).map(d => [d.id, d]))
  const siteZoneIds = new Set(siteZones.map(zone => zone.id))
  const siteDevices = (devices || []).filter((device) => {
    const zoneId = effectiveZoneId(device, deviceById)
    return zoneId == null || siteZoneIds.has(zoneId)
  })
  const { items, stats } = buildDeviceItems({ devices: siteDevices, products, stockLevels, boxById, zoneById: new Map(siteZones.map(z => [z.id, z])), findings })

  const boxes = [...boxById.values()].sort((a, b) => a.depth - b.depth || a.id - b.id)
  const all = [...boxes.map(box => ({ x0: box.footprint.x0, y0: box.footprint.y0, z0: box.z, x1: box.footprint.x1, y1: box.footprint.y1, z1: box.z + box.h }))]
  const bounds = all.length
    ? {
      min: { x: Math.min(...all.map(b => b.x0)), y: Math.min(...all.map(b => b.y0)), z: Math.min(...all.map(b => b.z0)) },
      max: { x: Math.max(...all.map(b => b.x1)), y: Math.max(...all.map(b => b.y1)), z: Math.max(...all.map(b => b.z1)) },
    }
    : null

  return { boxes, items, bounds, omitted, findings, stats }
}

// What the data check should tell the user about, grouped and counted.
export function summarizeFindings(findings) {
  const byCode = {}
  for (const finding of findings) {
    byCode[finding.code] ||= { code: finding.code, severity: finding.severity, count: 0, findings: [] }
    byCode[finding.code].count += 1
    byCode[finding.code].findings.push(finding)
  }
  const order = { warning: 0, info: 1 }
  return Object.values(byCode).sort((a, b) => order[a.severity] - order[b.severity] || b.count - a.count)
}

// How much of the product data a 3D view can use: products with devices or a quantity in stock, and
// how many of those have all three dimensions.
export function dimensionCoverage(devices, products, stockLevels = []) {
  const used = new Set([...(devices || []).filter(isPlaced), ...stockLevels.filter(level => level.on_hand > 0)].map(row => row.product_id))
  const byId = new Map((products || []).map(product => [product.id, product]))
  let withDims = 0
  for (const id of used) if (productDims(byId.get(id))) withDims += 1
  return { products: used.size, withDimensions: withDims, missing: used.size - withDims }
}

// --- The camera --------------------------------------------------------------------

function unionOf(rects) {
  return rects.reduce((acc, r) => ({
    x0: Math.min(acc.x0, r.x0), y0: Math.min(acc.y0, r.y0), z0: Math.min(acc.z0, r.z0),
    x1: Math.max(acc.x1, r.x1), y1: Math.max(acc.y1, r.y1), z1: Math.max(acc.z1, r.z1),
  }), { x0: Infinity, y0: Infinity, z0: Infinity, x1: -Infinity, y1: -Infinity, z1: -Infinity })
}

// Does the segment from a to b pass through the box (slab test)?
function segmentHitsBox(a, b, box) {
  let t0 = 0
  let t1 = 1
  for (const axis of ['x', 'y', 'z']) {
    const lo = box[`${axis}0`]
    const hi = box[`${axis}1`]
    const delta = b[axis] - a[axis]
    if (Math.abs(delta) < 1e-9) {
      if (a[axis] < lo || a[axis] > hi) return false
    } else {
      let near = (lo - a[axis]) / delta
      let far = (hi - a[axis]) / delta
      if (near > far) [near, far] = [far, near]
      t0 = Math.max(t0, near)
      t1 = Math.min(t1, far)
      if (t0 > t1) return false
    }
  }
  return true
}

const ancestorsOf = (box, boxById) => {
  const ids = new Set()
  let current = box
  while (current?.parentId != null && ids.size < 20) {
    ids.add(current.parentId)
    current = boxById.get(current.parentId)
  }
  return ids
}

// Is an item one of the chosen devices or piles, or does it hold one (a case, a bin)?
export function isChosen(deviceIds, stockKeys) {
  const devices = new Set(deviceIds)
  const stock = new Set(stockKeys)
  return item => Boolean(item.deviceIds?.some(id => devices.has(id)) || item.stockKeys?.some(key => stock.has(key)))
}

// Where to put the camera so the highlighted locations are in view: looking at their centre from
// a distance that fits them, from the side with the least in the way. The parents of a
// highlighted location do not count as in the way (the view draws them as a see-through shell).
export function framingFor(scene, highlightZoneIds, focusDeviceIds = [], { fovDegrees = 45, elevationDegrees = 35, margin = 1.4, azimuths = 8, stockKeys = [] } = {}) {
  const boxById = new Map(scene.boxes.map(box => [box.zoneId, box]))
  const targets = (highlightZoneIds || []).map(id => boxById.get(id)).filter(Boolean)
  const items = (scene.items || []).filter(item => (highlightZoneIds || []).includes(item.zoneId))
  if (!targets.length) return null
  // Selected devices and piles that are drawn: frame those, not the whole location they stand in (a room would
  // put the camera in the middle of the room, far from the device).
  const focused = (scene.items || []).filter(isChosen(focusDeviceIds || [], stockKeys))
  const rects = focused.length ? focused.map(item => ({ x0: item.x, y0: item.y, z0: item.z, x1: item.x + item.w, y1: item.y + item.d, z1: item.z + item.h })) : [
    ...targets.map(box => ({ x0: box.footprint.x0, y0: box.footprint.y0, z0: box.z, x1: box.footprint.x1, y1: box.footprint.y1, z1: box.z + box.h })),
    ...items.map(item => ({ x0: item.x, y0: item.y, z0: item.z, x1: item.x + item.w, y1: item.y + item.d, z1: item.z + item.h })),
  ]
  const union = unionOf(rects)
  const target = { x: (union.x0 + union.x1) / 2, y: (union.y0 + union.y1) / 2, z: (union.z0 + union.z1) / 2 }
  const radius = Math.max(Math.hypot(union.x1 - union.x0, union.y1 - union.y0, union.z1 - union.z0) / 2, MIN_FRAME_RADIUS_CM)
  const distance = (radius / Math.sin((fovDegrees * Math.PI) / 360)) * margin

  const ignore = new Set(targets.map(box => box.zoneId))
  for (const box of targets) for (const id of ancestorsOf(box, boxById)) ignore.add(id)
  const blockers = scene.boxes
    .filter(box => !ignore.has(box.zoneId) && SOLID_KINDS.has(box.kind))
    // A box that holds the target (a room or floor) is not in the way either.
    .map(box => ({ box, rect: { x0: box.footprint.x0, y0: box.footprint.y0, z0: box.z, x1: box.footprint.x1, y1: box.footprint.y1, z1: box.z + box.h } }))
    .filter(({ rect }) => !(rect.x0 <= target.x && target.x <= rect.x1 && rect.y0 <= target.y && target.y <= rect.y1 && rect.z0 <= target.z && target.z <= rect.z1))

  const elevation = (elevationDegrees * Math.PI) / 180
  const candidates = []
  for (let i = 0; i < azimuths; i += 1) {
    // Starting from the front (the bottom of the 2D map, y growing downward) and going round, so ties keep the front.
    const azimuth = (i * 360) / azimuths
    const a = (azimuth * Math.PI) / 180
    const position = {
      x: target.x + Math.sin(a) * Math.cos(elevation) * distance,
      y: target.y + Math.cos(a) * Math.cos(elevation) * distance,
      z: target.z + Math.sin(elevation) * distance,
    }
    const blocked = blockers.filter(({ rect }) => segmentHitsBox(position, target, rect)).length
    candidates.push({ azimuth, position, blocked })
  }
  const best = candidates.reduce((winner, candidate) => (candidate.blocked < winner.blocked ? candidate : winner), candidates[0])
  return {
    target,
    distance,
    azimuthDegrees: best.azimuth,
    elevationDegrees,
    position: best.position,
    blocked: best.blocked,
    candidates,
    radius,
  }
}

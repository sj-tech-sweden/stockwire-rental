// Buildings with more than one floor. A location of the type "floor" is a floor of the building it is
// in: its height (pos_z) is how high you stand on it, its outline (map_shape, with holes) is how far it
// reaches. The ground floor needs no location: it is everything that is in no floor. A floor that covers
// only a part of the building leaves the rest open, from the ground up to the roof.
//
// Stairs and elevators are locations too. Stairs rise from their own height to the top of their box, up
// towards the back (smaller y, before they are turned); an elevator stops at every floor it reaches.
// Pure: zones in, plain data out, in the plan's centimetres.

import { pointInRing, pointInShape, rectangleRing, shapeOfZone, shapeProblems, toLocal, toPlan } from './room-shape'

export const FLOOR = 'floor'
export const GROUND = 'ground'
export const LANDING_CM = 45 // a height difference that is a step, not another floor
export const STAIR_REACH_CM = 40 // how far beyond the top step, or beside an elevator, the floor may begin

const n = value => (Number.isFinite(Number(value)) ? Number(value) : 0)
export const isConnector = zone => zone?.zone_type === 'stairs' || zone?.zone_type === 'elevator'
export const drawable = zone => zone?.pos_x != null && zone?.pos_y != null && n(zone.map_width) > 0 && n(zone.map_depth) > 0

const byIdOf = zones => new Map(zones.map(zone => [zone.id, zone]))
function* upwards(byId, zone) {
  const seen = new Set()
  for (let current = zone; current && !seen.has(current.id); current = byId.get(current.parent_id)) {
    seen.add(current.id)
    yield current
  }
}
// The floor a location is on (itself when it is one); null on the ground floor.
export function floorOf(zones, id, byId = byIdOf(zones)) {
  for (const zone of upwards(byId, byId.get(id))) if (zone.zone_type === FLOOR) return zone
  return null
}
function rootOf(byId, zone) {
  let root = zone
  for (const current of upwards(byId, zone)) root = current
  return root
}

// How high the ground is of the building a location is in.
export const groundOf = (zones, zone) => n(rootOf(byIdOf(zones), zone).pos_z)

// The floors to choose from, lowest first: [{ key, z, floors }]. z is the height above the ground of the
// building. Floors at the same height (two halves, or the first floors of two buildings) are one choice.
// Empty while there is no floor but the ground.
export function levelsOf(zones) {
  const byId = byIdOf(zones)
  const levels = [{ key: GROUND, z: 0, floors: [] }]
  const floors = zones.filter(zone => zone.zone_type === FLOOR)
    .map(zone => ({ zone, z: n(zone.pos_z) - n(rootOf(byId, zone).pos_z) }))
    .sort((a, b) => a.z - b.z || a.zone.id - b.zone.id)
  for (const { zone, z } of floors) {
    const same = levels.find(level => Math.abs(level.z - z) <= LANDING_CM)
    if (same) same.floors.push(zone)
    else levels.push({ key: String(zone.id), z, floors: [zone] })
  }
  return levels.length > 1 ? levels.sort((a, b) => a.z - b.z) : []
}
// The level a remembered choice (GROUND or the id of a floor) stands for now; null when it is gone.
export const levelWith = (levels, choice) => (choice == null ? null : levels.find(level => level.key === choice || level.floors.some(zone => String(zone.id) === String(choice))) || null)
// The choice for the level a location is on.
export function levelChoiceOf(zones, id) {
  const floor = floorOf(zones, id)
  return floor ? String(floor.id) : GROUND
}
export const levelName = (level, t) => [...new Set(level.floors.map(zone => zone.name || zone.code))].join(', ') || t('inventory.floors.ground')

// What one level shows: the locations on it, those above it (not shown), and those below it. The
// building itself, and stairs and elevators that pass the level, belong to every level they reach.
export function levelParts(zones, level) {
  const own = new Set()
  const above = new Set()
  const below = new Set()
  if (!level) return { own, above, below }
  const byId = byIdOf(zones)
  const levels = levelsOf(zones)
  const heightOf = (floor) => levels.find(item => item.floors.includes(floor))?.z ?? 0
  const holders = new Set(zones.filter(zone => zone.zone_type === FLOOR).flatMap(zone => [...upwards(byId, zone)].slice(1).map(z => z.id)))
  for (const zone of zones) {
    if (isConnector(zone)) {
      const z0 = n(zone.pos_z) - n(rootOf(byId, zone).pos_z)
      if (z0 > level.z + LANDING_CM) above.add(zone.id)
      else if (z0 + n(zone.map_height) >= level.z - LANDING_CM) own.add(zone.id)
      else below.add(zone.id)
      continue
    }
    const floor = floorOf(zones, zone.id, byId)
    if (!floor && holders.has(zone.id)) { own.add(zone.id); continue }
    const z = floor ? heightOf(floor) : 0
    if (z === level.z) own.add(zone.id)
    else (z > level.z ? above : below).add(zone.id)
  }
  return { own, above, below }
}

// --- Outlines on the plan -------------------------------------------------------------------------

const localShape = zone => shapeOfZone(zone) || { outline: rectangleRing(n(zone.map_width), n(zone.map_depth)), holes: [], openings: [] }
const ringOnPlan = (zone, ring, inset = 0) => {
  const w = n(zone.map_width)
  const d = n(zone.map_depth)
  const sx = Math.max(w - 2 * inset, 1) / w
  const sy = Math.max(d - 2 * inset, 1) / d
  return ring.map(([x, y]) => { const p = toPlan(zone, { x: (x - w / 2) * sx, y: (y - d / 2) * sy }); return [p.x, p.y] })
}
export function planShape(zone, inset = 0) {
  const shape = localShape(zone)
  return { outline: ringOnPlan(zone, shape.outline, inset), holes: shape.holes.map(hole => ringOnPlan(zone, hole)) }
}

const cross = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
const edgesCross = (a, b) => a.some((p, i) => {
  const q = a[(i + 1) % a.length]
  return b.some((r, j) => {
    const s = b[(j + 1) % b.length]
    return cross(r, s, p) * cross(r, s, q) < 0 && cross(p, q, r) * cross(p, q, s) < 0
  })
})
// Do two outlines with holes cover any of the same floor?
export function shapesOverlap(a, b) {
  const ringsA = [a.outline, ...a.holes]
  const ringsB = [b.outline, ...b.holes]
  if (ringsA.some(p => ringsB.some(q => edgesCross(p, q)))) return true
  const at = ([x, y]) => ({ x, y })
  return a.outline.some(p => pointInShape(at(p), b)) || b.outline.some(p => pointInShape(at(p), a))
}
// Is a location's whole outline inside another one's (its edge included)?
export function insideOutline(inner, outer, slack = 1) {
  const shape = planShape(outer)
  return planShape(inner).outline.every(([x, y]) => [[0, 0], [slack, 0], [-slack, 0], [0, slack], [0, -slack], [slack, slack], [-slack, -slack], [slack, -slack], [-slack, slack]]
    .some(([dx, dy]) => pointInShape({ x: x + dx, y: y + dy }, shape)))
}
export const covers = (zone, point) => {
  const local = toLocal(zone, point)
  return pointInShape({ x: local.x + n(zone.map_width) / 2, y: local.y + n(zone.map_depth) / 2 }, localShape(zone))
}

// The part of a building that the floors at one height leave open round a point, as a rectangle; null
// when it is not that simple.
export function openPart(building, floors, point) {
  const boxOf = zone => ({ x0: n(zone.pos_x), y0: n(zone.pos_y), x1: n(zone.pos_x) + n(zone.map_width), y1: n(zone.pos_y) + n(zone.map_depth) })
  if (!building || !drawable(building) || [building, ...floors].some(zone => n(zone.rotation) % 360 !== 0) || shapeOfZone(building)) return null
  const open = boxOf(building)
  const boxes = floors.filter(drawable).map(boxOf)
  for (const box of boxes.filter(b => b.y0 < point.y && b.y1 > point.y)) {
    if (box.x1 <= point.x) open.x0 = Math.max(open.x0, box.x1)
    else if (box.x0 >= point.x) open.x1 = Math.min(open.x1, box.x0)
    else return null
  }
  for (const box of boxes.filter(b => b.x0 < open.x1 && b.x1 > open.x0)) {
    if (box.y1 <= point.y) open.y0 = Math.max(open.y0, box.y1)
    else if (box.y0 >= point.y) open.y1 = Math.min(open.y1, box.y0)
  }
  const part = { x: open.x0, y: open.y0, w: open.x1 - open.x0, d: open.y1 - open.y0 }
  return part.w >= 10 && part.d >= 10 ? part : null
}

// --- Stairs and elevators ---------------------------------------------------------------------------

// Does a stairway or elevator go through (or up to) the floor of `slab`, so that floor is open there?
export function passes(connector, slab) {
  const z = n(slab.pos_z)
  return n(connector.pos_z) < z - LANDING_CM && n(connector.pos_z) + n(connector.map_height) >= z - LANDING_CM
}

// The holes stairs and elevators make in a floor, in cm from the corner of its box, so nobody has to
// cut them by hand. One that is not wholly inside the floor, or in a hole already, makes none.
export function connectorHoles(slab, connectors) {
  const w = n(slab.map_width)
  const d = n(slab.map_depth)
  const shape = localShape(slab)
  const holes = []
  for (const connector of connectors) {
    if (!passes(connector, slab)) continue
    const hole = ringOnPlan(connector, rectangleRing(n(connector.map_width), n(connector.map_depth))).map(([x, y]) => {
      const p = toLocal(slab, { x, y })
      return [p.x + w / 2, p.y + d / 2]
    })
    const outside = hole.some(([x, y]) => x < -1 || y < -1 || x > w + 1 || y > d + 1)
    if (outside) continue
    // Against a wall: a hair inside, so the hole does not touch the edge.
    const inset = hole.map(([x, y]) => [Math.min(Math.max(x, 1), w - 1), Math.min(Math.max(y, 1), d - 1)])
    const middle = { x: inset.reduce((sum, p) => sum + p[0], 0) / 4, y: inset.reduce((sum, p) => sum + p[1], 0) / 4 }
    if (shape.holes.some(ring => pointInRing(middle, ring))) continue
    if (shapeProblems({ ...shape, holes: [...shape.holes, ...holes, inset] }).length) continue
    holes.push(inset)
  }
  return holes
}

// Where an elevator stops: [{ z, floor }], lowest first, with the ground (floor null) when it reaches it.
export function elevatorStops(elevator, zones) {
  const byId = byIdOf(zones)
  const ground = rootOf(byId, elevator)
  const z0 = n(elevator.pos_z)
  const z1 = z0 + n(elevator.map_height)
  const reach = planShape({ ...elevator, map_shape: null, pos_x: n(elevator.pos_x) - STAIR_REACH_CM, pos_y: n(elevator.pos_y) - STAIR_REACH_CM, map_width: n(elevator.map_width) + 2 * STAIR_REACH_CM, map_depth: n(elevator.map_depth) + 2 * STAIR_REACH_CM })
  const stops = []
  const add = (z, floor) => {
    // Room to stand is needed between the floor and the top of the shaft.
    if (z >= z0 - LANDING_CM && z <= z1 - 100 && !stops.some(stop => Math.abs(stop.z - z) <= LANDING_CM)) stops.push({ z, floor })
  }
  for (const zone of zones) if (zone.zone_type === FLOOR && drawable(zone) && rootOf(byId, zone) === ground && shapesOverlap(reach, planShape(zone))) add(n(zone.pos_z), zone)
  if (ground !== elevator && ground.zone_type !== FLOOR) add(n(ground.pos_z), null)
  return stops.sort((a, b) => a.z - b.z)
}

// Do stairs end at a floor: is there one at their top, just beyond the last step?
export function stairsArrive(stairs, zones) {
  const byId = byIdOf(zones)
  const ground = rootOf(byId, stairs)
  const top = n(stairs.pos_z) + n(stairs.map_height)
  const beyond = toPlan(stairs, { x: 0, y: -n(stairs.map_depth) / 2 - STAIR_REACH_CM })
  const near = zone => Math.abs(n(zone.pos_z) - top) <= LANDING_CM && covers(zone, beyond)
  return near(ground) || zones.some(zone => zone.zone_type === FLOOR && drawable(zone) && rootOf(byId, zone) === ground && near(zone))
}

// --- A new floor, stairway or elevator ---------------------------------------------------------------

export const STOREY_CM = 300 // from one floor to the next, when nothing else says
const HEADROOM_CM = 230

// The height and size a new one starts with in `building` (the location it is put in), at the height
// `from` where it is drawn: a floor goes there, or above the highest one, and covers the building; stairs reach
// the next floor up and an elevator all of them.
export function newInBuilding(zones, type, building, from = null) {
  const byId = byIdOf(zones)
  const ground = building ? rootOf(byId, building) : null
  const base = n(ground?.pos_z)
  const start = from ?? n(building?.pos_z)
  const heights = zones.filter(zone => zone.zone_type === FLOOR && ground && zone !== building && rootOf(byId, zone) === ground).map(zone => n(zone.pos_z)).sort((a, b) => a - b)
  if (building?.zone_type === FLOOR) heights.push(n(building.pos_z))
  if (type === FLOOR) {
    const holder = building?.zone_type === FLOOR ? ground : building
    // Without a building there is nothing to be above.
    const z = from ?? (ground ? Math.max(base, ...heights) + STOREY_CM : 0)
    const room = n(ground?.pos_z) + n(ground?.map_height) - z
    const shape = holder ? shapeOfZone(holder) : null
    return {
      pos_z: z, map_height: room >= 100 ? Math.min(room, STOREY_CM - 20) : STOREY_CM - 20,
      ...(holder && drawable(holder) ? {
        pos_x: n(holder.pos_x), pos_y: n(holder.pos_y), map_width: n(holder.map_width), map_depth: n(holder.map_depth), rotation: n(holder.rotation),
        ...(shape ? { map_shape: { outline: shape.outline, holes: shape.holes, openings: [] } } : {}),
      } : {}),
    }
  }
  const above = [base, ...heights].filter(z => z > start + LANDING_CM)
  if (type === 'stairs') return { map_width: 120, map_depth: 420, map_height: above.length ? Math.min(...above) - start : STOREY_CM }
  return { map_width: 200, map_depth: 200, map_height: (above.length ? Math.max(...above) - start : STOREY_CM) + HEADROOM_CM }
}

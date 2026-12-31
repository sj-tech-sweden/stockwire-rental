import { describe, expect, it } from 'vitest'
import {
  GROUND, connectorHoles, elevatorStops, levelChoiceOf, levelParts, levelWith, levelsOf, newInBuilding, stairsArrive,
} from '../../src/utils/building-floors'
import { createZone, placeAt, placeZone } from '../../src/utils/layout-editor'
import { pointInShape, pointInside } from '../../src/utils/room-shape'
import { drawPlan } from '../../src/utils/warehouse-plan'
import { buildWarehouseScene } from '../../src/utils/warehouse-scene'
import { elevatorAt, standingAt, walkBounds, walkColliders, walkStartFor, walkStep, walkSurfaces, walkWalls } from '../../src/utils/warehouse-walk'

const zone = (id, zone_type, over = {}) => ({
  id, name: `Z${id}`, code: `Z${id}`, zone_type, parent_id: 1, pos_x: 0, pos_y: 0, pos_z: 0,
  map_width: 100, map_depth: 50, map_height: 200, rotation: 0, ...over,
})
// 20 x 10 m, 7 m high. A half floor at 3 m over the left half; the right half is open to the roof.
const building = zone(1, 'warehouse', { parent_id: null, map_width: 2000, map_depth: 1000, map_height: 700 })
const half = zone(2, 'floor', { name: 'Upper', pos_z: 300, map_width: 1000, map_depth: 1000, map_height: 280 })
const groundRack = zone(3, 'rack', { pos_x: 100, pos_y: 100 })
const upperRack = zone(4, 'rack', { parent_id: 2, pos_x: 100, pos_y: 100, pos_z: 300 })
const tall = zone(5, 'rack', { pos_x: 1500, pos_y: 100, map_height: 600 })
// From the front (y 900) up towards the back (y 500), inside the half floor.
const stairs = zone(6, 'stairs', { pos_x: 400, pos_y: 500, map_width: 120, map_depth: 400, map_height: 300 })
const elevator = zone(7, 'elevator', { pos_x: 700, pos_y: 500, map_width: 200, map_depth: 200, map_height: 530 })
const zones = [building, half, groundRack, upperRack, tall, stairs, elevator]
const codes = list => buildWarehouseScene({ zones: list }).findings.map(f => `${f.code}:${f.zoneId}`)

describe('levels', () => {
  it('has none while there is only the ground floor', () => {
    expect(levelsOf([building, groundRack])).toEqual([])
  })
  it('lists the ground, the floors above and a basement, and takes floors at one height together', () => {
    const levels = levelsOf([...zones, zone(8, 'floor', { pos_x: 1000, pos_z: 310, map_width: 500 }), zone(9, 'floor', { pos_z: -250 })])
    expect(levels.map(level => [level.z, level.floors.map(f => f.id)])).toEqual([[-250, [9]], [0, []], [300, [2, 8]]])
    expect(levelWith(levels, '8').key).toBe('2')
    expect(levelWith(levels, '99')).toBeNull()
  })
  it('counts height from the ground of the building', () => {
    expect(levelsOf([{ ...building, pos_z: 100 }, { ...half, pos_z: 400 }])[1].z).toBe(300)
  })
  it('knows the floor a location is on', () => {
    expect(levelChoiceOf(zones, 4)).toBe('2')
    expect(levelChoiceOf(zones, 5)).toBe(GROUND)
  })
  it('hides what is above the floor shown and fades what is below', () => {
    const [ground, upper] = levelsOf(zones)
    const down = levelParts(zones, ground)
    expect([...down.above]).toEqual([2, 4])
    expect([...down.own]).toEqual([1, 3, 5, 6, 7])
    const up = levelParts(zones, upper)
    expect([...up.below]).toEqual([3, 5])
    expect(up.own.has(6)).toBe(true) // stairs belong to both ends
  })
  it('leaves the hidden floors out of the drawing', () => {
    const scene = buildWarehouseScene({ zones })
    const [ground, upper] = levelsOf(zones)
    const drawn = level => drawPlan(scene, { level: levelParts(zones, level), levelZ: level.z }).parts
    expect(drawn(ground).some(p => p.zoneId === 2 || p.zoneId === 4)).toBe(false)
    expect(drawn(upper).find(p => p.zoneId === 3).role).toBe('dim')
    expect(drawn(upper).find(p => p.zoneId === 4).role).toBe('solid')
  })
  it('has solid floors while walking, also when something else is highlighted', () => {
    const walked = drawPlan(buildWarehouseScene({ zones }), { highlightZoneIds: [3], solidFloors: true }).parts
    expect(walked.filter(p => p.zoneId === 2).every(p => p.role === 'solid' && p.opacity === 1)).toBe(true)
    expect(walked.find(p => p.zoneId === 4).role).toBe('dim')
  })
})

describe('data check', () => {
  it('has nothing to say about a tall rack in the open part, stairs and an elevator', () => {
    expect(codes(zones)).toEqual([])
  })
  it('finds a rack that goes through the floor above, once', () => {
    const shelf = zone(8, 'shelf', { parent_id: 5, pos_x: 500, pos_y: 100, pos_z: 280, map_height: 40 })
    expect(codes([building, half, { ...tall, pos_x: 500 }, shelf])).toEqual(['zone_through_floor:5'])
  })
  it('lets it stand in a hole', () => {
    const hole = { outline: [[0, 0], [1000, 0], [1000, 1000], [0, 1000]], holes: [[[450, 50], [700, 50], [700, 300], [450, 300]]] }
    expect(codes([building, { ...half, map_shape: hole }, { ...tall, pos_x: 500 }])).toEqual([])
  })
  it('finds two floors in the same place, not two halves side by side', () => {
    const other = zone(8, 'floor', { pos_x: 1000, pos_z: 300, map_width: 1000, map_depth: 1000, map_height: 280 })
    expect(codes([building, half, other])).toEqual([])
    expect(codes([building, half, { ...other, pos_x: 800 }])).toEqual(['zone_overlap:2'])
  })
  it('accepts a floor with the outline of an L-shaped building, and a basement', () => {
    const map_shape = { outline: [[0, 0], [2000, 0], [2000, 400], [1000, 400], [1000, 1000], [0, 1000]], holes: [] }
    const cellar = zone(9, 'floor', { pos_z: -250, map_width: 500, map_depth: 400, map_height: 230 })
    expect(codes([{ ...building, map_shape }, { ...half, map_width: 2000, map_shape }, cellar])).toEqual([])
  })
  it('finds stairs and elevators that lead nowhere', () => {
    expect(codes([building, half, { ...stairs, map_height: 200 }])).toEqual(['stairs_no_floor:6'])
    expect(codes([building, half, { ...stairs, pos_x: 1400 }])).toEqual(['stairs_no_floor:6'])
    expect(codes([building, half, { ...elevator, pos_x: 1500 }])).toEqual(['elevator_one_stop:7'])
  })
})

describe('stairs and elevators', () => {
  it('arrive in the direction they are turned', () => {
    // At the edge of the half floor: going up to the left reaches it, to the right does not.
    const side = { ...stairs, pos_x: 1140, pos_y: 300 }
    expect(stairsArrive({ ...side, rotation: 270 }, zones)).toBe(true)
    expect(stairsArrive({ ...side, rotation: 90 }, zones)).toBe(false)
  })
  it('open the floor they come through, also against a wall, but not the one they start on', () => {
    expect(connectorHoles(half, [stairs, elevator])).toHaveLength(2)
    expect(connectorHoles(half, [{ ...stairs, pos_x: 0 }])[0][0]).toEqual([1, 500])
    expect(connectorHoles(building, [stairs, elevator])).toEqual([])
    expect(connectorHoles(half, [{ ...stairs, pos_x: 950 }])).toEqual([]) // only partly inside
  })
  it('stops at the floors it is at', () => {
    expect(elevatorStops(elevator, zones).map(stop => [stop.z, stop.floor?.id ?? null])).toEqual([[0, null], [300, 2]])
    expect(elevatorStops({ ...elevator, map_height: 300 }, zones)).toHaveLength(1)
  })
})

describe('drawing on a floor', () => {
  const [ground, upper] = levelsOf(zones)
  it('puts a location in the floor that is shown', () => {
    expect(placeAt(zones, { x: 900, y: 900 }, { level: upper })).toEqual({ parentId: 2 })
    expect(placeAt(zones, { x: 900, y: 900 }, { level: ground })).toEqual({ parentId: 1 })
    expect(placeAt(zones, { x: 1800, y: 900 }, { level: upper })).toBeNull() // open there
    const made = createZone(zones, new Map(), { type: 'rack', rect: { x: 900, y: 900 }, parentId: 2 })
    expect(made.draft.get(made.id).pos_z).toBe(300)
  })
  it('draws anywhere on the ground, also when a part of it is a floor of its own', () => {
    const list = [...zones, zone(8, 'floor', { pos_x: 1500, map_width: 500, map_depth: 500 })]
    expect(placeAt(list, { x: 900, y: 900 }, { level: levelsOf(list)[0] })).toEqual({ parentId: 1 })
  })
  it('puts a new floor over the whole building, above the others', () => {
    const place = placeAt(zones, { x: 500, y: 500 }, { type: 'floor', level: ground })
    const made = createZone(zones, new Map(), { type: 'floor', rect: { x: 500, y: 500 }, ...place })
    expect(made.draft.get(made.id)).toMatchObject({ parent_id: 1, pos_x: 0, pos_y: 0, pos_z: 600, map_width: 2000, map_depth: 1000, map_height: 100 })
  })
  it('puts it in the building, not in a room on the ground floor', () => {
    const room = zone(8, 'warehouse', { pos_x: 400, pos_y: 400, map_width: 300, map_depth: 300 })
    expect(placeAt([...zones, room], { x: 500, y: 500 }, { type: 'floor', level: ground })).toEqual({ parentId: 1 })
  })
  it('fills only the open half with a click there, as high as a floor should be', () => {
    const place = placeAt(zones, { x: 1500, y: 500 }, { type: 'floor', level: upper })
    const made = createZone(zones, new Map(), { type: 'floor', rect: { x: 1500, y: 500 }, ...place })
    expect(made.draft.get(made.id)).toMatchObject({ parent_id: 1, pos_x: 1000, pos_y: 0, pos_z: 300, map_width: 1000, map_depth: 1000, map_height: 280 })
    // An outline is not that simple: the usual size where it was clicked.
    const odd = [{ ...building, map_shape: { outline: [[0, 0], [2000, 0], [2000, 1000], [0, 900]], holes: [] } }, half]
    const one = createZone(odd, new Map(), { type: 'floor', rect: { x: 1500, y: 500 }, ...placeAt(odd, { x: 1500, y: 500 }, { type: 'floor', level: upper }) })
    expect(one.draft.get(one.id)).toMatchObject({ pos_x: 1250, pos_y: 300, pos_z: 300, map_width: 500, map_depth: 400 })
  })
  it('does not make a floor of no size on the edge, or at a height counted twice', () => {
    const full = { ...half, map_width: 2000 }
    expect(placeAt([building, full], { x: 2000, y: 500 }, { type: 'floor', level: levelsOf([building, full])[1] }).fill).toBeNull()
    const nested = [zone(1, 'warehouse', { parent_id: null, pos_x: null }), zone(8, 'warehouse', { ...building, id: 8, parent_id: 1, pos_z: 100 }), { ...half, parent_id: 8, pos_z: 400 }]
    expect(placeAt(nested, { x: 1500, y: 500 }, { type: 'floor', level: levelsOf(nested)[1] }).posZ).toBe(400)
  })
  it('starts beside an elevator on the floor that is shown', () => {
    const start = walkStartFor(buildWarehouseScene({ zones }), [7], [2])
    expect(start.z).toBe(300)
    expect(Math.hypot(start.x - 800, start.y - 600)).toBeLessThan(500)
    expect(walkStartFor(buildWarehouseScene({ zones }), [7], []).z).toBe(0)
  })
  it('leaves a floor on the ground when there is no building', () => {
    expect(newInBuilding([], 'floor', null)).toEqual({ pos_z: 0, map_height: 280 })
  })
  it('gives a floor without a place the height of what is on it', () => {
    const list = [building, { ...half, pos_x: null, pos_y: null }, upperRack]
    expect(placeZone(list, new Map(), 2)).toMatchObject({ pos_z: 300, map_height: 280 })
  })
  it('finds a point inside a U, not in its bend', () => {
    const shape = { outline: [[0, 0], [300, 0], [300, 300], [200, 300], [200, 100], [100, 100], [100, 300], [0, 300]], holes: [] }
    expect(pointInShape({ x: 150, y: 150 }, shape)).toBe(false)
    expect(pointInShape(pointInside(shape), shape)).toBe(true)
  })
  it('lets you walk all of a floor in another building', () => {
    const other = [zone(20, 'warehouse', { parent_id: null, pos_x: 2200, map_width: 1000, map_depth: 1000, map_height: 700 }), zone(21, 'floor', { parent_id: 20, pos_x: 2200, pos_z: 300, map_width: 1000, map_depth: 1000 })]
    const both = buildWarehouseScene({ zones: [building, ...other] })
    const start = walkStartFor(both, [], [21])
    expect(start.z).toBe(300)
    expect(walkBounds(both, start).x1).toBe(3200)
    expect(walkStartFor(both, [21], [21])).toEqual(start) // the floor itself is selected
  })
  it('starts in front of a rack on the floor beside its own when its own is too small', () => {
    const list = [building, zone(2, 'floor', { pos_z: 300, map_width: 300, map_depth: 300 }), zone(8, 'floor', { pos_z: 300, pos_y: 300, map_width: 300, map_depth: 700 }), zone(4, 'rack', { parent_id: 2, pos_x: 90, pos_y: 120, pos_z: 300, map_width: 120, map_depth: 60 })]
    const start = walkStartFor(buildWarehouseScene({ zones: list }), [4], [2, 8])
    expect(start.z).toBe(300)
    expect(start.y).toBeGreaterThan(300)
    expect(start.pitch).not.toBe(0) // it looks at the rack
  })
  it('stays near a floor on the ground of a smaller building', () => {
    const list = [building, zone(20, 'warehouse', { parent_id: null, pos_x: 4000, map_width: 1000, map_depth: 800 }), zone(21, 'floor', { parent_id: 20, pos_x: 4000, map_width: 1000, map_depth: 800 })]
    expect(walkStartFor(buildWarehouseScene({ zones: list }), [21], []).x).toBeGreaterThan(3000)
  })
  it('puts a room or stairs on the floor, not in the rack that stands there', () => {
    const list = [...zones, zone(8, 'rack', { parent_id: 2, pos_x: 850, pos_y: 850, pos_z: 300, map_width: 100, map_depth: 100 })]
    const at = type => placeAt(list, { x: 900, y: 900 }, { type, level: upper })
    expect(at('shelf')).toEqual({ parentId: 8 })
    expect(at('warehouse')).toEqual({ parentId: 2 })
    expect(at('stairs')).toEqual({ parentId: 2 })
  })
  it('puts the other half at the same height', () => {
    const place = placeAt(zones, { x: 1500, y: 500 }, { type: 'floor', level: upper })
    const made = createZone(zones, new Map(), { type: 'floor', rect: { x: 1000, y: 0, w: 1000, d: 1000 }, ...place })
    expect(made.draft.get(made.id)).toMatchObject({ parent_id: 1, pos_x: 1000, pos_z: 300, map_width: 1000 })
  })
  it('makes stairs reach the next floor and an elevator the highest', () => {
    const list = [building, half, zone(8, 'floor', { pos_z: 560 })]
    expect(newInBuilding(list, 'stairs', building).map_height).toBe(300)
    expect(newInBuilding(list, 'stairs', half).map_height).toBe(260)
    expect(newInBuilding(list, 'elevator', building).map_height).toBe(790)
  })
})

describe('walking', () => {
  const scene = buildWarehouseScene({ zones })
  const surfaces = walkSurfaces(scene)
  const walk = (from, forward, yaw = 0) => walkStep(from, { forward }, yaw, walkColliders(scene), walkBounds(scene), undefined, walkWalls(scene, { all: true }), surfaces)

  it('goes up the stairs, onto the floor, and down again', () => {
    const top = walk({ x: 460, y: 950, z: 0 }, 550)
    expect(top.z).toBe(300)
    expect(top.y).toBeCloseTo(400)
    const down = walk(top, 550, Math.PI)
    expect(down.z).toBe(0)
    expect(down.y).toBeCloseTo(950)
  })
  it('stops at an open edge, also in long steps', () => {
    const at = walk({ x: 900, y: 900, z: 300 }, 500, -Math.PI / 2)
    expect(at.z).toBe(300)
    expect(at.x).toBeGreaterThan(980)
    expect(at.x).toBeLessThanOrEqual(1000)
  })
  it('is only stopped by racks on the same floor', () => {
    const only = buildWarehouseScene({ zones: [building, half, groundRack] })
    const over = walkStep({ x: 150, y: 400, z: 300 }, { forward: 350 }, 0, walkColliders(only), walkBounds(only), undefined, [], walkSurfaces(only))
    expect(over.y).toBeCloseTo(50)
    const under = walkStep({ x: 150, y: 400, z: 0 }, { forward: 350 }, 0, walkColliders(only), walkBounds(only), undefined, [], walkSurfaces(only))
    expect(under.y).toBeGreaterThan(150)
  })
  it('goes down to a basement through the ground floor', () => {
    const cellar = zone(8, 'floor', { pos_z: -300, map_width: 1000, map_depth: 1000, map_height: 280 })
    const downstairs = zone(9, 'stairs', { pos_x: 400, pos_y: 500, pos_z: -300, map_width: 120, map_depth: 400, map_height: 300, parent_id: 8 })
    const deep = buildWarehouseScene({ zones: [building, cellar, downstairs] })
    expect(deep.findings).toEqual([])
    const at = walkStep({ x: 460, y: 400, z: 0 }, { forward: 550 }, Math.PI, [], walkBounds(deep), undefined, [], walkSurfaces(deep))
    expect(at.z).toBe(-300)
  })
  it('knows the elevator you are in, and its floor at every stop', () => {
    expect(elevatorAt(surfaces, { x: 800, y: 600 }).stops).toHaveLength(2)
    expect(standingAt(surfaces, { x: 800, y: 600 }, 300)).toBe(300)
    expect(elevatorAt(surfaces, { x: 100, y: 900 })).toBeNull()
  })
  it('starts on the floor that is shown, or that of the location looked for', () => {
    const start = walkStartFor(scene, [], [2])
    expect(start.z).toBe(300)
    expect(start.x).toBeLessThan(1000)
    expect(walkStartFor(scene, [4]).z).toBe(300)
    expect(walkStartFor(scene, [5]).z).toBe(0)
  })
})

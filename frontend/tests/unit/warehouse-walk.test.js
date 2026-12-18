import { describe, expect, it } from 'vitest'
import { buildWarehouseScene } from '../../src/utils/warehouse-scene'
import {
  forwardOf, rightOf, walkBounds, walkColliders, walkStartFor, walkStep, EYE_HEIGHT_CM, RADIUS_CM,
} from '../../src/utils/warehouse-walk'

const zone = (id, over = {}) => ({
  id, name: `Z${id}`, zone_type: 'rack', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0,
  map_width: 100, map_depth: 50, map_height: 230, rotation: 0, ...over,
})
const room = zone(1, { zone_type: 'warehouse', map_width: 1000, map_depth: 800, map_height: 300 })
const rack = zone(2, { parent_id: 1, pos_x: 400, pos_y: 300, map_width: 120, map_depth: 60 })
const board = zone(3, { zone_type: 'shelf', parent_id: 2, pos_x: 400, pos_y: 300, pos_z: 40, map_width: 120, map_depth: 60, map_height: 3 })
const bin = zone(4, { zone_type: 'bin', parent_id: 1, pos_x: 700, pos_y: 300, map_width: 40, map_depth: 30, map_height: 30 })
const pallet = zone(5, { zone_type: 'pallet', parent_id: 1, pos_x: 100, pos_y: 100, map_width: 120, map_depth: 80, map_height: 15 })
const stage = zone(6, { zone_type: 'stage', parent_id: 1, pos_x: 100, pos_y: 500, map_width: 200, map_depth: 150, map_height: 100 })
const scene = buildWarehouseScene({ zones: [room, rack, board, bin, pallet, stage] })
const bounds = walkBounds(scene)
const colliders = walkColliders(scene)

describe('directions', () => {
  it('looks towards smaller y at yaw 0 and turns left as yaw grows', () => {
    expect(forwardOf(0).y).toBeCloseTo(-1)
    expect(forwardOf(Math.PI / 2).x).toBeCloseTo(-1)
    expect(rightOf(0).x).toBeCloseTo(1)
  })
})

describe('colliders and bounds', () => {
  it('blocks on racks and tall stages, but not pallets, boards, bins or the room', () => {
    expect(colliders.map(c => c.zoneId).sort()).toEqual([2, 6])
  })
  it('keeps you inside the room', () => {
    expect(bounds).toEqual({ x0: 0, y0: 0, x1: 1000, y1: 800 })
  })
})

describe('walkStep', () => {
  it('walks forward and sideways by the given distance', () => {
    const next = walkStep({ x: 500, y: 700 }, { forward: 100, right: 50 }, 0, [], bounds)
    expect(next.x).toBeCloseTo(550)
    expect(next.y).toBeCloseTo(600)
  })
  it('stops at a rack', () => {
    const next = walkStep({ x: 460, y: 400 }, { forward: 100 }, 0, colliders, bounds)
    expect(next).toEqual({ x: 460, y: 400 }) // the rack's front is at y 360, less the radius
  })
  it('slides along a rack instead of stopping dead', () => {
    // Heading up and to the right into the rack's front: the sideways part still goes.
    const next = walkStep({ x: 380, y: 395 }, { forward: 20, right: 20 }, 0, colliders, bounds)
    expect(next.x).toBeCloseTo(400)
    expect(next.y).toBeCloseTo(395)
  })
  it('stays in the room', () => {
    const next = walkStep({ x: 20, y: 20 }, { forward: 500, right: -500 }, 0, colliders, bounds)
    expect(next.x).toBe(RADIUS_CM)
    expect(next.y).toBe(RADIUS_CM)
  })
  it('walks over a pallet', () => {
    const next = walkStep({ x: 160, y: 250 }, { forward: 100 }, 0, colliders, bounds)
    expect(next.y).toBeCloseTo(150)
  })
  it('does not let someone inside an obstacle walk deeper in or through it', () => {
    // 40 cm into the rack's front margin, heading across it.
    let at = { x: 460, y: 340 }
    for (let i = 0; i < 20; i += 1) at = walkStep(at, { forward: 30 }, 0, colliders, bounds)
    expect(at.y).toBeGreaterThan(320) // never got to the far side of the rack (y < 275)
  })
  it('lets someone placed inside an obstacle walk out', () => {
    const next = walkStep({ x: 460, y: 330 }, { forward: -50 }, 0, colliders, bounds)
    expect(next.y).toBeCloseTo(380)
  })
})

describe('walkStartFor', () => {
  it('starts in front of the highlighted location, on the floor, facing it', () => {
    const start = walkStartFor(scene, [4])
    expect(start.y).toBeGreaterThan(315) // below it on the 2D map
    expect(Math.abs(start.yaw)).toBeLessThan(0.3) // looking up the map
    expect(start.x).toBeGreaterThan(bounds.x0)
    expect(start.pitch).toBeLessThanOrEqual(0.01) // the bin is below eye height
    expect(EYE_HEIGHT_CM).toBe(170)
  })
  it('does not start inside a rack, and ignores the rack that holds the target', () => {
    const start = walkStartFor(scene, [3])
    expect(colliders.filter(c => c.zoneId !== 2).some(c => start.x > c.x0 && start.x < c.x1 && start.y > c.y0 && start.y < c.y1)).toBe(false)
  })
  it('moves round to another side when the front is taken by a wall of racks', () => {
    const wall = zone(7, { parent_id: 1, pos_x: 300, pos_y: 380, map_width: 400, map_depth: 40 })
    const crowded = buildWarehouseScene({ zones: [room, rack, board, bin, wall] })
    const start = walkStartFor(crowded, [4])
    const colliding = walkColliders(crowded).some(c => start.x > c.x0 - RADIUS_CM && start.x < c.x1 + RADIUS_CM && start.y > c.y0 - RADIUS_CM && start.y < c.y1 + RADIUS_CM)
    expect(colliding).toBe(false)
  })
  it('can start a walk at a rack placed outside the main room', () => {
    const outside = zone(8, { parent_id: null, pos_x: 1300, pos_y: 300, map_width: 100, map_depth: 50 })
    const wide = buildWarehouseScene({ zones: [room, rack, outside] })
    const start = walkStartFor(wide, [8])
    expect(start.x).toBeGreaterThan(1000) // beside the rack, not back in the room
    expect(Math.abs(start.yaw)).toBeLessThan(0.5)
    const reach = walkBounds(wide, start)
    expect(start.x).toBeLessThan(reach.x1)
  })
  it('starts outside the rack that holds the target', () => {
    const start = walkStartFor(scene, [3])
    expect(start.x > 400 - RADIUS_CM && start.x < 520 + RADIUS_CM && start.y > 300 - RADIUS_CM && start.y < 360 + RADIUS_CM).toBe(false)
  })
  it('starts at the front of the room looking in when nothing is highlighted', () => {
    const start = walkStartFor(scene, [])
    expect(start.y).toBeGreaterThan(600)
    expect(start.yaw).toBe(0)
  })
})

import { describe, expect, it } from 'vitest'
import {
  addHole, centredShape, clearShape, dragVertex, parseHandle, pointInShape, removeHole, removeVertex, rectInZone, scaleShape,
  shapeFromPlan, shapeOfZone, shapeProblems, startShape, vertexHandles, wallSegments,
} from '../../src/utils/room-shape'

const L = [[0, 0], [600, 0], [600, 300], [300, 300], [300, 700], [0, 700]]
const room = (over = {}) => ({ id: 1, pos_x: 1000, pos_y: 500, map_width: 600, map_depth: 700, rotation: 0, map_shape: { outline: L, holes: [] }, ...over })

describe('reading shapes', () => {
  it('reads a shape, and treats a missing or broken one as a rectangle', () => {
    expect(shapeOfZone(room()).outline).toHaveLength(6)
    expect(shapeOfZone({ map_shape: null })).toBeNull()
    expect(shapeOfZone({ map_shape: { outline: [[0, 0], [1, 1]] } })).toBeNull()
    expect(shapeOfZone({ map_shape: { outline: [[0, 0], [1, 1], ['a', 2]] } })).toBeNull()
  })
  it('centres the points on the middle of the box, and gives a rectangle when there is no shape', () => {
    expect(centredShape(room()).outline[0]).toEqual([-300, -350])
    expect(centredShape({ map_width: 100, map_depth: 50 }).outline).toEqual([[-50, -25], [50, -25], [50, 25], [-50, 25]])
  })
})

describe('geometry', () => {
  it('knows what is inside an L and not in a hole', () => {
    const shape = { outline: L, holes: [[[50, 50], [150, 50], [150, 150], [50, 150]]] }
    expect(pointInShape({ x: 100, y: 600 }, shape)).toBe(true)
    expect(pointInShape({ x: 500, y: 600 }, shape)).toBe(false) // the notch of the L
    expect(pointInShape({ x: 100, y: 100 }, shape)).toBe(false) // in the hole
  })
  it('finds crossing edges and holes that are not inside', () => {
    expect(shapeProblems({ outline: L, holes: [] })).toEqual([])
    expect(shapeProblems({ outline: [[0, 0], [100, 100], [100, 0], [0, 100]], holes: [] })).toContain('crossing')
    expect(shapeProblems({ outline: L, holes: [[[400, 400], [500, 400], [500, 500], [400, 500]]] })).toEqual(['hole_outside'])
    expect(shapeProblems({ outline: [[0, 0], [10, 0], [20, 0]], holes: [] })).toEqual(['flat'])
  })
  it('checks that a rectangle is inside the room, also when the room is turned', () => {
    expect(rectInZone(room(), { x0: 1050, y0: 1000, x1: 1150, y1: 1100 })).toBe(true)
    expect(rectInZone(room(), { x0: 1400, y0: 900, x1: 1500, y1: 1000 })).toBe(false) // in the notch
    expect(rectInZone({ id: 2, pos_x: 0, pos_y: 0, map_width: 100, map_depth: 100 }, { x0: 500, y0: 500, x1: 600, y1: 600 })).toBe(true) // no shape: the box check is the caller's
  })
  it('lists the walls with their length', () => {
    const walls = wallSegments({ outline: L, holes: [] })
    expect(walls).toHaveLength(6)
    expect(walls[0]).toMatchObject({ length: 600, angle: 0 })
    expect(walls[1]).toMatchObject({ length: 300, angle: 90 })
  })
})

describe('editing the shape', () => {
  it('draws a room from points on the plan, with the box fitted round them', () => {
    const patch = shapeFromPlan([{ x: 2000, y: 1000 }, { x: 2400, y: 1000 }, { x: 2400, y: 1200 }, { x: 2200, y: 1200 }, { x: 2200, y: 1500 }, { x: 2000, y: 1500 }])
    expect(patch).toMatchObject({ pos_x: 2000, pos_y: 1000, map_width: 400, map_depth: 500 })
    expect(patch.map_shape.outline[2]).toEqual([400, 200])
  })
  it('moves a point and refits the box, keeping the other points where they were', () => {
    const patch = dragVertex(room(), parseHandle('v:o:1'), { x: 1700, y: 500 })
    expect(patch).toMatchObject({ pos_x: 1000, pos_y: 500, map_width: 700, map_depth: 700 })
    expect(patch.map_shape.outline[1]).toEqual([700, 0])
    expect(patch.map_shape.outline[4]).toEqual([300, 700])
  })
  it('keeps the points on the plan where they were when a turned room gets a new corner', () => {
    const turned = room({ rotation: 90 })
    const before = vertexHandles(turned).filter(h => h.kind === 'vertex')
    const handle = parseHandle('v:o:2')
    const point = before[2]
    const patch = dragVertex(turned, handle, { x: point.x + 40, y: point.y })
    const after = vertexHandles({ ...turned, ...patch }).filter(h => h.kind === 'vertex')
    for (const i of [0, 1, 3, 4, 5]) {
      expect(after[i].x).toBeCloseTo(before[i].x, 0)
      expect(after[i].y).toBeCloseTo(before[i].y, 0)
    }
    expect(after[2].x).toBeCloseTo(point.x + 40, 0)
  })
  it('adds a point by dragging the middle of an edge', () => {
    const patch = dragVertex(room(), parseHandle('m:o:0'), { x: 1300, y: 450 })
    expect(patch.map_shape.outline).toHaveLength(7)
    expect(patch.map_shape.outline[1]).toEqual([300, 0])
    expect(patch).toMatchObject({ pos_y: 450, map_depth: 750 })
  })
  it('removes a point, but never below three', () => {
    expect(removeVertex(room(), 'o', 3).map_shape.outline).toHaveLength(5)
    expect(removeVertex({ ...room(), map_shape: { outline: [[0, 0], [10, 0], [0, 10]], holes: [] }, map_width: 10, map_depth: 10 }, 'o', 0)).toBeNull()
  })
  it('adds and removes a hole', () => {
    const withHole = { ...room(), ...addHole(room()) }
    expect(withHole.map_shape.holes).toHaveLength(1)
    expect(shapeProblems(shapeOfZone(withHole))).toEqual([])
    expect(removeHole(withHole, 'h0').map_shape.holes).toEqual([])
    const handles = vertexHandles(withHole)
    expect(handles.some(h => h.id.startsWith('v:h0:'))).toBe(true)
  })
  it('turns a rectangle into a shape with four corners, and a shape back into a rectangle', () => {
    const rect = { id: 3, pos_x: 10, pos_y: 20, map_width: 100, map_depth: 50, rotation: 0 }
    expect(startShape(rect).map_shape.outline).toEqual([[0, 0], [100, 0], [100, 50], [0, 50]])
    expect(clearShape()).toEqual({ map_shape: null })
  })
  it('stretches a shape with the box', () => {
    expect(scaleShape({ outline: L, holes: [] }, 600, 700, 1200, 350).outline[2]).toEqual([1200, 150])
  })
  it('knows its handles', () => {
    expect(parseHandle('v:h2:4')).toEqual({ type: 'v', key: 'h2', index: 4 })
    expect(parseHandle('body')).toBeNull()
    expect(vertexHandles(room()).filter(h => h.kind === 'vertex')).toHaveLength(6)
    expect(vertexHandles(room()).filter(h => h.kind === 'midpoint')).toHaveLength(6)
  })
})

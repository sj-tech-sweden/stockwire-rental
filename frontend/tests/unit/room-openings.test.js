import { describe, expect, it } from 'vitest'
import { shapeProblems, addOpening, moveOpening, openingHandles, removeOpening, scaleShape, shapeKey, shapeOfZone, shapePatch, updateOpening, wallPieces, dragVertex } from '../../src/utils/room-shape'

const room = { pos_x: 1000, pos_y: 500, pos_z: 0, map_width: 600, map_depth: 400, rotation: 0 }
const rect = { outline: [[0, 0], [600, 0], [600, 400], [0, 400]], holes: [], openings: [] }
const withShape = (shape, over = {}) => ({ ...room, ...over, map_shape: shape })

describe('doors, windows and openings', () => {
  it('puts a door on the nearest wall of a plain rectangle, which then has an outline', () => {
    const patch = addOpening(room, { x: 1300, y: 495 }, 'door') // the top wall, 5 cm off
    expect(patch.map_shape.outline).toEqual(rect.outline)
    expect(patch.map_shape.openings).toEqual([{ kind: 'door', x: 300, y: 0, width: 90, height: 210, sill: 0 }])
  })

  it('refuses a click that is nowhere near a wall', () => {
    expect(addOpening(room, { x: 1300, y: 700 }, 'door')).toBeNull()
  })

  it('works on a turned room', () => {
    const turned = { ...room, rotation: 90 } // centre (1300, 700): the box's top wall now faces +x
    const patch = addOpening(turned, { x: 1300 + 200, y: 700 }, 'window')
    expect(patch.map_shape.openings[0]).toMatchObject({ kind: 'window', x: 300, y: 0, sill: 90 })
  })

  it('cuts the wall: a door leaves the wall above it, a window also below', () => {
    const door = { kind: 'door', x: 300, y: 0, width: 100, height: 200, sill: 0 }
    const pieces = wallPieces({ ...rect, openings: [door] }, 250).filter(p => p.y1 === 0 && p.y2 === 0)
    expect(pieces.map(p => [p.x1, p.x2, p.z0, p.z1])).toEqual([[0, 250, 0, 250], [250, 350, 200, 250], [350, 600, 0, 250]])
    const window = { kind: 'window', x: 300, y: 0, width: 100, height: 100, sill: 90 }
    const win = wallPieces({ ...rect, openings: [window] }, 250).filter(p => p.y1 === 0 && p.y2 === 0)
    expect(win.map(p => [p.x1, p.x2, p.z0, p.z1])).toEqual([[0, 250, 0, 250], [250, 350, 0, 90], [250, 350, 190, 250], [350, 600, 0, 250]])
  })

  it('keeps a wall whole without openings and ignores one that has lost its wall', () => {
    expect(wallPieces(rect, 250)).toHaveLength(4)
    const stray = { kind: 'door', x: 300, y: 200, width: 90, height: 210, sill: 0 }
    expect(wallPieces({ ...rect, openings: [stray] }, 250)).toHaveLength(4)
  })

  it('squeezes an opening wider than its wall and keeps overlapping ones apart', () => {
    const wide = { kind: 'opening', x: 300, y: 0, width: 900, height: 200, sill: 0 }
    const top = wallPieces({ ...rect, openings: [wide] }, 250).filter(p => p.y1 === 0 && p.y2 === 0)
    expect(top.map(p => [p.x1, p.x2, p.z0, p.z1])).toEqual([[0, 600, 200, 250]])
    const two = [{ ...wide, x: 200, width: 100 }, { ...wide, x: 230, width: 100 }]
    const overlap = wallPieces({ ...rect, openings: two }, 250).filter(p => p.y1 === 0 && p.y2 === 0 && p.z0 === 0)
    expect(overlap.every(p => p.length > 0)).toBe(true)
  })

  it('moves, resizes and removes an opening', () => {
    const shaped = withShape({ ...rect, openings: [{ kind: 'door', x: 300, y: 0, width: 90, height: 210, sill: 0 }] })
    expect(moveOpening(shaped, 0, { x: 1600, y: 700 }).map_shape.openings[0]).toMatchObject({ x: 600, y: 200 }) // onto the right wall
    expect(updateOpening(shaped, 0, { width: 120 }).map_shape.openings[0].width).toBe(120)
    expect(removeOpening(shaped, 0).map_shape.openings).toEqual([])
    expect(removeOpening(shaped, 3)).toBeNull()
  })

  it('shows a handle in the middle of each opening', () => {
    const shaped = withShape({ ...rect, openings: [{ kind: 'door', x: 300, y: 0, width: 90, height: 210, sill: 0 }] })
    expect(openingHandles(shaped)).toMatchObject([{ id: 'd:0', kind: 'opening', x: 1300, y: 500 }])
  })

  it('follows the room when it is resized or a corner is dragged', () => {
    const scaled = scaleShape({ ...rect, openings: [{ kind: 'door', x: 300, y: 0, width: 90, height: 210, sill: 0 }] }, 600, 400, 1200, 400)
    expect(scaled.openings[0]).toMatchObject({ x: 600, y: 0, width: 90 })
    const shaped = withShape({ ...rect, openings: [{ kind: 'door', x: 300, y: 0, width: 90, height: 210, sill: 0 }] })
    const patch = dragVertex(shaped, { type: 'v', key: 'o', index: 0 }, { x: 900, y: 500 }) // top-left corner 100 cm left
    expect(patch.map_shape.openings[0].width).toBe(90)
    expect(patch.map_shape.openings).toHaveLength(1)
  })

  it('compares a shape with no openings field to one with none', () => {
    expect(shapeKey({ outline: rect.outline, holes: [] })).toBe(shapeKey(rect))
    expect(shapeOfZone(withShape({ outline: rect.outline })).openings).toEqual([])
    expect(shapePatch(room, [[0, 0], [10, 0], [10, 10]]).map_shape.openings).toEqual([])
  })
})

describe('shapes the server would refuse', () => {
  const ring = n => Array.from({ length: n }, (_, i) => [Math.round(1000 * Math.cos((i / n) * 6.2832)), Math.round(1000 * Math.sin((i / n) * 6.2832))])
  it('flags too many corners and coordinates out of range', () => {
    expect(shapeProblems({ outline: ring(200), holes: [] })).not.toContain('too_many')
    expect(shapeProblems({ outline: ring(201), holes: [] })).toContain('too_many')
    expect(shapeProblems({ outline: [[0, 0], [2_000_000, 0], [2_000_000, 500], [0, 500]], holes: [] })).toContain('range')
  })
  it('never makes an opening narrower than a centimetre', () => {
    const tiny = { pos_x: 0, pos_y: 0, map_width: 100, map_depth: 100, rotation: 0, map_shape: { outline: [[0, 0], [100, 0], [100, 100], [0, 100]], holes: [], openings: [] } }
    expect(addOpening(tiny, { x: 50, y: 0 }, 'door').map_shape.openings[0].width).toBe(90)
  })
})

describe('openings stay on their wall when corners move', () => {
  it('follows a wall that is dragged away, instead of being left behind', () => {
    const shaped = withShape({ ...rect, openings: [{ kind: 'door', x: 300, y: 0, width: 90, height: 210, sill: 0 }] })
    // Drag the top-left corner 200 cm down: the top wall now slants from (0, 200) to (600, 0).
    const patch = dragVertex(shaped, { type: 'v', key: 'o', index: 0 }, { x: 1000, y: 700 })
    const [door] = patch.map_shape.openings
    const outline = patch.map_shape.outline
    // The door sits on the new wall: on the line between the first two corners (box-relative).
    const [a, b] = outline
    const cross = (b[0] - a[0]) * (door.y - a[1]) - (b[1] - a[1]) * (door.x - a[0])
    expect(Math.abs(cross) / Math.hypot(b[0] - a[0], b[1] - a[1])).toBeLessThan(1.5)
    expect(wallPieces(patch.map_shape, 250).some(p => p.z0 > 0)).toBe(true) // and is still cut into the wall
  })
})

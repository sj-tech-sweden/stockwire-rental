import { describe, expect, it } from 'vitest'
import { containerWalls, measureRect } from '../../src/utils/layout-measure'

const rect = { x0: 200, y0: 200, x1: 300, y1: 260 }
const room = { rect: { x0: 0, y0: 0, x1: 1000, y1: 800 } }
const byDir = list => Object.fromEntries(list.map(m => [m.dir, m]))

describe('measuring to what is nearby', () => {
  it('measures to the walls of a rectangular room on every side', () => {
    const m = byDir(measureRect(rect, [], room))
    expect(m.left.gap).toBe(200)
    expect(m.right.gap).toBe(700)
    expect(m.back.gap).toBe(200)
    expect(m.front.gap).toBe(540)
    expect(m.left.from).toEqual({ x: 200, y: 230 })
    expect(m.left.to).toEqual({ x: 0, y: 230 })
    expect(m.left.wall).toBe(true)
  })
  it('measures to a neighbour when it is closer than the wall, but only one that is side by side', () => {
    const near = { x0: 350, y0: 250, x1: 420, y1: 400, label: 'Rack B' }
    const away = { x0: 350, y0: 600, x1: 420, y1: 700, label: 'Rack C' } // not beside it
    const m = byDir(measureRect(rect, [near, away], room))
    expect(m.right).toMatchObject({ gap: 50, label: 'Rack B', wall: false })
    expect(m.right.from.y).toBe(255) // the middle of the stretch they share
    expect(m.front.wall).toBe(true)
  })
  it('does not measure towards something it overlaps', () => {
    const over = { x0: 250, y0: 220, x1: 400, y1: 300, label: 'Over' }
    expect(byDir(measureRect(rect, [over], null)).right).toBeUndefined()
  })
  it('has nothing to say without neighbours or walls', () => {
    expect(measureRect(rect, [], null)).toEqual([])
  })
  it('finds the walls of an L-shaped room that is not a box', () => {
    const l = { shape: { outline: [[0, 0], [600, 0], [600, 300], [300, 300], [300, 700], [0, 700]], holes: [] }, x: 1000, y: 500, w: 600, d: 700, rotation: 0 }
    expect(containerWalls(l)).toHaveLength(6)
    const inside = { x0: 1100, y0: 900, x1: 1200, y1: 1000 }
    const m = byDir(measureRect(inside, [], l))
    expect(m.right.gap).toBe(100) // the inner wall of the L at x = 1300, not the far edge of the box
    expect(m.front.gap).toBe(200) // to y = 1200
    expect(m.left.gap).toBe(100)
  })
  it('follows a room that is turned', () => {
    const turned = { shape: { outline: [[0, 0], [400, 0], [400, 200], [0, 200]], holes: [] }, x: 0, y: 0, w: 400, d: 200, rotation: 90 }
    // turned a quarter about (200, 100): it now spans x 100..300, y -100..300
    const m = byDir(measureRect({ x0: 150, y0: 0, x1: 250, y1: 50 }, [], turned))
    expect(m.left.gap).toBe(50)
    expect(m.right.gap).toBe(50)
    expect(m.back.gap).toBe(100)
  })
})

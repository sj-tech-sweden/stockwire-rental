import { describe, expect, it } from 'vitest'
import { calibrate, moveCentreTo, newFloorPlan, planCentre, planDepth, sanitizeFloorPlan } from '../../src/utils/floor-plan'

const plan = { file_id: 1, x: 100, y: 50, width: 2000, rotation: 0, opacity: 0.6, locked: false }

describe('floor plan maths', () => {
  it('works out the depth from the picture shape and the centre from that', () => {
    expect(planDepth(plan, 2)).toBe(1000)
    expect(planCentre(plan, 2)).toEqual({ x: 1100, y: 550 })
  })

  it('starts a new picture centred on the rooms', () => {
    const made = newFloorPlan(7, 2, { centre: { x: 500, y: 300 }, width: 1000 })
    expect(made).toMatchObject({ file_id: 7, x: 0, y: 50, width: 1000, rotation: 0, locked: false })
    expect(planCentre(made, 2)).toEqual({ x: 500, y: 300 })
  })

  it('scales about the first point so that it stays put', () => {
    // Two points 1000 cm apart on screen that really are 500 cm: everything halves around the first point.
    const next = calibrate(plan, 2, { x: 600, y: 300 }, { x: 1600, y: 300 }, 500)
    expect(next.width).toBe(1000)
    expect(next.x).toBe(350) // 600 - (600 - 100) / 2
    expect(next.y).toBe(175) // 300 - (300 - 50) / 2
  })

  it('keeps the first point fixed on a turned picture too', () => {
    const turned = { ...plan, rotation: 90 }
    const a = { x: 800, y: 700 }
    const before = toLocal(turned, 2, a)
    const next = calibrate(turned, 2, a, { x: 800, y: 1700 }, 2000) // twice the size
    const after = toLocal(next, 2, a)
    expect(next.width).toBe(4000)
    expect(after.x).toBeCloseTo(before.x * 2, 3)
    expect(after.y).toBeCloseTo(before.y * 2, 3)
  })

  it('leaves the picture alone for no distance or identical points', () => {
    expect(calibrate(plan, 2, { x: 1, y: 1 }, { x: 1, y: 1 }, 500)).toBe(plan)
    expect(calibrate(plan, 2, { x: 1, y: 1 }, { x: 9, y: 1 }, 0)).toBe(plan)
  })

  it('moves the centre without changing the size', () => {
    const next = moveCentreTo(plan, 2, { x: 0, y: 0 })
    expect(next.width).toBe(2000)
    expect(planCentre(next, 2)).toEqual({ x: 0, y: 0 })
  })

  it('keeps values the server accepts', () => {
    const clean = sanitizeFloorPlan({ ...plan, width: -5, opacity: 4, rotation: 900, x: 'abc', locked: 1 })
    expect(clean).toMatchObject({ width: 10, opacity: 1, rotation: 360, x: 0, locked: true })
    expect(sanitizeFloorPlan({ ...plan, opacity: 0 }).opacity).toBe(0.05)
  })
})

// A point in the picture's own axes, from its centre (undoing the turn).
function toLocal(p, aspect, point) {
  const c = planCentre(p, aspect)
  const r = (-p.rotation * Math.PI) / 180
  const dx = point.x - c.x
  const dy = point.y - c.y
  return { x: dx * Math.cos(r) - dy * Math.sin(r), y: dx * Math.sin(r) + dy * Math.cos(r) }
}

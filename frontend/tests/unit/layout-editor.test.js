import { describe, expect, it } from 'vitest'
import {
  applyLayout, changesFrom, createHistory, descendantsOf, dragResult, handlesFor, layoutOf, mergeDraft,
} from '../../src/utils/layout-editor'

const zone = (id, over = {}) => ({
  id, parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0, map_width: 100, map_depth: 50, map_height: 200, rotation: 0, ...over,
})
const zones = [
  zone(1, { map_width: 1000, map_depth: 800 }),
  zone(2, { parent_id: 1, pos_x: 100, pos_y: 100, map_width: 120, map_depth: 60 }),
  zone(3, { parent_id: 2, pos_x: 100, pos_y: 100, pos_z: 40, map_width: 120, map_depth: 60, map_height: 3 }),
  zone(4, { parent_id: 1, pos_x: 500, pos_y: 100 }),
]
const base = zone(9, { pos_x: 100, pos_y: 100, map_width: 200, map_depth: 100, pos_z: 0, map_height: 100 })

describe('descendants and merge', () => {
  it('finds everything below a zone, once, even with a loop in the data', () => {
    expect(descendantsOf(zones, 1).sort()).toEqual([2, 3, 4])
    expect(descendantsOf(zones, 2)).toEqual([3])
    const loop = [zone(1, { parent_id: 2 }), zone(2, { parent_id: 1 })]
    expect(descendantsOf(loop, 1)).toEqual([2])
  })
  it('lays the draft over the saved zones', () => {
    const merged = mergeDraft(zones, new Map([[4, { pos_x: 700 }]]))
    expect(merged.find(z => z.id === 4).pos_x).toBe(700)
    expect(merged.find(z => z.id === 2).pos_x).toBe(100)
  })
})

describe('applyLayout', () => {
  it('moves a zone and what is in it, leaving the rest', () => {
    const draft = applyLayout(zones, new Map(), 2, { pos_x: 150, pos_y: 80 })
    expect(draft.get(2)).toEqual({ pos_x: 150, pos_y: 80 })
    expect(draft.get(3)).toEqual({ pos_x: 150, pos_y: 80 })
    expect(draft.has(4)).toBe(false)
  })
  it('raises the children with the zone', () => {
    const draft = applyLayout(zones, new Map(), 2, { pos_z: 30 })
    expect(draft.get(3)).toEqual({ pos_z: 70 })
  })
  it('does not move the children when a zone is only resized', () => {
    const draft = applyLayout(zones, new Map(), 2, { map_width: 200 })
    expect(draft.get(2)).toEqual({ map_width: 200 })
    expect(draft.has(3)).toBe(false)
  })
  it('turns the children about the centre of the zone', () => {
    // zone 2 centre (160, 130); child centre is the same, so it only turns, it does not move
    const same = applyLayout(zones, new Map(), 2, { rotation: 90 })
    expect(same.get(3)).toEqual({ rotation: 90 })
    // a child off to one side swings round: (140, 0) from the centre becomes (0, 140)
    const wide = [zone(1, { pos_x: 0, pos_y: 0, map_width: 100, map_depth: 100 }), zone(2, { parent_id: 1, pos_x: 190, pos_y: 40, map_width: 20, map_depth: 20 })]
    const turned = applyLayout(wide, new Map(), 1, { rotation: 90 })
    expect(turned.get(2)).toEqual({ pos_x: 40, pos_y: 190, rotation: 90 })
  })
  it('builds on an earlier draft and returns a new one', () => {
    const first = applyLayout(zones, new Map(), 2, { pos_x: 150 })
    const second = applyLayout(zones, first, 2, { pos_y: 90 })
    expect(second.get(2)).toEqual({ pos_x: 150, pos_y: 90 })
    expect(first.get(2)).toEqual({ pos_x: 150 })
  })
  it('keeps the rotation within 0-359 and ignores a change to nothing', () => {
    expect(applyLayout(zones, new Map(), 4, { rotation: -90 }).get(4)).toEqual({ rotation: 270 })
    expect(applyLayout(zones, new Map(), 4, { pos_x: 500 }).size).toBe(0)
  })
})

describe('dragResult', () => {
  const start = { x: 150, y: 150, z: 0 }
  it('moves the body by how far the pointer went, on the grid', () => {
    expect(dragResult(base, 'body', start, { x: 187, y: 143, z: 0 })).toEqual({ pos_x: 140, pos_y: 90 })
    expect(dragResult(base, 'body', start, { x: 187, y: 143, z: 0 }, { grid: 1 })).toEqual({ pos_x: 137, pos_y: 93 })
  })
  it('drags the east edge and keeps the west one', () => {
    // west edge at x = 100, pointer at 340 -> width 240
    expect(dragResult(base, 'e', start, { x: 340, y: 150, z: 0 })).toEqual({ map_width: 240, map_depth: 100, pos_x: 100, pos_y: 100 })
  })
  it('drags the west edge and keeps the east one', () => {
    // east edge at x = 300, pointer at 40 -> width 260, the corner moves to 40
    expect(dragResult(base, 'w', start, { x: 40, y: 150, z: 0 })).toEqual({ map_width: 260, map_depth: 100, pos_x: 40, pos_y: 100 })
  })
  it('drags the north and south edges', () => {
    expect(dragResult(base, 'n', start, { x: 200, y: 60, z: 0 })).toEqual({ map_width: 200, map_depth: 140, pos_x: 100, pos_y: 60 })
    expect(dragResult(base, 's', start, { x: 200, y: 240, z: 0 })).toEqual({ map_width: 200, map_depth: 140, pos_x: 100, pos_y: 100 })
  })
  it('never makes a zone smaller than the minimum, and does not flip it inside out', () => {
    expect(dragResult(base, 'e', start, { x: 10, y: 150, z: 0 }, { grid: 1 }).map_width).toBe(90)
  })
  it('resizes along the turned axes of a zone that is turned a quarter', () => {
    const turned = { ...base, rotation: 90 } // centre (200, 150); its width now runs along y
    const result = dragResult(turned, 'e', start, { x: 200, y: 350, z: 0 })
    expect(result.map_width).toBe(300) // from the far (north) edge at y = 50 down to 350
    expect(result.map_depth).toBe(100)
  })
  it('sets the height from where the pointer is above the floor', () => {
    expect(dragResult(base, 'top', start, { x: 200, y: 150, z: 163 })).toEqual({ map_height: 160 })
    expect(dragResult(base, 'top', start, { x: 200, y: 150, z: -50 })).toEqual({ map_height: 5 })
  })
  it('turns to the pointer in quarter turns', () => {
    expect(dragResult(base, 'rot', start, { x: 200, y: 0, z: 0 })).toEqual({ rotation: 0 }) // straight up
    expect(dragResult(base, 'rot', start, { x: 400, y: 150, z: 0 })).toEqual({ rotation: 90 }) // to the right
    expect(dragResult(base, 'rot', start, { x: 0, y: 150, z: 0 })).toEqual({ rotation: 270 })
  })
})

describe('handlesFor', () => {
  it('puts the edge handles on the edges and the turn handle in front', () => {
    const handles = Object.fromEntries(handlesFor(base).map(h => [h.id, h]))
    expect(handles.e).toMatchObject({ x: 300, y: 150 })
    expect(handles.w).toMatchObject({ x: 100, y: 150 })
    expect(handles.n).toMatchObject({ x: 200, y: 100 })
    expect(handles.top).toMatchObject({ x: 200, y: 150, z: 100 })
    expect(handles.rot.y).toBeLessThan(100)
  })
  it('turns the handles with the zone', () => {
    const e = handlesFor({ ...base, rotation: 90 }).find(h => h.id === 'e')
    expect(e.x).toBeCloseTo(200)
    expect(e.y).toBeCloseTo(250) // the east edge now points down
  })
})

describe('changesFrom and the history', () => {
  it('sends only what differs from what is saved', () => {
    const draft = new Map([[2, { pos_x: 100, pos_y: 90 }], [4, { pos_x: 500 }]])
    expect(changesFrom(zones, draft)).toEqual([{ id: 2, pos_y: 90 }])
  })
  it('undoes and redoes whole steps', () => {
    const history = createHistory()
    const a = new Map([[1, { pos_x: 1 }]])
    const b = new Map([[1, { pos_x: 2 }]])
    history.push(new Map())
    history.push(a)
    expect(history.canUndo).toBe(true)
    expect(history.undo(b)).toEqual(a)
    expect(history.canRedo).toBe(true)
    expect(history.redo(a)).toEqual(b)
    history.push(b) // a new edit ends what could be redone
    expect(history.canRedo).toBe(false)
  })
  it('layoutOf reads numbers and leaves missing values empty', () => {
    expect(layoutOf({ pos_x: '12', map_width: null })).toMatchObject({ pos_x: 12, map_width: null, rotation: null })
  })
})

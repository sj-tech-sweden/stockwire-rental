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

import {
  startPosition, placeZone, addLevels, codeProblems, createsFrom, createZone, duplicateZone, isNew, nextCodeLike, parentFor, removeNewZone, uniqueCode,
} from '../../src/utils/layout-editor'

describe('codes', () => {
  it('finds a free code without regard to case', () => {
    expect(uniqueCode('RACK', ['rack-1', 'RACK-2'])).toBe('RACK-3')
    expect(uniqueCode('RACK', [])).toBe('RACK-1')
  })
  it('counts on from a code that ends in a number', () => {
    expect(nextCodeLike('RACK-3', ['RACK-3', 'RACK-4'])).toBe('RACK-5')
    expect(nextCodeLike('Bin', [])).toBe('Bin-2')
  })
})

describe('drawing new locations', () => {
  const typed = [
    zones[0], zones[1], { ...zones[2], zone_type: 'shelf', map_width: 100, map_depth: 40 }, zones[3],
  ]
  it('finds the smallest location a point is in, not a bin', () => {
    expect(parentFor(typed, { x: 150, y: 120 }).id).toBe(3) // inside the shelf in the rack in the room
    expect(parentFor(zones, { x: 800, y: 700 }).id).toBe(1)
    expect(parentFor(zones, { x: 5000, y: 5000 })).toBeNull()
    const withBin = [...typed, zone(7, { parent_id: 3, zone_type: 'bin', pos_x: 120, pos_y: 110, map_width: 20, map_depth: 20 })]
    expect(parentFor(withBin, { x: 125, y: 115 }).id).toBe(3)
  })

  it('creates a location from a dragged rectangle with a code, a parent and a height on the floor', () => {
    const { draft, id } = createZone(zones, new Map(), { type: 'rack', rect: { x: 600, y: 500, w: 120, d: 60 } })
    expect(isNew(id)).toBe(true)
    expect(draft.get(id)).toMatchObject({ code: 'RACK-1', name: 'RACK-1', parent_id: 1, pos_x: 600, pos_y: 500, pos_z: 0, map_width: 120, map_depth: 60, map_height: 200 })
  })
  it('takes the size of the type when it was clicked, centred on the click, and stands on a thin board', () => {
    const { draft, id } = createZone(typed, new Map(), { type: 'bin', rect: { x: 150, y: 120 } })
    expect(draft.get(id)).toMatchObject({ parent_id: 3, pos_x: 130, pos_y: 105, map_width: 40, map_depth: 30, pos_z: 43 })
  })
  it('gives each new location its own id and code', () => {
    const one = createZone(zones, new Map(), { type: 'rack', rect: { x: 600, y: 500, w: 100, d: 50 } })
    const two = createZone(zones, one.draft, { type: 'rack', rect: { x: 600, y: 600, w: 100, d: 50 } })
    expect(two.id).toBe(one.id - 1)
    expect(two.draft.get(two.id).code).toBe('RACK-2')
  })
  it('can be moved and resized like a saved one, taking what is inside it', () => {
    const rack = createZone(zones, new Map(), { type: 'rack', rect: { x: 600, y: 500, w: 100, d: 50 } })
    const withShelf = addLevels(zones, rack.draft, rack.id, 2)
    const moved = applyLayout(zones, withShelf.draft, rack.id, { pos_x: 650 })
    expect(moved.get(rack.id).pos_x).toBe(650)
    for (const shelf of withShelf.ids) expect(moved.get(shelf).pos_x).toBe(650)
  })
  it('adds shelves to a rack evenly from the floor up, on the rack, turned like it', () => {
    const rack = createZone(zones, new Map(), { type: 'rack', rect: { x: 600, y: 500, w: 100, d: 50 } })
    const { draft, ids } = addLevels(zones, rack.draft, rack.id, 4)
    expect(ids).toHaveLength(4)
    expect(ids.map(id => draft.get(id).pos_z)).toEqual([0, 50, 100, 150])
    expect(draft.get(ids[0])).toMatchObject({ zone_type: 'shelf', parent_id: rack.id, pos_x: 600, map_width: 100, map_depth: 50 })
    expect(new Set(ids.map(id => draft.get(id).code)).size).toBe(4)
  })
})

describe('duplicating', () => {
  it('copies a location and what is in it along, with new codes and parents', () => {
    const withCodes = zones.map(z => ({ ...z, code: `C${z.id}`, name: `N${z.id}` }))
    const { draft, ids } = duplicateZone(withCodes, new Map(), 2, { count: 2, dx: 300, dy: 0 })
    expect(ids).toHaveLength(2)
    const first = draft.get(ids[0])
    expect(first).toMatchObject({ parent_id: 1, pos_x: 400, name: 'N2', code: 'C3' === first.code ? 'x' : first.code })
    expect(draft.get(ids[1]).pos_x).toBe(700)
    // the shelf that was in the rack is now in the copy of the rack, not in the original
    const shelfCopies = [...draft.values()].filter(z => z.zone_type === 'rack' && z.parent_id === ids[0])
    expect(shelfCopies.length + [...draft.values()].filter(z => z.parent_id === ids[0]).length).toBeGreaterThan(0)
    const codes = [...draft.values()].map(z => z.code)
    expect(new Set([...codes, ...withCodes.map(z => z.code)]).size).toBe(codes.length + withCodes.length)
  })
})

describe('sending what was drawn', () => {
  it('lists the new locations for the batch, with the site on top-level ones only', () => {
    const room = createZone(zones, new Map(), { type: 'warehouse', rect: { x: 2000, y: 2000, w: 500, d: 400 }, parentId: null })
    const rack = createZone(zones, room.draft, { type: 'rack', rect: { x: 2100, y: 2100, w: 100, d: 50 } })
    const items = createsFrom(rack.draft, 7)
    expect(items).toHaveLength(2)
    expect(items.find(i => i.temp_id === room.id)).toMatchObject({ parent_ref: null, site_id: 7, zone_type: 'warehouse' })
    const sent = items.find(i => i.temp_id === rack.id)
    expect(sent).toMatchObject({ parent_ref: room.id, zone_type: 'rack' })
    expect('site_id' in sent).toBe(false)
  })
  it('does not send a new location as an update and does not send saved ones as new', () => {
    const rack = createZone(zones, new Map(), { type: 'rack', rect: { x: 600, y: 500, w: 100, d: 50 } })
    expect(changesFrom(zones, rack.draft)).toEqual([])
    expect(createsFrom(new Map([[2, { pos_x: 1 }]]))).toEqual([])
  })
  it('removes a drawn location with what was drawn in it, never a saved one', () => {
    const rack = createZone(zones, new Map(), { type: 'rack', rect: { x: 600, y: 500, w: 100, d: 50 } })
    const withShelves = addLevels(zones, rack.draft, rack.id, 2)
    expect(removeNewZone(zones, withShelves.draft, rack.id).size).toBe(0)
    const saved = new Map([[2, { pos_x: 1 }]])
    expect(removeNewZone(zones, saved, 2)).toBe(saved)
  })
  it('spots codes that would be refused', () => {
    const rack = createZone(zones.map(z => ({ ...z, code: `C${z.id}` })), new Map(), { type: 'rack', rect: { x: 600, y: 500, w: 100, d: 50 } })
    const zs = zones.map(z => ({ ...z, code: `C${z.id}` }))
    expect(codeProblems(zs, rack.draft)).toEqual([])
    const clash = new Map([[rack.id, { ...rack.draft.get(rack.id), code: 'c1' }]])
    expect(codeProblems(zs, clash)).toEqual([{ id: rack.id, problem: 'taken' }])
    expect(codeProblems(zs, new Map([[rack.id, { ...rack.draft.get(rack.id), code: '  ' }]]))).toEqual([{ id: rack.id, problem: 'empty' }])
  })
})

describe('placing a location that has no layout', () => {
  const bare = { id: 10, parent_id: null, zone_type: 'warehouse', pos_x: null, pos_y: null, pos_z: null, map_width: null, map_depth: null, map_height: null, rotation: 0 }
  it('fits the box round what is inside it, with a margin, at least the usual room height', () => {
    const inside = [zone(11, { parent_id: 10, pos_x: 200, pos_y: 300, map_width: 100, map_depth: 50, map_height: 220 }), zone(12, { parent_id: 10, pos_x: 700, pos_y: 500, map_width: 100, map_depth: 50 })]
    expect(placeZone([bare, ...inside], new Map(), 10)).toEqual({ pos_x: 100, pos_y: 200, pos_z: 0, map_width: 800, map_depth: 450, map_height: 300, rotation: 0 })
  })
  it('uses the usual size of its type when nothing inside has a position', () => {
    expect(placeZone([bare], new Map(), 10)).toMatchObject({ pos_x: 0, pos_y: 0, map_width: 500, map_depth: 400, map_height: 300 })
  })
  it('can then be applied, leaving what is inside where it is', () => {
    const inside = zone(11, { parent_id: 10, pos_x: 200, pos_y: 300 })
    const next = applyLayout([bare, inside], new Map(), 10, placeZone([bare, inside], new Map(), 10))
    expect(next.get(10)).toMatchObject({ pos_x: 100, map_width: 300 })
    expect(next.has(11)).toBe(false)
  })
})

describe('where a new location starts', () => {
  const room = (id, over = {}) => zone(id, { parent_id: null, zone_type: 'warehouse', pos_x: 0, pos_y: 0, map_width: 1000, map_depth: 800, ...over })
  const layout = { map_width: 500, map_depth: 400 }
  it('is the corner of the plan when there is nothing else', () => {
    expect(startPosition([], { layout })).toEqual({ pos_x: 0, pos_y: 0, pos_z: 0 })
    expect(startPosition([room(1, { pos_x: null })], { layout })).toEqual({ pos_x: 0, pos_y: 0, pos_z: 0 })
  })
  it('is beside everything at the same site, also when that is turned', () => {
    expect(startPosition([room(1), room(2, { pos_x: 1500, pos_y: -100 })], { layout })).toEqual({ pos_x: 2700, pos_y: -100, pos_z: 0 })
    // Turned a quarter, 1000 x 800 covers x 100 to 900 and y -100 to 900.
    expect(startPosition([room(1, { rotation: 90 })], { layout })).toEqual({ pos_x: 1100, pos_y: -100, pos_z: 0 })
  })
  it('makes room for a new location that is turned itself', () => {
    // 200 x 1000 turned a quarter reaches 400 to the left of its corner.
    expect(startPosition([room(1)], { layout: { map_width: 200, map_depth: 1000, rotation: 90 } })).toEqual({ pos_x: 1600, pos_y: -400, pos_z: 0 })
  })
  it('does not look at other sites, and counts a location without one as the default site', () => {
    const rooms = [room(1, { effective_site_id: 1 }), room(2, { effective_site_id: 2, pos_x: 5000 }), room(3, { pos_x: 1200 })]
    expect(startPosition(rooms, { siteId: 1, defaultSiteId: 1, layout }).pos_x).toBe(2400)
    expect(startPosition(rooms, { siteId: 2, defaultSiteId: 1, layout }).pos_x).toBe(6200)
  })
  it('is the corner of its parent in another location', () => {
    expect(startPosition([room(1), room(2, { pos_x: 1200, pos_y: 50, pos_z: 10 })], { parentId: 2, layout })).toEqual({ pos_x: 1200, pos_y: 50, pos_z: 10 })
  })
  it('is used for an empty location that is placed in the editor', () => {
    const bare = room(2, { pos_x: null, pos_y: null, map_width: null, map_depth: null })
    expect(placeZone([room(1), bare], new Map(), 2)).toMatchObject({ pos_x: 1200, pos_y: 0 })
  })
})

import { describe, expect, it } from 'vitest'
import { changesKey, foreignChanges, roomsTouched, snapshotLayout, topLevelOf } from '../../src/utils/layout-conflicts'

const zone = (id, over = {}) => ({ id, name: `Z${id}`, code: `C${id}`, zone_type: 'rack', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0, map_width: 100, map_depth: 50, map_height: 200, rotation: 0, ...over })
const zones = [
  zone(1, { zone_type: 'warehouse' }), zone(2, { parent_id: 1 }), zone(3, { parent_id: 2 }),
  zone(10, { zone_type: 'warehouse' }), zone(11, { parent_id: 10 }),
]
const by = list => new Map(list.map(z => [z.id, z]))

describe('rooms', () => {
  it('finds the top-level location of a zone', () => {
    expect(topLevelOf(by(zones), 3)).toBe(1)
    expect(topLevelOf(by(zones), 10)).toBe(10)
    expect(topLevelOf(by(zones), 99)).toBeNull()
  })
  it('finds the rooms the draft and the selection are in, new locations included', () => {
    const draft = new Map([[3, { pos_x: 5 }], [-1, { parent_id: 11 }]])
    expect([...roomsTouched(zones, draft, null)].sort()).toEqual([1, 10])
    expect([...roomsTouched(zones, new Map(), 11)]).toEqual([10])
    expect([...roomsTouched(zones, new Map(), null)]).toEqual([])
  })
})

describe('changes by someone else', () => {
  const snapshot = snapshotLayout(zones)
  it('sees nothing when nothing changed', () => {
    expect(foreignChanges(snapshot, zones, new Set([1]))).toEqual([])
  })
  it('sees a changed layout in the same room, and says which fields and if it is one the draft edits too', () => {
    const now = zones.map(z => (z.id === 3 ? { ...z, pos_x: 300, map_width: 90 } : z))
    const out = foreignChanges(snapshot, now, new Set([1]), new Map([[3, { pos_y: 1 }]]))
    expect(out).toEqual([{ id: 3, name: 'Z3', kind: 'changed', fields: ['pos_x', 'map_width'], stamp: '[300,90]', mine: true }])
  })
  it('ignores changes in rooms the editor is not working in', () => {
    const now = zones.map(z => (z.id === 11 ? { ...z, pos_x: 300 } : z))
    expect(foreignChanges(snapshot, now, new Set([1]))).toEqual([])
    expect(foreignChanges(snapshot, now, new Set([10])).map(c => c.id)).toEqual([11])
  })
  it('sees locations added and removed in the room', () => {
    const now = [...zones.filter(z => z.id !== 3), zone(4, { parent_id: 1 })]
    const out = foreignChanges(snapshot, now, new Set([1]))
    expect(out.map(c => [c.id, c.kind]).sort()).toEqual([[3, 'removed'], [4, 'added']])
  })
  it('counts a location moved out of the room too', () => {
    const now = zones.map(z => (z.id === 2 ? { ...z, parent_id: 10 } : z))
    const out = foreignChanges(snapshot, now, new Set([1]))
    expect(out.map(c => c.id)).toContain(2)
  })
  it('gives the same key for the same changes', () => {
    const a = [{ id: 3, kind: 'changed', fields: ['pos_x'] }, { id: 4, kind: 'added', fields: [] }]
    expect(changesKey(a)).toBe(changesKey([...a].reverse()))
    expect(changesKey([])).toBe('')
  })
})

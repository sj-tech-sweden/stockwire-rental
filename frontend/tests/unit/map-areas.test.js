import { effectScope, nextTick, ref } from 'vue'
import { describe, expect, it } from 'vitest'
import { useMapArea } from '../../src/composables/useMapArea'
import { startPosition } from '../../src/utils/layout-editor'
import { addressKey, alikeAreas, mapAreas, zonesInArea } from '../../src/utils/map-areas'

const root = (id, address_line1 = null, over = {}) => ({ id, name: `W${id}`, parent_id: null, address_line1, postal_code: address_line1 && '111 47', city: address_line1 && 'Stockholm', ...over })
const ids = areas => areas.map(area => area.roots.map(zone => zone.id))

describe('addresses', () => {
  it('are the same whatever the capitals, spaces and punctuation', () => {
    const key = addressKey(root(1, 'Storgatan 1B'))
    for (const zone of [root(2, ' storgatan  1 b '), root(3, 'STORGATAN 1B.', { postal_code: '11147' }), root(4, 'Storgatan 1B', { address_line2: 'Gate 3', country: 'SE' })]) expect(addressKey(zone)).toBe(key)
    for (const street of ['Storg. 1B', 'Storgatan 1', 'Storgatan 11B']) expect(addressKey(root(5, street))).not.toBe(key)
    expect(addressKey(root(6, '1-2'))).not.toBe(addressKey(root(7, '12')))
    expect(addressKey(root(8, ' ', { postal_code: '', city: null }))).toBe('')
  })
})

describe('mapAreas', () => {
  it('is one map while no more than one address is known', () => {
    expect(ids(mapAreas([root(1), root(2)]))).toEqual([[1, 2]])
    expect(ids(mapAreas([root(1), root(2, 'A 1'), root(3, 'a 1')]))).toEqual([[1, 2, 3]])
    expect(mapAreas([])).toEqual([])
  })
  it('is one map for each address, and one for the locations without, last', () => {
    const areas = mapAreas([root(1), root(2, 'A 1'), root(3, 'B 2'), root(4, 'A 1')])
    expect(ids(areas)).toEqual([[2, 4], [3], [1]])
    expect(areas.map(area => area.label)).toEqual(['A 1, 111 47 Stockholm', 'B 2, 111 47 Stockholm', ''])
  })
  it('takes what is inside along', () => {
    const zones = [root(1, 'A 1'), root(2, 'B 2'), { id: 3, parent_id: 2 }, { id: 4, parent_id: 3 }]
    expect(zonesInArea(zones, mapAreas(zones)[1]).map(zone => zone.id)).toEqual([2, 3, 4])
  })
  it('points out different addresses that are close to each other', () => {
    const here = { latitude: 59.3, longitude: 18.1 }
    const areas = mapAreas([root(1, 'Storgatan 1', here), root(2, 'Storg. 1', { ...here, latitude: 59.3005 }), root(3, 'Far 9', { ...here, latitude: 59.31 }), root(4, 'X 1')])
    expect(alikeAreas(areas).map(pair => pair.map(zone => zone.id))).toEqual([[1, 2]])
  })
})

describe('a new top-level location', () => {
  it('is placed beside the others at its own address', () => {
    const placed = { pos_x: 0, pos_y: 0, map_width: 1000, map_depth: 800 }
    const zones = [root(1, 'A 1', placed), root(2, 'B 2', { ...placed, pos_x: 5000 })]
    expect(startPosition(zones, { address: root(null, 'a 1') }).pos_x).toBe(1200)
    expect(startPosition(zones, { address: root(null, 'C 3') }).pos_x).toBe(0)
  })
})

describe('useMapArea', () => {
  it('shows the address of what is pointed out, and stays on the chosen one after that', async () => {
    const zones = [root(1, 'A 1'), root(2, 'B 2'), { id: 3, parent_id: 2 }]
    const highlight = ref([3, 2])
    const focus = ref(null)
    const scope = effectScope()
    const map = scope.run(() => useMapArea({ zones: () => zones, highlightIds: () => highlight.value, focusId: () => focus.value }))
    expect(map.areaZones.value.map(zone => zone.id)).toEqual([2, 3])
    map.showArea(1)
    expect(map.areaZones.value.map(zone => zone.id)).toEqual([1])
    highlight.value = [3, 1]
    await nextTick()
    expect(map.area.value.key).toBe(addressKey(zones[0])) // one of them is on this map
    focus.value = 2
    await nextTick()
    focus.value = null
    await nextTick()
    expect(map.area.value.key).toBe(addressKey(zones[1])) // back on the level above what was opened
    scope.stop()
  })
})

import { nextTick, reactive } from 'vue'
import { describe, expect, it } from 'vitest'
import { pickPlaces } from '../../src/utils/pick-places'
import { useMapPlaces } from '../../src/composables/useMapPlaces'

const zones = [{ id: 1, name: 'Hall', parent_id: null }, { id: 2, name: 'Rack A', parent_id: 1 }, { id: 3, name: 'Rack B', parent_id: 1 }]
const item = over => ({ product_id: 5, product_name: 'Mic', kind: 'device', quantity: 1, ...over })
const pickList = {
  groups: [
    { zone_id: null, items: [item({ device_id: 14, asset_tag: 'M-4' })] },
    { zone_id: 3, items: [item({ device_id: 11, asset_tag: 'M-1', zone_id: 3 }), item({ device_id: 12, asset_tag: 'M-2', zone_id: 3 }), item({ product_id: 7, product_name: 'Cable', kind: 'bulk', quantity: 8, zone_id: 3, owner_name: 'Kim' })] },
    { zone_id: 2, items: [item({ device_id: 13, asset_tag: 'M-3', zone_id: 2 })] },
  ],
}

describe('a pick list on the map', () => {
  it('lists the places in walk order with what to take there', () => {
    const places = pickPlaces(pickList, [], zones)
    expect(places.map(place => place.path)).toEqual(['Hall / Rack B', 'Hall / Rack A', ''])
    expect(places[0]).toMatchObject({ zoneId: 3, deviceIds: [11, 12], stockKeys: ['7-3'] })
    expect(places[0].lines.map(line => [line.quantity, line.name, line.tags, line.owner])).toEqual([[2, 'Mic', ['M-1', 'M-2'], ''], [8, 'Cable', [], 'Kim']])
    expect(pickPlaces(null, [], zones)).toEqual([])
  })

  it('looks for a packed device where its case is', () => {
    const devices = [{ id: 13, location_zone_id: 2, case_device_id: 20, status: 'available' }, { id: 20, location_zone_id: 3, status: 'available' }]
    expect(pickPlaces(pickList, devices, zones).map(place => [place.zoneId, place.deviceIds])).toEqual([[3, [11, 12, 13]], [null, [14]]])
  })

  it('highlights all of them, or the one that is chosen', async () => {
    const state = reactive({ places: pickPlaces(pickList, [], zones) })
    const { pick, mapProps, pickedZoneId } = useMapPlaces(() => state.places, () => zones)
    expect(mapProps.value).toMatchObject({ targetZoneIds: [3, 2], targetDeviceIds: [11, 12, 13], targetStockKeys: ['7-3'], highlightZoneIds: [3, 1, 2] })
    pick(null)
    expect(pickedZoneId.value).toBeNull()
    pick(2)
    expect(mapProps.value).toMatchObject({ targetZoneIds: [2], targetDeviceIds: [13], targetStockKeys: [] })
    // Picked and gone from the list: the rest is shown again.
    state.places = state.places.filter(place => place.zoneId !== 2)
    await nextTick()
    expect(mapProps.value.targetZoneIds).toEqual([3])
  })
})

import { describe, expect, it } from 'vitest'
import { activeZoneIds, countableProducts, countZoneForDevice, countZoneForProduct, hasSubZones, subtreeIds } from '../../src/utils/stocktake-zones'
import { deviceLabelOf, devicesToAdd } from '../../src/utils/stocktake-add'

const zones = [
  { id: 1, parent_id: null }, { id: 2, parent_id: 1 }, { id: 3, parent_id: 2 }, { id: 4, parent_id: 1 }, { id: 5, parent_id: null },
]

describe('subtreeIds', () => {
  it('is the location and everything under it, the location first', () => {
    expect(subtreeIds(zones, 1)).toEqual([1, 2, 3, 4])
    expect(subtreeIds(zones, 2)).toEqual([2, 3])
    expect(subtreeIds(zones, 5)).toEqual([5])
    expect(subtreeIds(zones, null)).toEqual([])
  })
  it('survives a loop in the tree', () => {
    expect(subtreeIds([{ id: 1, parent_id: 2 }, { id: 2, parent_id: 1 }], 1).sort()).toEqual([1, 2])
  })
  it('knows whether there are sub-locations', () => {
    expect(hasSubZones(zones, 1)).toBe(true)
    expect(hasSubZones(zones, 3)).toBe(false)
  })
  it('counts just the one location when sub-locations are off', () => {
    expect(activeZoneIds(zones, 1, true)).toEqual([1, 2, 3, 4])
    expect(activeZoneIds(zones, 1, false)).toEqual([1])
    expect(activeZoneIds(zones, null, true)).toEqual([])
  })
})

describe('where a count lands', () => {
  const active = [1, 2, 3]
  it('counts a device where the system has it when that is being counted, else where you stand', () => {
    expect(countZoneForDevice({ zone_id: 3 }, active, 1)).toBe(3)
    expect(countZoneForDevice({ zone_id: 9 }, active, 1)).toBe(1)
    expect(countZoneForDevice({ zone_id: null }, active, 1)).toBe(1)
  })
  it('counts a scanned product in the only counted location that has it, else where you stand', () => {
    const stock = [{ product_id: 7, zone_id: 2, on_hand: 4 }, { product_id: 8, zone_id: 2, on_hand: 1 }, { product_id: 8, zone_id: 3, on_hand: 2 }, { product_id: 7, zone_id: 9, on_hand: 5 }]
    expect(countZoneForProduct(stock, 7, active, 1)).toBe(2)
    expect(countZoneForProduct(stock, 8, active, 1)).toBe(1) // in two: ask where you are
    expect(countZoneForProduct(stock, 99, active, 1)).toBe(1)
  })
})

describe('countableProducts', () => {
  it('leaves out rentals from Eventory or a partner', () => {
    const products = [
      { id: 1, product_type: 'equipment' },
      { id: 2, product_type: 'rental' },
      { id: 3, product_type: 'equipment', is_rental_product: true },
      { id: 4, product_type: 'consumable' },
    ]
    expect(countableProducts(products).map(p => p.id)).toEqual([1, 4])
    expect(countableProducts(null)).toEqual([])
  })
})

describe('devicesToAdd', () => {
  const devices = [
    { id: 1, product_id: 5, location_zone_id: 10, status: 'available', asset_tag: 'C-2' },
    { id: 2, product_id: 5, location_zone_id: 20, status: 'available', serial_number: 'S-9' },
    { id: 3, product_id: 5, location_zone_id: 20, status: 'in_use' },
    { id: 4, product_id: 5, location_zone_id: 20, status: 'available', current_job_id: 3 },
    { id: 5, product_id: 6, location_zone_id: 20, status: 'available' },
    { id: 6, product_id: 5, location_zone_id: null, status: 'available' },
    { id: 7, product_id: 5, location_zone_id: 20, status: 'in_transit' },
  ]
  it('lists the product devices that are on a shelf, those not already here first', () => {
    const rows = devicesToAdd(devices, 5, 10, [])
    expect(rows.map(r => r.id)).toEqual([6, 2, 1]) // elsewhere or nowhere first, the one already here last
    expect(rows.find(r => r.id === 1).atHere).toBe(true)
  })
  it('puts devices already counted here last and marks them', () => {
    const rows = devicesToAdd(devices, 5, 10, [2])
    expect(rows.at(-1)).toMatchObject({ id: 2, countedHere: true })
  })
  it('has nothing before a product is chosen, and labels by tag, serial, then id', () => {
    expect(devicesToAdd(devices, null, 10)).toEqual([])
    expect(deviceLabelOf(devices[0])).toBe('C-2')
    expect(deviceLabelOf(devices[1])).toBe('S-9')
    expect(deviceLabelOf({ id: 3 })).toBe('#3')
  })
})

import { filterDevicesByPlace, devicesToAdd as devicesToAddAgain } from '../../src/utils/stocktake-add'

describe('add dialog device filters', () => {
  it('splits devices by where the system has them and names the case', () => {
    const devices = [
      { id: 1, product_id: 9, status: 'available', location_zone_id: null, case_device_id: 5, asset_tag: 'A' },
      { id: 2, product_id: 9, status: 'available', location_zone_id: 3, asset_tag: 'B' },
      { id: 3, product_id: 9, status: 'available', location_zone_id: 7, asset_tag: 'C' },
      { id: 5, product_id: 8, status: 'available', location_zone_id: 7, asset_tag: 'CASE' },
    ]
    const rows = devicesToAddAgain(devices, 9, 3)
    expect(rows.find(r => r.id === 1).caseLabel).toBe('CASE')
    expect(filterDevicesByPlace(rows, 'none').map(r => r.id)).toEqual([1])
    expect(filterDevicesByPlace(rows, 'elsewhere').map(r => r.id)).toEqual([3])
  })
})

import { groupByZone, relativeZoneName } from '../../src/utils/warehouse-devices'

describe('device list by sub-location', () => {
  const zs = [{ id: 1, name: 'Rack', parent_id: null }, { id: 2, name: 'Shelf 1', parent_id: 1 }, { id: 3, name: 'Bin', parent_id: 2 }]
  it('names a location relative to the one being viewed', () => {
    expect(relativeZoneName(zs, 3, 1)).toBe('Shelf 1 / Bin')
    expect(relativeZoneName(zs, 1, 1)).toBe('')
    expect(relativeZoneName(zs, 3, null)).toBe('Rack / Shelf 1 / Bin')
  })
  it('groups rows with the viewed location first', () => {
    const rows = [{ id: 1, zoneId: 3 }, { id: 2, zoneId: 1 }, { id: 3, zoneId: 2 }, { id: 4, zoneId: 3 }]
    const groups = groupByZone(zs, rows, 1)
    expect(groups.map(g => [g.zoneId, g.rows.length])).toEqual([[1, 1], [2, 1], [3, 2]])
  })
})

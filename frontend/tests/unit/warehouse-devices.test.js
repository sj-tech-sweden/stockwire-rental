import { describe, expect, it } from 'vitest'
import { countsByZone, devicesIn } from '../../src/utils/warehouse-devices'

const devices = [
  { id: 1, product_id: 1, location_zone_id: 1, status: 'available' },
  { id: 2, product_id: 1, location_zone_id: 1, status: 'in_use' },
  { id: 3, product_id: 2, location_zone_id: 2, status: 'available', asset_tag: 'CASE' },
  { id: 4, product_id: 1, location_zone_id: null, case_device_id: 3, status: 'available' },
  { id: 5, product_id: 2, location_zone_id: 1, status: 'in_use', asset_tag: 'OUT' },
  { id: 6, product_id: 1, location_zone_id: 1, case_device_id: 5, status: 'available' },
]

describe('what stands in a location', () => {
  it('counts devices in stock, with their case, and units counted by quantity, also in what is inside it', () => {
    const zones = [{ id: 7 }, { id: 1, parent_id: 7 }, { id: 2, parent_id: 7 }]
    expect(countsByZone(zones, devices, [{ product_id: 9, zone_id: 1, on_hand: 40 }])).toEqual({ 1: 42, 2: 2, 7: 44 })
  })

  it('names the case only when the device is in it, and lets it be moved on its own otherwise', () => {
    const rows = zoneId => devicesIn([{ id: 1 }, { id: 2 }], devices, [{ id: 1, name: 'Mic' }, { id: 2, name: 'Case' }], zoneId)
    expect(rows(2).find(row => row.id === 4)).toMatchObject({ caseLabel: 'CASE', inCaseId: 3 })
    expect(rows(1).find(row => row.id === 6)).toMatchObject({ caseLabel: '', inCaseId: null })
  })
})

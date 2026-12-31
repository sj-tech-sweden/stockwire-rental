import { describe, expect, it } from 'vitest'

import { groupProductLocations } from '../../src/utils/scan-locations'

const zones = { 1: 'Lager / Hylla A', 2: 'Lager / Hylla B', 3: 'Lager / Rack 1' }
const options = (pickOnly) => ({ pickOnly, pathFor: id => zones[id] || '', caseLabel: tag => `Case: ${tag}` })

const devices = [
  { id: 1, product_id: 7, status: 'available', location_zone_id: 1 },
  { id: 2, product_id: 7, status: 'available', location_zone_id: 1 },
  { id: 3, product_id: 7, status: 'reserved', location_zone_id: 2 },
  { id: 4, product_id: 7, status: 'in_use', location_zone_id: 2 },
  { id: 5, product_id: 7, status: 'maintenance', location_zone_id: 2 },
  { id: 6, product_id: 7, status: 'available', case_device_id: 9 },
  { id: 9, product_id: 8, status: 'available', location_zone_id: 3, asset_tag: 'PRO-0038-001' },
]

describe('where a product\'s devices are', () => {
  it('lists every place with how many devices are there, a case by its tag and location', () => {
    expect(groupProductLocations(devices, options(true)).get(7)).toEqual([
      { key: 'zone:1', label: 'Lager / Hylla A', path: 'Lager / Hylla A', count: 2 },
      { key: 'zone:2', label: 'Lager / Hylla B', path: 'Lager / Hylla B', count: 1 },
      // Sorted by where the case is, not under "Case: …".
      { key: 'case:9', label: 'Case: PRO-0038-001 · Lager / Rack 1', path: 'Lager / Rack 1', count: 1 },
    ])
  })

  it('when scanning out, leaves out devices that are out or in maintenance', () => {
    const places = groupProductLocations(devices, options(true)).get(7)
    expect(places.find(place => place.key === 'zone:2').count).toBe(1)
  })

  it('otherwise shows where all devices are kept, so returns can be put back', () => {
    const places = groupProductLocations(devices, options(false)).get(7)
    expect(places.find(place => place.key === 'zone:2').count).toBe(3)
  })

  it('when scanning out, leaves out a device packed in a case that is not in store', () => {
    const outCase = [
      { id: 1, product_id: 7, status: 'available', case_device_id: 9 },
      { id: 9, product_id: 8, status: 'in_use', location_zone_id: 3, asset_tag: 'PRO-0038-001' },
    ]
    expect(groupProductLocations(outCase, options(true)).has(7)).toBe(false)
    expect(groupProductLocations(outCase, options(false)).get(7)).toHaveLength(1)
  })

  it('a case on an early shelf sorts before a later shelf, by where it is', () => {
    const early = [
      { id: 1, product_id: 7, status: 'available', location_zone_id: 2 },
      { id: 2, product_id: 7, status: 'available', case_device_id: 9 },
      { id: 9, product_id: 8, status: 'available', location_zone_id: 1, asset_tag: 'PRO-1' },
    ]
    expect(groupProductLocations(early, options(true)).get(7).map(place => place.path)).toEqual(['Lager / Hylla A', 'Lager / Hylla B'])
  })

  it('leaves out a product whose devices have no place', () => {
    expect(groupProductLocations([{ id: 1, product_id: 3, status: 'available' }], options(true)).has(3)).toBe(false)
  })
})

describe('where a product counted by quantity is', () => {
  it('lists each location that has units on the shelf, also when scanning out', () => {
    const stockLevels = [{ product_id: 20, zone_id: 2, on_hand: 40 }, { product_id: 20, zone_id: 1, on_hand: 6 }, { product_id: 20, zone_id: 3, on_hand: 0 }]
    expect(groupProductLocations(devices, { ...options(true), stockLevels }).get(20)).toEqual([
      { key: 'zone:1', label: 'Lager / Hylla A', path: 'Lager / Hylla A', count: 6 },
      { key: 'zone:2', label: 'Lager / Hylla B', path: 'Lager / Hylla B', count: 40 },
    ])
  })
})

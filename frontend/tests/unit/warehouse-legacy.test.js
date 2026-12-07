import { describe, expect, it } from 'vitest'

import {
  inventoryCounts,
  jobCounts,
  ledHighlights,
  lowAvailabilityProducts,
  onlineControllerCount,
} from '../../src/utils/warehouse-legacy'

describe('warehouse legacy widget data', () => {
  it('counts devices by status and checked-out list', () => {
    const counts = inventoryCounts({
      products: [{ id: 1 }, { id: 2 }],
      devices: [
        { status: 'available' },
        { status: 'in_use' },
        { status: 'maintenance' },
        { status: 'Available' },
      ],
      checkedOutDevices: [{ id: 9 }],
    })
    expect(counts).toEqual({ products: 2, devices: 4, checkedOut: 1, available: 2, inUse: 1, maintenance: 1 })
  })

  it('counts jobs by state and treats confirmed and in-progress as active', () => {
    const counts = jobCounts([
      { status: 'draft' },
      { status: 'confirmed' },
      { status: 'in_progress' },
      { status: 'completed' },
    ])
    expect(counts).toEqual({ draft: 1, confirmed: 1, inProgress: 1, completed: 1, active: 2 })
  })

  it('flags products at or below 20 percent available, skipping damaged and retired units', () => {
    const products = [
      { id: 1, sku: 'A', name: 'Low' },
      { id: 2, sku: 'B', name: 'Fine' },
    ]
    const devices = [
      { product_id: 1, status: 'available' },
      { product_id: 1, status: 'in_use' },
      { product_id: 1, status: 'in_use' },
      { product_id: 1, status: 'in_use' },
      { product_id: 1, status: 'in_use', condition: 'damaged' },
      { product_id: 2, status: 'available' },
      { product_id: 2, status: 'available' },
      { product_id: 2, status: 'available' },
      { product_id: 2, status: 'available' },
      { product_id: 2, status: 'available' },
      { product_id: 2, status: 'in_use', retire_date: '2020-01-01' },
    ]
    const items = lowAvailabilityProducts({ devices, products, today: new Date(2026, 11, 7) })
    expect(items.map(item => item.id)).toEqual([1])
    expect(items[0]).toMatchObject({ available: 1, operationalTotal: 4, threshold: 1 })
  })

  it('collects LED highlights and online controllers', () => {
    const statuses = [
      { controller_id: 'c1', status: 'online', highlighted_bins: [{ bin_label: 'A1', color: '#ff0000' }] },
      { controller_id: 'c2', status: 'offline' },
    ]
    expect(ledHighlights(statuses)).toEqual([{ controllerId: 'c1', label: 'A1', color: '#ff0000' }])
    expect(onlineControllerCount(statuses)).toBe(1)
  })
})

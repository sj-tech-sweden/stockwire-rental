import { describe, expect, it } from 'vitest'
import { checkGroups, distributionBars, MAX_ROWS } from '../../src/utils/warehouse-check'
import { devicesIn, zonePath, zoneAndDescendants } from '../../src/utils/warehouse-devices'
import { buildWarehouseScene } from '../../src/utils/warehouse-scene'

const zone = (id, over = {}) => ({ id, name: `Z${id}`, zone_type: 'rack', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0, map_width: 100, map_depth: 50, map_height: 230, rotation: 0, ...over })

describe('checkGroups', () => {
  it('lists devices with no location per product, most devices first, and counts devices', () => {
    const findings = [{ code: 'devices_no_location', severity: 'warning', count: 5, products: [{ productId: 1, name: 'A', count: 2 }, { productId: 2, name: 'B', count: 3 }] }]
    const [group] = checkGroups(findings)
    expect(group.total).toBe(5)
    expect(group.rows.map(r => [r.label, r.count, r.productId])).toEqual([['B', 3, 2], ['A', 2, 1]])
  })

  it('sorts products without dimensions by device count and hides the guess-size notes', () => {
    const findings = [
      { code: 'product_no_dimensions', severity: 'info', productId: 1, name: 'Few', count: 1 },
      { code: 'product_no_dimensions', severity: 'info', productId: 2, name: 'Many', count: 9 },
      { code: 'dimensions_assumed', severity: 'info', zoneId: 1, productId: 1, count: 1 },
    ]
    const groups = checkGroups(findings)
    expect(groups.map(g => g.code)).toEqual(['product_no_dimensions'])
    expect(groups[0].rows.map(r => r.label)).toEqual(['Many', 'Few'])
  })

  it('points location findings at the location and warnings before information', () => {
    const scene = buildWarehouseScene({ zones: [zone(1, { rotation: 45 }), zone(2, { map_height: null, pos_x: 300 })] })
    const groups = checkGroups(scene.findings)
    expect(groups[0].severity).toBe('warning')
    expect(groups[0].rows[0]).toMatchObject({ zoneId: 1 })
    expect(groups.at(-1).code).toBe('zone_no_height')
  })

  it('caps long lists and says how many more there are', () => {
    const findings = Array.from({ length: MAX_ROWS + 7 }, (_, i) => ({ code: 'product_no_dimensions', severity: 'info', productId: i, name: `P${i}`, count: 1 }))
    const [group] = checkGroups(findings)
    expect(group.rows).toHaveLength(MAX_ROWS)
    expect(group.more).toBe(7)
    expect(group.count).toBe(MAX_ROWS + 7)
  })

  it('returns nothing for clean data', () => {
    expect(checkGroups([])).toEqual([])
  })

  it('scales the size bars to the biggest bucket', () => {
    expect(distributionBars({ '<10': 1, '10-30': 4 })).toEqual([{ bucket: '<10', count: 1, ratio: 0.25 }, { bucket: '10-30', count: 4, ratio: 1 }])
    expect(distributionBars({ '<10': 0 })[0].ratio).toBe(0)
  })
})

describe('devicesIn', () => {
  const zones = [zone(1), zone(2, { parent_id: 1 }), zone(3)]
  const products = [{ id: 1, name: 'Mic' }, { id: 2, name: 'Flight case', product_type: 'case' }]
  const devices = [
    { id: 1, product_id: 1, location_zone_id: 2, status: 'available', asset_tag: 'M-1' },
    { id: 2, product_id: 2, location_zone_id: 1, status: 'available', serial_number: 'C-1' },
    { id: 3, product_id: 1, location_zone_id: null, case_device_id: 2, status: 'available' },
    { id: 4, product_id: 1, location_zone_id: 3, status: 'available' },
    { id: 5, product_id: 1, location_zone_id: 2, status: 'on_job' },
  ]

  it('includes sub-locations and devices in a case, and skips devices out on a job', () => {
    expect(devicesIn(zones, devices, products, 1).map(d => d.id).sort()).toEqual([1, 2, 3])
    expect(devicesIn(zones, devices, products, 3).map(d => d.id)).toEqual([4])
  })
  it('labels by tag, then serial, then id, and says which case a device is in', () => {
    const rows = devicesIn(zones, devices, products, 1)
    expect(rows.find(d => d.id === 1).label).toBe('M-1')
    expect(rows.find(d => d.id === 2)).toMatchObject({ label: 'C-1', isCase: true })
    expect(rows.find(d => d.id === 3)).toMatchObject({ label: '#3', caseLabel: 'C-1', inCaseId: 2 })
  })
  it('has no devices for no location', () => {
    expect(devicesIn(zones, devices, products, null)).toEqual([])
  })
  it('walks the location tree', () => {
    expect([...zoneAndDescendants(zones, 1)].sort()).toEqual([1, 2])
    expect(zonePath(zones, 2).map(p => p.name)).toEqual(['Z1', 'Z2'])
  })
})

import { describe, expect, it } from 'vitest'
import {
  buildWarehouseScene, framingFor, shapeOf, summarizeFindings, dimensionCoverage, LARGE_ITEM_CM,
} from '../../src/utils/warehouse-scene'

const zone = (id, over = {}) => ({
  id, name: `Z${id}`, zone_type: 'rack', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0,
  map_width: 100, map_depth: 50, map_height: 230, rotation: 0, ...over,
})
const product = (id, over = {}) => ({ id, name: `P${id}`, width_cm: null, depth_cm: null, height_cm: null, ...over })
const device = (id, product_id, zoneId, over = {}) => ({ id, product_id, location_zone_id: zoneId, status: 'available', ...over })
const codes = scene => scene.findings.map(f => f.code)

function warehouse() {
  const zones = [
    zone(1, { zone_type: 'warehouse', map_width: 1000, map_depth: 800, map_height: 300 }),
    zone(2, { parent_id: 1, pos_x: 100, pos_y: 100, map_width: 120, map_depth: 60 }),
    zone(3, { zone_type: 'shelf', parent_id: 2, pos_x: 100, pos_y: 100, pos_z: 40, map_width: 120, map_depth: 60, map_height: 3 }),
    zone(4, { zone_type: 'bin', parent_id: 1, pos_x: 400, pos_y: 100, map_width: 40, map_depth: 30, map_height: 30 }),
    zone(5, { zone_type: 'shelf', parent_id: 1, pos_x: 600, pos_y: 100, map_width: 100, map_depth: 40, map_height: 180 }),
  ]
  return zones
}

describe('shapeOf', () => {
  it('tells a rack board from a stand-alone shelf unit', () => {
    const rack = zone(2)
    expect(shapeOf(zone(3, { zone_type: 'shelf', map_height: 3 }), rack)).toBe('board')
    expect(shapeOf(zone(3, { zone_type: 'shelf', map_height: 60 }), rack)).toBe('board')
    expect(shapeOf(zone(3, { zone_type: 'shelf', map_height: 180 }), null)).toBe('shelf_unit')
    expect(shapeOf(zone(3, { zone_type: 'shelf', map_height: 5 }), null)).toBe('board')
  })
  it('maps the other types', () => {
    expect(shapeOf(zone(1, { zone_type: 'bin' }))).toBe('bin')
    expect(shapeOf(zone(1, { zone_type: 'warehouse' }))).toBe('floor')
    expect(shapeOf(zone(1, { zone_type: 'truck' }))).toBe('platform')
    expect(shapeOf(zone(1, { zone_type: 'pallet' }))).toBe('pallet')
  })
})

describe('buildWarehouseScene locations', () => {
  it('builds clean data without findings', () => {
    const scene = buildWarehouseScene({ zones: warehouse() })
    expect(scene.boxes).toHaveLength(5)
    expect(scene.findings.filter(f => f.severity === 'warning')).toEqual([])
    expect(scene.bounds.max).toEqual({ x: 1000, y: 800, z: 300 })
    expect(scene.boxes[0].zoneId).toBe(1) // parents first
  })

  it('swaps the footprint for a quarter turn and flags other angles', () => {
    const scene = buildWarehouseScene({ zones: [zone(1, { rotation: 90, map_width: 100, map_depth: 40 }), zone(2, { pos_x: 500, rotation: 45 })] })
    const turned = scene.boxes.find(b => b.zoneId === 1)
    expect(turned.footprint.x1 - turned.footprint.x0).toBe(40)
    expect(turned.footprint.y1 - turned.footprint.y0).toBe(100)
    expect(codes(scene)).toContain('zone_rotation_not_right_angle')
    expect(codes(scene).filter(c => c === 'zone_rotation_not_right_angle')).toHaveLength(1)
  })

  it('boxes a location turned by any angle by the rectangle round it', () => {
    const scene = buildWarehouseScene({ zones: [zone(1, { rotation: 45, map_width: 100, map_depth: 100 })] })
    const f = scene.boxes[0].footprint
    expect(f.x1 - f.x0).toBeCloseTo(141.421, 2)
    expect(f.y1 - f.y0).toBeCloseTo(141.421, 2)
    expect((f.x0 + f.x1) / 2).toBeCloseTo(50, 2) // still centred on the same middle
  })

  it('reports locations with no position or no size and leaves them out', () => {
    const scene = buildWarehouseScene({ zones: [zone(1), zone(2, { pos_x: null, pos_y: null }), zone(3, { map_width: null })] })
    expect(scene.boxes.map(b => b.id)).toEqual([1])
    expect(scene.omitted).toEqual([2, 3])
    expect(codes(scene)).toEqual(expect.arrayContaining(['zone_no_position', 'zone_no_size']))
  })

  it('reports a missing height, a child outside its parent and overlapping siblings', () => {
    const zones = [
      zone(1, { zone_type: 'warehouse', map_width: 500, map_depth: 500 }),
      zone(2, { parent_id: 1, map_height: null, pos_x: 10, pos_y: 10 }),
      zone(3, { parent_id: 1, pos_x: 50, pos_y: 20 }),
      zone(4, { parent_id: 1, pos_x: 480, pos_y: 10 }),
    ]
    const scene = buildWarehouseScene({ zones })
    expect(codes(scene)).toEqual(expect.arrayContaining(['zone_no_height', 'zone_overlap', 'zone_outside_parent']))
    expect(scene.boxes.find(b => b.id === 2).h).toBe(230) // by type
  })

  it('does not call stacked locations overlapping', () => {
    const zones = [zone(1, { pos_z: 0, map_height: 40 }), zone(2, { pos_z: 40, map_height: 40 })]
    expect(codes(buildWarehouseScene({ zones }))).not.toContain('zone_overlap')
  })

  it('lets a bin stand on a thin shelf board without calling it taller than its parent', () => {
    const zones = [
      zone(1, { zone_type: 'shelf', map_height: 3, pos_z: 50 }),
      zone(2, { zone_type: 'bin', parent_id: 1, pos_z: 53, map_height: 35, map_width: 40, map_depth: 30 }),
    ]
    expect(codes(buildWarehouseScene({ zones }))).not.toContain('zone_taller_than_parent')
  })

  it('keeps to one site', () => {
    const zones = [zone(1, { effective_site_id: 1 }), zone(2, { effective_site_id: 2, pos_x: 300 })]
    expect(buildWarehouseScene({ zones, siteId: 2 }).boxes.map(b => b.id)).toEqual([2])
  })
})

describe('buildWarehouseScene devices', () => {
  const zones = warehouse()
  const products = [
    product(1, { width_cm: 60, depth_cm: 40, height_cm: 30 }), // large
    product(2, { width_cm: 5, depth_cm: 5, height_cm: 20 }), // small
    product(3), // no dimensions
    product(4, { product_type: 'case', width_cm: 100, depth_cm: 50, height_cm: 50 }),
    product(5, { product_type: 'case' }),
  ]

  it('draws a large item alone and groups the rest per product', () => {
    const devices = [device(1, 1, 3), device(2, 2, 3), device(3, 2, 3), device(4, 3, 3)]
    const scene = buildWarehouseScene({ zones, devices, products })
    expect(scene.items.filter(i => i.kind === 'device')).toHaveLength(1)
    const groups = scene.items.filter(i => i.kind === 'group')
    expect(groups.map(g => [g.productId, g.count])).toEqual([[2, 2], [3, 1]])
    expect(groups.find(g => g.productId === 3).defaulted).toBe(true)
    expect(LARGE_ITEM_CM).toBe(30)
  })

  it('puts things in the middle of the location unless they have a position', () => {
    // zone 1 is the warehouse floor: x 0..1000, y 0..800, centre (500, 400)
    const one = buildWarehouseScene({ zones, devices: [device(1, 4, 1)], products })
    const solo = one.items.find(i => i.deviceId === 1)
    expect(solo.x + solo.w / 2).toBeCloseTo(500)
    expect(solo.y + solo.d / 2).toBeCloseTo(400)

    const placed = buildWarehouseScene({ zones, devices: [device(1, 4, 1, { map_x: -20, map_y: 5 })], products })
    const moved = placed.items.find(i => i.deviceId === 1)
    expect(moved.x + moved.w / 2).toBeCloseTo(480)
    expect(moved.y + moved.d / 2).toBeCloseTo(405)
  })

  it('keeps a placed device out of the flow of the rest and inside the location', () => {
    const devices = [device(1, 4, 5, { map_x: 9999, map_y: 0 }), device(2, 5, 5)]
    const scene = buildWarehouseScene({ zones, devices, products })
    const placed = scene.items.find(i => i.deviceId === 1)
    expect(placed.x + placed.w).toBeLessThanOrEqual(700)
    const other = scene.items.find(i => i.deviceId === 2)
    expect(other.x + other.w / 2).toBeCloseTo(650) // centred on its own, not beside the other
  })

  it('turns a device in place and keeps the turned shape inside the location', () => {
    const scene = buildWarehouseScene({ zones, devices: [device(1, 4, 1, { map_rotation: 90 })], products })
    const item = scene.items.find(i => i.deviceId === 1)
    expect(item.rotation).toBe(90)
    expect(item.x + item.w / 2).toBeCloseTo(500) // still in the middle: only turned
    const edge = buildWarehouseScene({ zones, devices: [device(1, 4, 1, { map_x: 9999, map_y: 0, map_rotation: 90 })], products })
    const turned = edge.items.find(i => i.deviceId === 1)
    expect(turned.x + turned.w / 2 + turned.d / 2).toBeLessThanOrEqual(1000) // a quarter turn swaps width and depth
  })

  it('does not centre a block that is bigger than the floor', () => {
    // zone 5 is 100 x 40; three 60 x 40 things overflow it and stay where the flow put them
    const scene = buildWarehouseScene({ zones, devices: [device(1, 1, 5), device(2, 1, 5), device(3, 1, 5)], products })
    const xs = scene.items.map(i => i.x)
    expect(Math.min(...xs)).toBeGreaterThanOrEqual(600)
  })

  it('ignores a position in a bin, where contents are one fill', () => {
    const scene = buildWarehouseScene({ zones, devices: [device(1, 2, 4, { map_x: 5, map_y: 5 })], products })
    expect(scene.items.map(i => i.kind)).toEqual(['fill'])
  })

  it('puts the items on the board and keeps them deterministic', () => {
    const devices = [device(1, 1, 3), device(2, 2, 3)]
    const a = buildWarehouseScene({ zones, devices, products })
    const b = buildWarehouseScene({ zones, devices: [...devices].reverse(), products })
    expect(a.items).toEqual(b.items)
    expect(a.items[0].z).toBe(43) // board at 40 + 3
  })

  it('shows what is in a bin as one fill', () => {
    const devices = [device(1, 1, 4), device(2, 2, 4), device(3, 3, 4)]
    const scene = buildWarehouseScene({ zones, devices, products })
    expect(scene.items).toHaveLength(1)
    expect(scene.items[0]).toMatchObject({ kind: 'fill', count: 3 })
  })

  it('draws a case, and puts devices in a case where the case is', () => {
    const devices = [device(1, 4, 5), device(2, 2, null, { case_device_id: 1 }), device(3, 2, 99, { case_device_id: 1 })]
    const scene = buildWarehouseScene({ zones, devices, products })
    expect(scene.items).toHaveLength(1)
    expect(scene.items[0]).toMatchObject({ kind: 'case', contents: 2, deviceIds: [1, 2, 3] })
  })

  it('counts devices in a case inside a case for both cases', () => {
    const devices = [device(1, 4, 5), device(2, 4, null, { case_device_id: 1 }), device(3, 2, null, { case_device_id: 2 })]
    const scene = buildWarehouseScene({ zones, devices, products })
    expect(scene.items).toHaveLength(1)
    expect(scene.items[0]).toMatchObject({ kind: 'case', contents: 2 })
    expect(scene.items[0].deviceIds.sort()).toEqual([1, 2, 3])
  })

  it('draws a case without a size at a guess and reports it', () => {
    const scene = buildWarehouseScene({ zones, devices: [device(1, 5, 5)], products })
    expect(scene.items[0]).toMatchObject({ kind: 'case', defaulted: true })
    expect(codes(scene)).toContain('case_no_dimensions')
  })

  it('skips devices that are out on a job or in transit, and reports ones in undrawn locations', () => {
    const z = [...zones, zone(9, { pos_x: null })]
    const devices = [device(1, 1, 3, { status: 'on_job' }), device(2, 1, 3, { status: 'in_transit' }), device(3, 1, 9)]
    const scene = buildWarehouseScene({ zones: z, devices, products })
    expect(scene.items).toHaveLength(0)
    expect(codes(scene)).toContain('devices_in_undrawn_zone')
  })

  it('reports products without dimensions, worst first with a count, and a size distribution', () => {
    const devices = [device(1, 1, 3), device(2, 2, 3), device(3, 3, 3), device(4, 3, 3)]
    const scene = buildWarehouseScene({ zones, devices, products })
    const missing = scene.findings.filter(f => f.code === 'product_no_dimensions')
    expect(missing).toEqual([expect.objectContaining({ productId: 3, count: 2 })])
    expect(scene.stats.longestSides['30-60']).toBe(0)
    expect(scene.stats.longestSides['60-100']).toBe(1) // 60 cm
    expect(scene.stats.longestSides['10-30']).toBe(1) // 20 cm
    expect(dimensionCoverage(devices, products)).toEqual({ products: 3, withDimensions: 2, missing: 1 })
  })

  it('counts devices with no location, by product, worst first', () => {
    const devices = [device(1, 2, null), device(2, 3, null), device(3, 3, null), device(4, 1, 3), device(5, 2, null, { status: 'on_job' })]
    const scene = buildWarehouseScene({ zones, devices, products })
    const finding = scene.findings.find(f => f.code === 'devices_no_location')
    expect(finding.count).toBe(3)
    expect(finding.products.map(p => [p.productId, p.count])).toEqual([[3, 2], [2, 1]])
    expect(scene.stats.unlocated).toBe(3)
  })

  it('does not count a device in a case as unlocated', () => {
    const devices = [device(1, 4, 5), device(2, 2, null, { case_device_id: 1 })]
    expect(codes(buildWarehouseScene({ zones, devices, products }))).not.toContain('devices_no_location')
  })

  it('flags items that do not fit', () => {
    const big = product(7, { width_cm: 90, depth_cm: 50, height_cm: 50 })
    const devices = [1, 2, 3, 4, 5, 6].map(i => device(i, 7, 5))
    const scene = buildWarehouseScene({ zones: warehouse(), devices, products: [big] })
    expect(codes(scene)).toContain('items_do_not_fit')
  })

  it('summarises findings by code, warnings first', () => {
    const scene = buildWarehouseScene({ zones: [zone(1, { rotation: 45 }), zone(2, { map_height: null, pos_x: 300 })] })
    const summary = summarizeFindings(scene.findings)
    expect(summary[0].severity).toBe('warning')
    expect(summary.at(-1).code).toBe('zone_no_height')
  })
})

describe('framingFor', () => {
  it('returns null with nothing to look at', () => {
    expect(framingFor(buildWarehouseScene({ zones: warehouse() }), [999])).toBeNull()
  })

  it('looks at the centre of the highlighted location from far enough', () => {
    const scene = buildWarehouseScene({ zones: warehouse() })
    const framing = framingFor(scene, [5])
    expect(framing.target).toEqual({ x: 650, y: 120, z: 90 })
    expect(framing.position.z).toBeGreaterThan(framing.target.z)
    expect(framing.distance).toBeGreaterThan(framing.radius)
  })

  it('looks at a selected device rather than the whole location it is in', () => {
    const scene = buildWarehouseScene({ zones: warehouse() })
    const item = { deviceIds: [42], x: 10, y: 20, z: 0, w: 30, d: 20, h: 10 }
    const framing = framingFor({ ...scene, items: [...scene.items, item] }, [1], [42])
    expect(framing.target).toEqual({ x: 25, y: 30, z: 5 })
    expect(framingFor(scene, [1], [42]).target).toEqual(framingFor(scene, [1]).target) // not drawn: the location
  })

  it('stays further away for a bigger selection', () => {
    const scene = buildWarehouseScene({ zones: warehouse() })
    expect(framingFor(scene, [2, 5]).distance).toBeGreaterThan(framingFor(scene, [5]).distance)
  })

  it('comes from the side with nothing in the way', () => {
    // A wall of racks in front of the target (larger y, the bottom of the 2D map) blocks the front.
    const zones = [
      zone(1, { pos_x: 0, pos_y: 100, map_width: 100, map_depth: 50 }),
      zone(2, { pos_x: -400, pos_y: 250, map_width: 900, map_depth: 30 }),
    ]
    const scene = buildWarehouseScene({ zones })
    const framing = framingFor(scene, [1])
    expect(framing.azimuthDegrees).not.toBe(0)
    expect(framing.blocked).toBe(0)
  })

  it('does not count the room around the target as in the way', () => {
    const scene = buildWarehouseScene({ zones: warehouse() })
    expect(framingFor(scene, [3]).blocked).toBe(0)
  })
})

describe('devices stacked on each other', () => {
  const room = [{ id: 1, name: 'Room', zone_type: 'warehouse', pos_x: 0, pos_y: 0, pos_z: 0, map_width: 600, map_depth: 400, map_height: 300, rotation: 0 }]
  const products = [{ id: 1, name: 'Amp', width_cm: 60, depth_cm: 40, height_cm: 30 }]
  const dev = (id, over = {}) => ({ id, product_id: 1, location_zone_id: 1, status: 'available', asset_tag: `A${id}`, ...over })
  const itemOf = (scene, id) => scene.items.find(i => i.deviceIds[0] === id)

  it('puts a device on top of the one it is stacked on and centres it there', () => {
    const scene = buildWarehouseScene({ zones: room, devices: [dev(1, { map_x: 100, map_y: 50 }), dev(2, { map_on_device_id: 1 })], products })
    const base = itemOf(scene, 1)
    const top = itemOf(scene, 2)
    expect(top.z).toBe(base.z + base.h)
    expect(top.x + top.w / 2).toBeCloseTo(base.x + base.w / 2)
    expect(top.y + top.d / 2).toBeCloseTo(base.y + base.d / 2)
  })
  it('adds the raise to what it stands on, or to the floor, and keeps a spot of its own', () => {
    const scene = buildWarehouseScene({ zones: room, devices: [dev(1, { map_x: 100, map_y: 50 }), dev(2, { map_on_device_id: 1, map_z: 10, map_x: -50, map_y: 0 }), dev(3, { map_z: 40, map_x: 200, map_y: 0 })], products })
    expect(itemOf(scene, 2).z).toBe(itemOf(scene, 1).z + 30 + 10)
    expect(itemOf(scene, 2).x + 30).not.toBeCloseTo(itemOf(scene, 1).x + 30)
    expect(itemOf(scene, 3).z).toBe(itemOf(scene, 1).z + 40)
  })
  it('stacks chains, and a loop or a missing support falls back to the floor', () => {
    const chain = buildWarehouseScene({ zones: room, devices: [dev(1, { map_x: 0, map_y: 0 }), dev(2, { map_on_device_id: 1 }), dev(3, { map_on_device_id: 2 })], products })
    expect(itemOf(chain, 3).z).toBe(itemOf(chain, 1).z + 60)
    const loop = buildWarehouseScene({ zones: room, devices: [dev(1, { map_on_device_id: 2 }), dev(2, { map_on_device_id: 1 })], products })
    expect(loop.items.map(i => i.z).every(Number.isFinite)).toBe(true)
    const missing = buildWarehouseScene({ zones: room, devices: [dev(1, { map_on_device_id: 99 })], products })
    expect(itemOf(missing, 1).z).toBe(0)
  })
})

describe('stock counted by quantity', () => {
  const dims = { width_cm: 10, depth_cm: 10, height_cm: 5 }
  const build = (over, stockLevels, products = [product(1, dims)], zones = [zone(1, over)]) => buildWarehouseScene({ zones, products, stockLevels })
  const stockItem = scene => scene.items.find(item => item.stock)

  it('stands where it was put by hand, and leaves the others where they stand', () => {
    const rows = [{ product_id: 1, zone_id: 1, on_hand: 4 }, { product_id: 2, zone_id: 1, on_hand: 4 }]
    const products = [product(1, dims), product(2, dims)]
    const room = { map_width: 400, map_depth: 400 }
    const placed = build(room, [{ ...rows[0], map_x: 100, map_y: -50, map_rotation: 90 }, rows[1]], products)
    const pile = placed.items.find(item => item.id === 'stock-1-1')
    expect([pile.x + pile.w / 2, pile.y + pile.d / 2, pile.rotation]).toEqual([300, 150, 90])
    const alone = build(room, [rows[1]], products).items[0]
    expect(placed.items.find(item => item.id === 'stock-1-2')).toMatchObject({ x: alone.x, y: alone.y })
  })

  it('is one item per product and location, with the quantity', () => {
    const scene = build({ map_width: 200, map_depth: 100 }, [
      { product_id: 1, zone_id: 1, on_hand: 9 }, { product_id: 2, zone_id: 1, on_hand: 4 },
      { product_id: 1, zone_id: 1, on_hand: 0 }, { product_id: 99, zone_id: 1, on_hand: 3 }, { product_id: 1, zone_id: 77, on_hand: 3 },
    ], [product(1, dims), product(2)])
    expect(scene.items.map(i => [i.id, i.count, i.defaulted])).toEqual([['stock-1-1', 9, false], ['stock-1-2', 4, true]])
    expect(scene.items[0]).toMatchObject({ w: 30, d: 30, h: 5, deviceIds: [] })
    expect(scene.items[0].x + scene.items[0].w).toBeLessThanOrEqual(scene.items[1].x)
    expect(scene.stats).toMatchObject({ devices: 0, placed: 0 })
    expect(scene.findings.filter(f => f.code === 'product_no_dimensions').map(f => f.productId)).toEqual([2])
  })

  it('keeps thousands of units inside the location', () => {
    const item = stockItem(build({ map_width: 60, map_depth: 40, map_height: 50 }, [{ product_id: 1, zone_id: 1, on_hand: 100000 }]))
    expect(item.count).toBe(100000)
    expect([item.w <= 56, item.d <= 36, item.h <= 50]).toEqual([true, true, true])
  })

  it('piles up to the next shelf and stands on a pallet', () => {
    const zones = [
      zone(1, { map_width: 100, map_depth: 50, map_height: 200 }),
      zone(2, { parent_id: 1, zone_type: 'shelf', map_width: 100, map_depth: 50, map_height: 3, pos_z: 50 }),
      zone(3, { parent_id: 1, zone_type: 'shelf', map_width: 100, map_depth: 50, map_height: 3, pos_z: 90 }),
      zone(4, { zone_type: 'pallet', pos_x: 500, map_width: 120, map_depth: 80, map_height: 15 }),
    ]
    const scene = build({}, [{ product_id: 1, zone_id: 2, on_hand: 5000 }, { product_id: 1, zone_id: 4, on_hand: 200 }], [product(1, dims)], zones)
    const [shelf, pallet] = scene.items
    expect(shelf.z).toBe(53)
    expect(shelf.z + shelf.h).toBeLessThanOrEqual(90)
    expect(pallet.z).toBe(15)
    expect(codes(scene)).not.toContain('items_do_not_fit')
  })

  it('stands beside or in front of the devices, and on top only when there is no room', () => {
    const speaker = product(2, { width_cm: 50, depth_cm: 40, height_cm: 60 })
    const speakers = n => Array.from({ length: n }, (_, i) => device(i + 1, 2, 1))
    const at = (n, over) => {
      const { items } = buildWarehouseScene({ zones: [zone(1, over)], products: [product(1, dims), speaker], devices: speakers(n), stockLevels: [{ product_id: 1, zone_id: 1, on_hand: 500 }] })
      const pile = items.find(i => i.stock)
      const hit = items.some(i => !i.stock && i.x < pile.x + pile.w && pile.x < i.x + i.w && i.y < pile.y + pile.d && pile.y < i.y + i.d && i.z < pile.z + pile.h && pile.z < i.z + i.h)
      return [pile.z, hit]
    }
    expect(at(1, { map_width: 210, map_depth: 50 })).toEqual([0, false]) // beside
    expect(at(4, { map_width: 210, map_depth: 100 })).toEqual([0, false]) // in front
    expect(at(4, { map_width: 210, map_depth: 45 })).toEqual([60, false]) // on top
  })

  it('fills a bin by the size of the units, together with its devices', () => {
    const bin = { zone_type: 'bin', map_width: 44, map_depth: 34, map_height: 32 } // 40 x 30 x 30 inside
    const fill = build(bin, [{ product_id: 1, zone_id: 1, on_hand: 36 }]).items[0]
    expect(fill).toMatchObject({ kind: 'fill', count: 36, deviceIds: [] })
    expect(fill.fraction).toBeCloseTo(0.5)
    expect(build(bin, [{ product_id: 2, zone_id: 1, on_hand: 5 }], [product(2)]).items[0].fraction).toBeCloseTo(0.25)
  })

  it('counts for how many products have dimensions', () => {
    expect(dimensionCoverage([], [product(1, dims), product(2)], [{ product_id: 1, on_hand: 1 }, { product_id: 2, on_hand: 2 }])).toMatchObject({ products: 2, withDimensions: 1 })
  })
})

describe('devices packed in a case that is not there', () => {
  const speaker = product(1, { width_cm: 40, depth_cm: 40, height_cm: 60 })
  const flightCase = product(2, { product_type: 'case', width_cm: 80, depth_cm: 60, height_cm: 60 })
  const build = devices => buildWarehouseScene({ zones: [zone(1)], products: [speaker, flightCase], devices })

  it('stand on their own where they were left when the case is out', () => {
    const scene = build([device(1, 2, 1, { status: 'in_use' }), device(2, 1, 1, { case_device_id: 1 })])
    expect(scene.items.map(i => i.id)).toEqual(['device-2'])
  })

  it('stand on their own when the case has no location, and are reported when they have none either', () => {
    expect(build([device(1, 2, null), device(2, 1, 1, { case_device_id: 1 })]).items.map(i => i.id)).toEqual(['device-2'])
    const lost = build([device(1, 2, null), device(2, 1, null, { case_device_id: 1 })])
    expect(lost.stats.unlocated).toBe(2)
  })

  it('stay with an inner case that is there when the outer one is out', () => {
    const scene = build([device(1, 2, 1, { status: 'in_use' }), device(3, 2, 1, { case_device_id: 1 }), device(2, 1, 1, { case_device_id: 3 })])
    expect(scene.items.map(i => [i.id, i.contents])).toEqual([['device-3', 1]])
  })
})

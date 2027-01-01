import { describe, expect, it } from 'vitest'
import { buildWarehouseScene, framingFor } from '../../src/utils/warehouse-scene'
import { drawPlan, MAX_PILE_MODELS, previewPlan, HIGHLIGHT_COLOR } from '../../src/utils/warehouse-plan'
import { TYPE_COLORS } from '../../src/utils/zone-colors'

const zone = (id, over = {}) => ({
  id, name: `Z${id}`, zone_type: 'rack', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0,
  map_width: 100, map_depth: 50, map_height: 230, rotation: 0, ...over,
})
const product = (id, over = {}) => ({ id, name: `P${id}`, ...over })
const device = (id, product_id, zoneId, over = {}) => ({ id, product_id, location_zone_id: zoneId, status: 'available', ...over })

const zones = [
  zone(1, { zone_type: 'warehouse', map_width: 1000, map_depth: 800, map_height: 300 }),
  zone(2, { parent_id: 1, pos_x: 100, pos_y: 100, map_width: 120, map_depth: 60 }),
  zone(3, { zone_type: 'shelf', parent_id: 2, pos_x: 100, pos_y: 100, pos_z: 40, map_width: 120, map_depth: 60, map_height: 3 }),
  zone(4, { zone_type: 'bin', parent_id: 1, pos_x: 400, pos_y: 100, map_width: 40, map_depth: 30, map_height: 30 }),
  zone(5, { zone_type: 'shelf', parent_id: 1, pos_x: 600, pos_y: 100, map_width: 100, map_depth: 40, map_height: 180 }),
  zone(6, { zone_type: 'pallet', parent_id: 1, pos_x: 800, pos_y: 100, map_width: 120, map_depth: 80, map_height: 15 }),
]
const products = [
  product(1, { width_cm: 60, depth_cm: 40, height_cm: 30 }),
  product(2),
  product(4, { product_type: 'case', width_cm: 100, depth_cm: 50, height_cm: 50 }),
]
const parts = (plan, name, zoneId) => plan.parts.filter(p => p.part === name && (zoneId == null || p.zoneId === zoneId))

describe('drawPlan shapes', () => {
  const plan = drawPlan(buildWarehouseScene({ zones, devices: [], products }))

  it('draws a rack as posts and two frame boards, not a solid block', () => {
    expect(parts(plan, 'post', 2)).toHaveLength(4)
    expect(parts(plan, 'board', 2)).toHaveLength(2)
    expect(plan.parts.filter(p => p.zoneId === 2 && p.part === 'block')).toHaveLength(0)
  })
  it('draws a stand-alone shelf as an open unit with boards at several levels', () => {
    expect(parts(plan, 'post', 5)).toHaveLength(4)
    expect(parts(plan, 'board', 5)).toHaveLength(4)
  })
  it('draws a thin shelf under a rack as one board', () => {
    expect(parts(plan, 'board', 3)).toHaveLength(1)
  })
  it('draws a bin with a floor and four walls and no lid', () => {
    expect(parts(plan, 'bin-floor', 4)).toHaveLength(1)
    expect(parts(plan, 'bin-wall', 4)).toHaveLength(4)
    const tops = parts(plan, 'bin-wall', 4).map(p => p.cz + p.sz / 2)
    expect(Math.max(...tops)).toBe(30)
  })
  it('draws a pallet as a deck on runners and the warehouse as floor and walls', () => {
    expect(parts(plan, 'deck', 6)).toHaveLength(1)
    expect(parts(plan, 'runner', 6)).toHaveLength(3)
    expect(parts(plan, 'floor', 1)).toHaveLength(1)
    expect(parts(plan, 'wall', 1)).toHaveLength(4)
  })
  it('turns the parts of a rotated location about its centre', () => {
    const turned = drawPlan(buildWarehouseScene({ zones: [zone(1, { rotation: 90, map_width: 100, map_depth: 40 })] }))
    const post = turned.parts.filter(p => p.part === 'post')
    const xs = new Set(post.map(p => Math.round(p.cx)))
    const ys = new Set(post.map(p => Math.round(p.cy)))
    expect(xs.size).toBe(2)
    expect(ys.size).toBe(2)
    expect(Math.max(...xs) - Math.min(...xs)).toBeLessThan(Math.max(...ys) - Math.min(...ys)) // now taller than wide
    expect(post[0].rotation).toBe(90)
  })
})

describe('drawPlan devices', () => {
  it('draws a case as the flight case model at its own size', () => {
    const plan = drawPlan(buildWarehouseScene({ zones, devices: [device(1, 4, 5)], products }))
    expect(parts(plan, 'case-body')).toEqual([expect.objectContaining({ kind: 'model', base: 'flight_case', fileId: null, sx: 100, sy: 50, sz: 50 })])
  })

  it('shows a count badge on a closed case with devices, and the contents when opened', () => {
    const devices = [device(1, 4, 5), device(2, 1, null, { case_device_id: 1 }), device(3, 2, null, { case_device_id: 1 }), device(4, 2, null, { case_device_id: 1 })]
    const scene = buildWarehouseScene({ zones, devices, products })
    const closed = drawPlan(scene)
    expect(closed.parts.filter(p => p.kind === 'badge').map(p => p.text)).toEqual(['3'])
    expect(parts(closed, 'case-content')).toHaveLength(0)
    const open = drawPlan(scene, { openCaseIds: [1], devices, products })
    expect(parts(open, 'case-content')).toHaveLength(2)
    expect(parts(open, 'case-content').every(p => p.cz - p.sz / 2 === 2)).toBe(true) // on its floor: no wheels under a case this low
    expect(parts(open, 'case-frame')).toEqual([expect.objectContaining({ kind: 'model', base: 'flight_case_frame' })])
    expect(parts(open, 'case-body')[0].role).toBe('shell')
  })

  it('outlines blocks with guessed sizes and badges groups with a count', () => {
    const scene = buildWarehouseScene({ zones, devices: [device(1, 2, 3), device(2, 2, 3), device(3, 1, 3)], products })
    const plan = drawPlan(scene)
    const group = parts(plan, 'group')[0]
    expect(group).toMatchObject({ dashed: true, count: 2 })
    expect(parts(plan, 'device')[0].dashed).toBe(false)
    expect(plan.parts.filter(p => p.kind === 'badge').map(p => p.text)).toEqual(['2'])
  })

  it('draws bin contents as one fill that stays inside the bin', () => {
    const scene = buildWarehouseScene({ zones, devices: [device(1, 2, 4), device(2, 2, 4)], products })
    const fill = parts(drawPlan(scene), 'fill')[0]
    expect(fill.cz + fill.sz / 2).toBeLessThanOrEqual(30)
  })
})

describe('drawPlan cases and boards', () => {
  const devices = [device(1, 4, 5), device(2, 1, null, { case_device_id: 1 })]
  const scene = buildWarehouseScene({ zones, devices, products })

  it('gives every part of a case, and of an opened case, the location it is in', () => {
    for (const plan of [drawPlan(scene), drawPlan(scene, { openCaseIds: [1], devices, products })]) {
      const pieces = plan.parts.filter(p => p.kind !== 'badge' && (p.itemId === 'device-1' || p.part === 'case-content'))
      expect(pieces.length).toBeGreaterThan(0)
      expect(pieces.every(p => p.zoneId === 5)).toBe(true)
    }
  })

  it('turns a case amber when it, or a device inside it, is selected', () => {
    expect(parts(drawPlan(scene), 'case-body')[0].color).not.toBe(HIGHLIGHT_COLOR)
    expect(parts(drawPlan(scene, { selectedDeviceIds: [2] }), 'case-body')[0].color).toBe(HIGHLIGHT_COLOR)
  })

  it('draws a rack shelf as a thin board whatever height it is stored with, with items on top', () => {
    const tall = [zone(1), zone(2, { zone_type: 'shelf', parent_id: 1, map_height: 40, pos_z: 50 })]
    const built = buildWarehouseScene({ zones: tall, devices: [device(1, 2, 2)], products })
    const board = drawPlan(built).parts.find(p => p.part === 'board')
    expect(board.sz).toBe(3)
    expect(built.items[0].z).toBe(53)
  })
})

describe('drawPlan highlight', () => {
  const scene = buildWarehouseScene({ zones, devices: [device(1, 2, 3)], products })

  it('colours the target, makes its parents see-through and dims the rest', () => {
    const plan = drawPlan(scene, { highlightZoneIds: [3] })
    const roleOf = id => new Set(plan.parts.filter(p => p.zoneId === id && !p.itemId).map(p => p.role))
    expect(roleOf(3)).toEqual(new Set(['highlight']))
    expect(plan.parts.find(p => p.zoneId === 3).color).toBe(HIGHLIGHT_COLOR)
    expect(roleOf(2)).toEqual(new Set(['shell']))
    expect(roleOf(1)).toEqual(new Set(['shell']))
    expect(roleOf(4)).toEqual(new Set(['dim']))
    expect(roleOf(5)).toEqual(new Set(['dim']))
  })

  it('leaves everything solid when nothing is highlighted', () => {
    const plan = drawPlan(scene)
    expect(new Set(plan.parts.filter(p => p.kind === 'box').map(p => p.role))).toEqual(new Set(['solid']))
  })

  it('keeps the contents of a highlighted location solid and marks selected devices', () => {
    const plan = drawPlan(scene, { highlightZoneIds: [2], selectedDeviceIds: [1] })
    expect(plan.parts.find(p => p.part === 'group').role).toBe('highlight')
    expect(new Set(plan.parts.filter(p => p.zoneId === 3 && !p.itemId).map(p => p.role))).toEqual(new Set(['solid']))
  })

  it('frames the highlighted location with the camera it is drawn for', () => {
    const framing = framingFor(scene, [3])
    expect(framing.target.x).toBe(160)
    expect(framing.position.y).toBeGreaterThan(framing.target.y) // from the bottom of the 2D map
  })
})

describe('drawPlan models', () => {
  const devices = [device(1, 1, 5), device(2, 2, 5), device(3, 4, 5), device(4, 1, 2)]
  const scene = buildWarehouseScene({ zones, devices, products })
  const file = { fileId: 7, fit: 'stretch', turn: 90, triangles: 1000, base: null }
  const bodies = plan => Object.fromEntries(plan.parts.filter(p => p.itemId && p.kind !== 'badge').map(p => [p.itemId, p]))

  it('draws a device of a known size as its model, and what has no size as a block', () => {
    const drawn = bodies(drawPlan(scene, { products, modelFor: () => file }))
    expect(drawn['device-1']).toMatchObject({ kind: 'model', part: 'device', fileId: 7, fit: 'stretch', turn: 90, sx: 60, sy: 40, sz: 30, deviceIds: [1] })
    expect(drawn['group-5-2']).toMatchObject({ kind: 'box', dashed: true })
  })

  it('stays within the triangle budget, selected devices first, cases falling back to a flight case', () => {
    const modelFor = product => ({ ...file, base: product.product_type === 'case' ? 'flight_case' : null })
    const drawn = bodies(drawPlan(scene, { products, modelFor, maxTriangles: 1000, selectedDeviceIds: [4] }))
    expect(drawn['device-4']).toMatchObject({ kind: 'model', role: 'highlight', color: HIGHLIGHT_COLOR })
    expect(drawn['device-1'].kind).toBe('box')
    expect(drawn['device-3']).toMatchObject({ kind: 'model', base: 'flight_case', fileId: null })
  })

  it('draws a case as a plain box when that was chosen', () => {
    expect(bodies(drawPlan(scene, { products, modelFor: () => null }))['device-3']).toMatchObject({ kind: 'box', part: 'case-body' })
  })
})

describe('previewPlan', () => {
  it('shows a tiny thing enlarged, in its own proportions, and a big one as it is', () => {
    expect(previewPlan(null, { w: 2, d: 1, h: 2 }).plan.parts[0]).toMatchObject({ kind: 'box', sx: 40, sy: 20, sz: 40 })
    expect(previewPlan({ base: 'speaker' }, { w: 60, d: 30, h: 90 }).plan.parts[0]).toMatchObject({ kind: 'model', base: 'speaker', sx: 60, sy: 30, sz: 90 })
  })
})

describe('location colours', () => {
  it('gives a rack orange beams on blue posts, until it has a colour of its own', () => {
    const colours = color => Object.fromEntries(drawPlan(buildWarehouseScene({ zones: [zone(1, { color })] })).parts.map(p => [p.part, p.color]))
    expect(colours(null)).toEqual({ post: TYPE_COLORS.rack, board: '#dd6b1f' })
    expect(colours('#123456')).toEqual({ post: '#123456', board: '#123456' })
  })
})

describe('drawPlan item cap', () => {
  const many = Array.from({ length: 30 }, (_, i) => device(i + 1, 1, 5))
  const manyProducts = [product(1, { width_cm: 40, depth_cm: 40, height_cm: 40 })]
  const scene = buildWarehouseScene({ zones, devices: many, products: manyProducts })

  it('draws everything under the cap', () => {
    const plan = drawPlan(scene)
    expect(plan.shown).toBe(plan.total)
  })
  it('keeps the highlighted location first and reports how many are shown', () => {
    const plan = drawPlan(scene, { maxItems: 5, highlightZoneIds: [5] })
    expect(plan.total).toBe(30)
    expect(plan.shown).toBe(5)
    expect(plan.parts.filter(p => p.part === 'device')).toHaveLength(5)
  })
  it('keeps selected devices even far from the focus', () => {
    const plan = drawPlan(scene, { maxItems: 3, selectedDeviceIds: [30] })
    expect(plan.parts.some(p => p.part === 'device' && p.deviceIds.includes(30))).toBe(true)
  })
})

describe('textures', () => {
  it('gives floors, wood, metal and plastic parts a texture and leaves cases and blocks of colour alone', async () => {
    const { TEXTURE_OF, TEXTURE_TILE_CM } = await import('../../src/utils/warehouse-textures')
    const plan = drawPlan(buildWarehouseScene({ zones, devices: [device(1, 4, 5)], products }))
    const textureOf = name => new Set(plan.parts.filter(p => p.part === name).map(p => p.texture))
    expect(textureOf('floor')).toEqual(new Set(['concrete']))
    expect(textureOf('board')).toEqual(new Set(['wood']))
    expect(textureOf('post')).toEqual(new Set(['metal']))
    expect(textureOf('bin-wall')).toEqual(new Set(['plastic']))
    expect(textureOf('case-body')).toEqual(new Set([undefined]))
    expect(textureOf('wall')).toEqual(new Set([undefined])) // see-through walls stay clear
    for (const kind of Object.values(TEXTURE_OF)) expect(TEXTURE_TILE_CM[kind]).toBeGreaterThan(0)
  })
})

describe('drawPlan turned devices', () => {
  it('turns a case about its centre', () => {
    const flat = drawPlan(buildWarehouseScene({ zones, devices: [device(1, 4, 1)], products }))
    const turned = drawPlan(buildWarehouseScene({ zones, devices: [device(1, 4, 1, { map_rotation: 90 })], products }))
    const body = plan => plan.parts.find(p => p.part === 'case-body')
    expect(body(turned).rotation).toBe(90)
    expect(body(turned).cx).toBeCloseTo(body(flat).cx)
  })
})


describe('rooms that are not rectangles', () => {
  const L = { outline: [[0, 0], [600, 0], [600, 300], [300, 300], [300, 700], [0, 700]], holes: [[[50, 50], [150, 50], [150, 150], [50, 150]]] }
  const zone = { id: 1, zone_type: 'warehouse', name: 'Hall', pos_x: 100, pos_y: 100, pos_z: 0, map_width: 600, map_depth: 700, map_height: 300, rotation: 0, map_shape: L }

  it('draws the floor as one polygon and a wall along each edge, holes included', () => {
    const scene = buildWarehouseScene({ zones: [zone] })
    expect(scene.boxes[0].shape.outline).toHaveLength(6)
    const parts = drawPlan(scene).parts
    const floor = parts.filter(p => p.kind === 'poly')
    expect(floor).toHaveLength(1)
    expect(floor[0]).toMatchObject({ part: 'floor', cx: 400, cy: 450, outline: expect.any(Array) })
    expect(floor[0].outline[0]).toEqual([-300, -350])
    expect(parts.filter(p => p.part === 'wall')).toHaveLength(10) // 6 outside, 4 round the hole
    const first = parts.find(p => p.part === 'wall')
    expect(first).toMatchObject({ sx: 600, cx: 400, cy: 100, rotation: 0 })
  })

  it('flags a rack that stands in the notch of an L even though it is inside the box', () => {
    const rack = { id: 2, parent_id: 1, zone_type: 'rack', name: 'Rack', pos_x: 500, pos_y: 500, pos_z: 0, map_width: 100, map_depth: 50, map_height: 200, rotation: 0 }
    const inRoom = { ...rack, id: 3, pos_x: 150, pos_y: 600 }
    const findings = buildWarehouseScene({ zones: [zone, rack, inRoom] }).findings.filter(f => f.code === 'zone_outside_parent')
    expect(findings.map(f => f.zoneId)).toEqual([2])
  })

  it('draws a stage with an outline as one solid block of that shape', () => {
    const stage = { id: 5, zone_type: 'stage', name: 'Stage', pos_x: 0, pos_y: 0, pos_z: 0, map_width: 400, map_depth: 300, map_height: 100, rotation: 0, map_shape: { outline: [[0, 0], [400, 0], [400, 100], [100, 100], [100, 300], [0, 300]], holes: [] } }
    const parts = drawPlan(buildWarehouseScene({ zones: [stage] })).parts
    expect(parts).toHaveLength(1)
    expect(parts[0]).toMatchObject({ kind: 'poly', part: 'block', sz: 100, cz: 50 })
  })
})

describe('stock counted by quantity', () => {
  const one = product(1, { width_cm: 10, depth_cm: 10, height_cm: 5 })
  const sceneWith = (count, p = one) => buildWarehouseScene({ zones: [zone(1, { map_width: 300, map_depth: 300 })], products: [p], stockLevels: [{ product_id: 1, zone_id: 1, on_hand: count }] })
  const models = plan => plan.parts.filter(p => p.kind === 'model')
  const badge = plan => plan.parts.find(p => p.kind === 'badge').text
  const draw = (count, modelFor, over = {}, p = one) => drawPlan(sceneWith(count, p), { products: [p], modelFor, ...over })

  it('draws the model once per unit, side by side, with the quantity above', () => {
    const plan = draw(9, () => ({ base: 'cable' }))
    expect(models(plan)).toHaveLength(9)
    expect(new Set(models(plan).map(p => `${p.cx},${p.cy},${p.cz}`)).size).toBe(9)
    expect(models(plan)[0]).toMatchObject({ sx: 10, sy: 10, sz: 5, base: 'cable' })
    expect(badge(plan)).toBe('9')
    expect(badge(draw(1, () => ({ base: 'cable' })))).toBe('1')
  })

  it('is turned as a whole when it was turned by hand', () => {
    const at = (rotation) => {
      const scene = buildWarehouseScene({ zones: [zone(1, { map_width: 300, map_depth: 300 })], products: [one], stockLevels: [{ product_id: 1, zone_id: 1, on_hand: 2, map_x: 0, map_y: 0, map_rotation: rotation }] })
      return models(drawPlan(scene, { products: [one], modelFor: () => ({ base: 'cable' }) }))
    }
    const across = parts => [Math.round(Math.abs(parts[0].cx - parts[1].cx)), Math.round(Math.abs(parts[0].cy - parts[1].cy))]
    const straight = across(at(0))
    expect(Math.max(...straight)).toBeGreaterThan(0)
    expect(across(at(90))).toEqual([straight[1], straight[0]])
  })

  it('is highlighted when selected, as models, as a block and in a bin, and the camera goes to it', () => {
    const colors = (scene, options) => new Set(drawPlan(scene, { products: [one], selectedStockKeys: ['1-1'], ...options }).parts.filter(p => p.itemId && p.kind !== 'badge').map(p => p.color))
    expect(colors(sceneWith(3), { modelFor: () => ({ base: 'speaker' }) })).toEqual(new Set([HIGHLIGHT_COLOR]))
    expect(colors(sceneWith(3), {})).toEqual(new Set([HIGHLIGHT_COLOR]))
    const bin = buildWarehouseScene({ zones: [zone(1, { zone_type: 'bin' })], products: [one], stockLevels: [{ product_id: 1, zone_id: 1, on_hand: 3 }] })
    expect(colors(bin, {})).toEqual(new Set([HIGHLIGHT_COLOR]))
    const pile = sceneWith(3).items[0]
    expect(framingFor(sceneWith(3), [1], [], { stockKeys: ['1-1'] }).target.z).toBeCloseTo(pile.z + pile.h / 2)
  })

  it('stands out: the floor it is on keeps its colour, and other piles lose their number', () => {
    const scene = buildWarehouseScene({
      zones: [zone(1, { zone_type: 'warehouse' }), zone(2, { zone_type: 'warehouse', pos_x: 900 })], products: [one],
      stockLevels: [{ product_id: 1, zone_id: 1, on_hand: 3 }, { product_id: 1, zone_id: 2, on_hand: 8 }],
    })
    const { parts } = drawPlan(scene, { products: [one], highlightZoneIds: [1], selectedStockKeys: ['1-1'] })
    const own = parts.filter(p => p.zoneId === 1)
    expect(own.find(p => p.part === 'floor').color).not.toBe(HIGHLIGHT_COLOR)
    expect(own.find(p => p.part === 'wall').color).toBe(HIGHLIGHT_COLOR)
    expect(parts.filter(p => p.kind === 'badge').map(p => p.text)).toEqual(['3'])
    expect(drawPlan(scene, { products: [one], highlightZoneIds: [1] }).parts.find(p => p.part === 'floor').color).toBe(HIGHLIGHT_COLOR)
  })

  it('stops at a number of units, still in the middle and with the real quantity', () => {
    const plan = draw(500, () => ({ base: 'cable' }))
    expect(models(plan)).toHaveLength(MAX_PILE_MODELS)
    expect(badge(plan)).toBe('500')
    const xs = models(plan).map(p => p.cx)
    expect((Math.min(...xs) + Math.max(...xs)) / 2).toBeCloseTo(150)
  })

  it('is one block without a model', () => {
    const plan = draw(9, () => null)
    expect(models(plan)).toHaveLength(0)
    expect(parts(plan, 'group')).toHaveLength(1)
    expect(badge(plan)).toBe('9')
  })

  it('draws a built-in model at a guessed size, but not an uploaded one', () => {
    expect(models(draw(3, () => ({ base: 'cable' }), {}, product(1)))).toHaveLength(3)
    expect(models(draw(3, () => ({ fileId: 5, triangles: 10 }), {}, product(1)))).toHaveLength(0)
  })

  it('draws fewer units of an uploaded model when they would cost too much', () => {
    expect(models(draw(9, () => ({ fileId: 5, triangles: 100 }), { maxTriangles: 450 }))).toHaveLength(4)
    expect(parts(draw(9, () => ({ fileId: 5, triangles: 100 }), { maxTriangles: 50 }), 'group')).toHaveLength(1)
  })
})

describe('trucks, stages, workshops and own types', () => {
  const plan = (type, { devices = [], more = [], stockLevels = [], over = {} } = {}) => {
    const scene = buildWarehouseScene({ zones: [zone(1, { zone_type: type, ...over }), ...more], products: [product(1)], devices, stockLevels })
    return drawPlan(scene, { products: [product(1)] })
  }
  const room = p => [parts(p, 'block', 1).length, parts(p, 'floor', 1).length, parts(p, 'wall', 1).length]

  it('are open when something is in them, and solid when empty', () => {
    for (const type of ['truck', 'stage', 'workshop', 'office']) {
      expect(room(plan(type))).toEqual([1, 0, 0])
      expect(room(plan(type, { devices: [device(1, 1, 1)] }))).toEqual([0, 1, 4])
      expect(room(plan(type, { stockLevels: [{ product_id: 1, zone_id: 1, on_hand: 3 }] }))).toEqual([0, 1, 4])
      expect(room(plan(type, { more: [zone(2, { zone_type: 'rack', parent_id: 1 })] }))).toEqual([0, 1, 4])
    }
  })

  it('keep an outline', () => {
    const over = { map_width: 200, map_depth: 200, map_shape: { outline: [[0, 0], [200, 0], [0, 200]], holes: [] } }
    expect(room(plan('stage', { over, devices: [device(1, 1, 1)] }))).toEqual([0, 1, 3])
  })
})

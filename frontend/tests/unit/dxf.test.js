import { describe, expect, it } from 'vitest'
import { extentOf, isBinaryDxf, joinPaths, layersOf, parseDxf, roomsFromPaths, tidyRing, UNIT_CM } from '../../src/utils/dxf'

// Builds DXF text from [code, value] pairs.
const dxf = (entities, header = '') => `0\nSECTION\n2\nHEADER\n${header}0\nENDSEC\n0\nSECTION\n2\nENTITIES\n${entities.map(([c, v]) => `${c}\n${v}`).join('\n')}\n0\nENDSEC\n0\nEOF\n`
const line = (layer, x1, y1, x2, y2) => [[0, 'LINE'], [8, layer], [10, x1], [20, y1], [11, x2], [21, y2]]
const flat = list => list.flat()

describe('reading a DXF', () => {
  it('reads lines, polylines, circles and arcs with their layers and the drawing units', () => {
    const text = dxf([
      ...line('WALLS', 0, 0, 10, 0),
      [0, 'LWPOLYLINE'], [8, 'ROOMS'], [70, 1], [10, 0], [20, 0], [10, 5], [20, 0], [10, 5], [20, 5], [10, 0], [20, 5],
      [0, 'CIRCLE'], [8, 'COLUMNS'], [10, 2], [20, 2], [40, 1],
      [0, 'ARC'], [8, 'DOORS'], [10, 0], [20, 0], [40, 1], [50, 0], [51, 90],
      [0, 'INSERT'], [8, 'BLOCKS'], [2, 'CHAIR'],
    ], '9\n$INSUNITS\n70\n6\n')
    const out = parseDxf(text)
    expect(out.units).toBe('m')
    expect(out.skipped).toEqual({ INSERT: 1 })
    expect(layersOf(out.paths).map(l => l.name).sort()).toEqual(['COLUMNS', 'DOORS', 'ROOMS', 'WALLS'])
    expect(out.paths.find(p => p.layer === 'ROOMS')).toMatchObject({ closed: true, points: [[0, 0], [5, 0], [5, 5], [0, 5]] })
    expect(out.paths.find(p => p.layer === 'COLUMNS').closed).toBe(true)
    const arc = out.paths.find(p => p.layer === 'DOORS')
    expect(arc.points[0][0]).toBeCloseTo(1)
    expect(arc.points[arc.points.length - 1][1]).toBeCloseTo(1)
  })

  it('reads an old-style POLYLINE with VERTEX entities and a bulge as an arc', () => {
    const text = dxf([[0, 'POLYLINE'], [8, 'A'], [70, 1], [0, 'VERTEX'], [10, 0], [20, 0], [42, 1], [0, 'VERTEX'], [10, 10], [20, 0], [0, 'VERTEX'], [10, 10], [20, 10], [0, 'SEQEND']])
    const [path] = parseDxf(text).paths
    expect(path.closed).toBe(true)
    expect(path.points.length).toBeGreaterThan(4) // the bulge adds arc points between the first two corners
    expect(Math.min(...path.points.map(p => p[1]))).toBeLessThan(-1) // and bulges to the right of the way along
  })

  it('refuses binary files and files with no entities', () => {
    expect(isBinaryDxf('AutoCAD Binary DXF\r\n')).toBe(true)
    expect(() => parseDxf('AutoCAD Binary DXF\r\n\x1a')).toThrow('binary')
    expect(() => parseDxf('hello')).toThrow('empty')
  })
})

describe('making rooms of a drawing', () => {
  const square = (x, y, s) => flat([line('W', x, y, x + s, y), line('W', x + s, y, x + s, y + s), line('W', x + s, y + s, x, y + s), line('W', x, y + s, x, y)])

  it('joins separate lines that meet into a closed loop, in any order and direction', () => {
    const paths = parseDxf(dxf([...line('W', 0, 0, 10, 0), ...line('W', 10, 10, 10, 0), ...line('W', 10, 10, 0, 10), ...line('W', 0, 0, 0, 10)])).paths
    const joined = joinPaths(paths)
    expect(joined).toHaveLength(1)
    expect(joined[0]).toHaveLength(4)
    expect(joinPaths(parseDxf(dxf([...line('W', 0, 0, 10, 0), ...line('W', 10, 0, 10, 10)])).paths)).toEqual([]) // not closed
  })

  it('scales to centimetres, turns y up into plan y down, and starts at the origin', () => {
    const paths = parseDxf(dxf(square(100, 200, 10))).paths // a 10 m square, in metres
    const [room] = roomsFromPaths(paths, { cmPerUnit: UNIT_CM.m })
    const xs = room.points.map(p => p.x)
    const ys = room.points.map(p => p.y)
    expect([Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]).toEqual([0, 1000, 0, 1000])
    expect(room.area).toBeCloseTo(1_000_000, -2)
    expect(roomsFromPaths(paths, { cmPerUnit: UNIT_CM.m, offsetX: 500, offsetY: -300 })[0].points.map(p => p.x)).toContain(1500)
  })

  it('keeps the rooms of a drawing in place relative to each other, biggest first, and drops tiny ones', () => {
    const paths = parseDxf(dxf([...square(0, 0, 20), ...square(30, 0, 10), ...square(50, 0, 0.5)])).paths
    const rooms = roomsFromPaths(paths, { cmPerUnit: 100 })
    expect(rooms).toHaveLength(2) // the half-metre square is under a square metre... 0.25 m²
    expect(rooms[0].area).toBeGreaterThan(rooms[1].area)
    expect(Math.min(...rooms[1].points.map(p => p.x))).toBe(3000)
  })

  it('only takes the layers asked for', () => {
    const paths = [...parseDxf(dxf(square(0, 0, 10))).paths, ...parseDxf(dxf(flat([line('X', 0, 0, 5, 0), line('X', 5, 0, 5, 5), line('X', 5, 5, 0, 5), line('X', 0, 5, 0, 0)]))).paths]
    expect(roomsFromPaths(paths, { layers: ['X'], cmPerUnit: 100 })).toHaveLength(1)
    expect(roomsFromPaths(paths, { layers: ['nothing'], cmPerUnit: 100 })).toEqual([])
  })

  it('tidies a ring: no collinear points, within the point limit', () => {
    expect(tidyRing([[0, 0], [5, 0], [10, 0], [10, 10], [0, 10]])).toHaveLength(4)
    const circle = Array.from({ length: 600 }, (_, i) => [1000 * Math.cos((i / 600) * 2 * Math.PI), 1000 * Math.sin((i / 600) * 2 * Math.PI)])
    const tidy = tidyRing(circle, 200)
    expect(tidy.length).toBeLessThanOrEqual(200)
    expect(tidy.length).toBeGreaterThan(20)
  })

  it('tells how big the drawing is in the chosen unit', () => {
    const paths = parseDxf(dxf(square(0, 0, 4200))).paths
    expect(extentOf(paths, UNIT_CM.mm)).toEqual({ width: 420, depth: 420 })
  })
})

describe('big and noisy drawings', () => {
  it('simplifies a zigzag of thousands of points without overflowing the stack, to the point limit', () => {
    const zigzag = Array.from({ length: 5000 }, (_, i) => [i * 10, (i % 2) * 1000])
    const tidy = tidyRing(zigzag, 200)
    expect(tidy.length).toBeLessThanOrEqual(200)
    expect(tidy.length).toBeGreaterThan(3)
  })

  it('reads the extent and the rooms of a drawing with a huge number of points', () => {
    const paths = Array.from({ length: 150000 }, (_, i) => ({ layer: 'N', closed: false, points: [[i, 0], [i, 1]] }))
    paths.push({ layer: 'R', closed: true, points: [[0, 0], [1000, 0], [1000, 1000], [0, 1000]] })
    expect(extentOf(paths, 1).width).toBe(149999)
    expect(roomsFromPaths(paths, { layers: ['R'], cmPerUnit: 1 })).toHaveLength(1)
  })
})

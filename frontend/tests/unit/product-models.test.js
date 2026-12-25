import { describe, expect, it } from 'vitest'
import { BASE_MODELS, CASE_FRAME, PLAIN_BOX, baseModelShapes, groupOfModel, typicalSize } from '../../src/utils/base-models'
import { assignedModel, indexModels, modelToDraw } from '../../src/utils/product-models'
import { fitScale } from '../../src/utils/warehouse-models'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

// The outer box of a shape, per axis.
function extent(shape) {
  if (shape.form === 'wedge') return [[shape.x - shape.sx / 2, shape.x + shape.sx / 2], ...[0, 1].map(axis => [Math.min(...shape.side.map(c => c[axis])), Math.max(...shape.side.map(c => c[axis]))])]
  if (shape.form !== 'bar') return [['x', 'sx'], ['y', 'sy'], ['z', 'sz']].map(([at, size]) => [shape[at] - shape[size] / 2, shape[at] + shape[size] / 2])
  const length = Math.hypot(...shape.to.map((v, i) => v - shape.from[i]))
  return shape.to.map((v, i) => {
    const across = Math.sqrt(Math.max(0, 1 - ((v - shape.from[i]) / length) ** 2))
    return [Math.min(shape.from[i] - shape.r * across, v - shape.r2 * across), Math.max(shape.from[i] + shape.r * across, v + shape.r2 * across)]
  })
}

// How much the side of a wedge turns at each corner: all above zero when it goes round one way and
// is not folded, so that all its faces look outwards.
function turns(side) {
  return side.map((corner, i) => {
    const [next, after] = [side[(i + 1) % 4], side[(i + 2) % 4]]
    return (next[0] - corner[0]) * (after[1] - next[1]) - (next[1] - corner[1]) * (after[0] - next[0])
  })
}

describe('base models', () => {
  const keys = [...BASE_MODELS.filter(key => key !== PLAIN_BOX), CASE_FRAME]
  const sizes = [[4, 3, 2], [30, 30, 30], [120, 60, 80], [60, 120, 40], [300, 30, 30], [30, 30, 300], [40, 200, 200]]

  it.each(keys)('%s stays inside its size and has no empty or broken shapes', (key) => {
    for (const [w, d, h] of [...sizes, Object.values(typicalSize(key))]) {
      const shapes = baseModelShapes(key, { w, d, h })
      expect(shapes.length).toBeGreaterThan(0)
      for (const shape of shapes) {
        const sides = shape.form === 'wedge' ? [shape.sx, ...turns(shape.side)] : shape.form === 'bar' ? [shape.r, shape.r2, Math.hypot(...shape.to.map((v, i) => v - shape.from[i]))] : [shape.sx, shape.sy, shape.sz]
        expect(sides.every(side => side > 0), `${key} ${w}x${d}x${h} ${JSON.stringify(shape)}`).toBe(true)
        extent(shape).forEach(([lo, hi], axis) => {
          const [min, max] = [[-w / 2, w / 2], [-d / 2, d / 2], [0, h]][axis]
          expect(lo, `${key} ${w}x${d}x${h} ${JSON.stringify(shape)}`).toBeGreaterThanOrEqual(min - 0.01)
          expect(hi, `${key} ${w}x${d}x${h} ${JSON.stringify(shape)}`).toBeLessThanOrEqual(max + 0.01)
        })
      }
    }
  })

  it('has a name in the app for each', () => {
    for (const { inventory: { models } } of [en, sv]) {
      for (const key of BASE_MODELS) expect(models[`base_${key}`], key).toBeTruthy()
      for (const key of BASE_MODELS.filter(one => one !== PLAIN_BOX)) expect(models[`group_${groupOfModel(key)}`], key).toBeTruthy()
    }
  })
})

describe('which model a product is drawn with', () => {
  const categories = new Map([[1, { id: 1, parent_id: null }], [2, { id: 2, parent_id: 1 }]])
  const base = (scope, ref, model) => ({ scope, ref: String(ref), source: 'base', base_model: model, turn: 0 })
  const product = { id: 10, category_id: 2, product_type: 'equipment' }
  const drawn = (models, p = product) => modelToDraw(p, indexModels(models), categories)

  it('takes the closest: product, category, the categories above it, type', () => {
    const all = [base('product_type', 'equipment', 'truss'), base('category', 1, 'mixer'), base('category', 2, 'speaker'), base('product', 10, 'screen')]
    expect(drawn(all).base).toBe('screen')
    expect(drawn(all.slice(0, 3)).base).toBe('speaker')
    expect(drawn(all.slice(0, 2)).base).toBe('mixer')
    expect(drawn(all.slice(0, 1)).base).toBe('truss')
    expect(drawn([])).toBe(null)
    expect(assignedModel(product, indexModels(all), categories, { above: true }).base_model).toBe('speaker')
  })

  it('draws a case as a flight case unless told otherwise, also while its file is loading', () => {
    const box = { ...product, product_type: 'case' }
    expect(drawn([], box)).toEqual({ base: 'flight_case', turn: 0 })
    expect(drawn([base('product', 10, PLAIN_BOX)], box)).toBe(null)
    const file = { scope: 'product', ref: '10', source: 'file', file_id: 5, fit: 'stretch', turn: 90, triangles: 12 }
    expect(drawn([file], box)).toEqual({ fileId: 5, fit: 'stretch', turn: 90, triangles: 12, base: 'flight_case' })
    expect(drawn([file]).base).toBe(null)
  })

  it('does not draw a case as what its category is for', () => {
    const box = { ...product, product_type: 'case' }
    expect(drawn([base('category', 2, 'microphone')], box).base).toBe('flight_case')
    expect(drawn([base('category', 1, 'rack_case'), base('category', 2, 'microphone')], box).base).toBe('rack_case')
    expect(drawn([base('category', 2, 'microphone'), base('product_type', 'case', 'rack_case')], box).base).toBe('rack_case')
    expect(drawn([base('category', 2, PLAIN_BOX)], box)).toBe(null)
    expect(drawn([base('product', 10, 'microphone')], box).base).toBe('microphone')
    expect(drawn([{ scope: 'category', ref: '2', source: 'file', file_id: 5 }], box).fileId).toBe(5)
  })

  it('does not loop on categories that point at each other', () => {
    const loop = new Map([[1, { id: 1, parent_id: 2 }], [2, { id: 2, parent_id: 1 }]])
    expect(modelToDraw(product, indexModels([]), loop)).toBe(null)
  })
})

describe('fitScale', () => {
  it('keeps the shape or fills the size, also for a flat model', () => {
    expect(fitScale([1, 2, 1], [100, 100, 100], 'contain')).toEqual([50, 50, 50])
    expect(fitScale([1, 2, 1], [100, 100, 100], 'stretch')).toEqual([100, 50, 100])
    expect(fitScale([1, 0, 1], [100, 100, 50], 'stretch')).toEqual([100, 50, 50])
    expect(fitScale([0, 0, 0], [1, 1, 1], 'contain')).toEqual([1, 1, 1])
  })
})

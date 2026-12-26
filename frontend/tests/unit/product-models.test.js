import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { BASE_MODELS, PLAIN_BOX, groupOfModel } from '@sj-tech-sweden/3d-models'
import { assignedModel, indexModels, modelToDraw } from '../../src/utils/product-models'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

describe('the shared models', () => {
  it('has a name in the app for each', () => {
    for (const { inventory: { models } } of [en, sv]) {
      for (const key of BASE_MODELS) expect(models[`base_${key}`], key).toBeTruthy()
      for (const key of BASE_MODELS.filter(one => one !== PLAIN_BOX)) expect(models[`group_${groupOfModel(key)}`], key).toBeTruthy()
    }
  })

  it('have every model that the suggested categories start with', () => {
    const python = readFileSync('../backend/app/domain/inventory/category_models.py', 'utf8')
    const table = python.match(/MODEL_BY_CATEGORY_PATH = \{([^}]*)\}/)[1]
    const used = [...table.matchAll(/: "(\w+)"/g)].map(([, key]) => key)
    expect(used.length).toBeGreaterThan(0)
    expect(BASE_MODELS).toEqual(expect.arrayContaining(used))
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

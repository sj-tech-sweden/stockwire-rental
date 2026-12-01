import { describe, expect, it } from 'vitest'

import {
  bestSuggestionForProduct,
  carriedExcess,
  totalCovered,
  totalExcess,
  totalNeeded,
} from '../../src/utils/case-suggestions'

const suggestion = (overrides = {}) => ({
  case_product_id: 1,
  case_product_name: 'LED case',
  tier: 'grouping',
  reason: 'Covers 4 of 4 needed LED bar',
  coverage: [
    { product_id: 10, product_name: 'LED bar', needed: 4, case_units: 8, covered: 4, excess: 4 },
  ],
  ...overrides,
})

describe('case suggestion helpers', () => {
  it('sums coverage without changing needed quantities', () => {
    const item = suggestion()
    expect(totalCovered(item)).toBe(4)
    expect(totalNeeded(item)).toBe(4)
    expect(totalExcess(item)).toBe(4)
    expect(item.coverage[0].needed).toBe(4)
  })

  it('picks the best suggestion for a product', () => {
    const worse = suggestion({ case_product_id: 2, coverage: [
      { product_id: 10, product_name: 'LED bar', needed: 4, case_units: 4, covered: 4, excess: 0 },
    ] })
    const best = bestSuggestionForProduct([worse, suggestion()], 10)
    expect(best.case_product_id).toBe(2)
  })

  it('computes carried excess from picked minus required', () => {
    expect(carriedExcess({ quantity_required: 4, quantity_picked: 6 })).toBe(2)
    expect(carriedExcess({ quantity_required: 4, quantity_picked: 2 })).toBe(0)
  })
})

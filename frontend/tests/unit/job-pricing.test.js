import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

import {
  productClientRate,
  quoteMarkupFactor,
  requirementLine,
  summarizeRequirements,
} from '../../src/utils/job-pricing'

// The API serialises decimals as strings, exactly like these fixtures.
const parCan = { id: 1, name: 'Par can', rental_price: '0.00', daily_rate: '64.00', weight_kg: '2.500', replace_cost: '900.00', height_cm: '50', width_cm: '20', depth_cm: '10' }
const subRented = { id: 2, name: 'Partner LED wall', is_rental_product: true, rental_price: '18.00', daily_rate: '40.00', weight_kg: '10.000' }
const cable = { id: 7, name: 'XLR 10 m', unit_cost: '100.00' }

describe('job pricing', () => {
  it('charges the client price even when rental_price is the string "0.00"', () => {
    expect(productClientRate(parCan)).toBe(64)
    expect(requirementLine({ product_id: 1, quantity_required: 3 }, { product: parCan }).lineTotal).toBe(192)
  })

  it('never charges the supplier price', () => {
    expect(requirementLine({ product_id: 2, quantity_required: 1 }, { product: subRented }).unitPrice).toBe(40)
  })

  it("uses the line's own price, including an explicit zero", () => {
    expect(requirementLine({ product_id: 1, quantity_required: 2, unit_price: '50.00' }, { product: parCan }).lineTotal).toBe(100)
    expect(requirementLine({ product_id: 1, quantity_required: 2, unit_price: '0.00' }, { product: parCan }).lineTotal).toBe(0)
  })

  it('prices purchased items at cost plus markup, once, not per day', () => {
    const markupFactor = quoteMarkupFactor({ default_markup_pct: 50 })
    const line = requirementLine({ vendor_product_id: 7, quantity_required: 2 }, { vendorProduct: cable, markupFactor, rentalDays: 4 })
    expect(line).toMatchObject({ source: 'purchase', unitPrice: 150, lineTotal: 300 })
  })

  it('multiplies rental lines by the rental days', () => {
    expect(requirementLine({ product_id: 1, quantity_required: 1 }, { product: parCan, rentalDays: 3 }).lineTotal).toBe(192)
  })

  it('sums own, sub-rented and purchased lines for the job summary', () => {
    const totals = summarizeRequirements([
      { product_id: 1, quantity_required: 3 },
      { product_id: 2, quantity_required: 1 },
      { product_id: null, vendor_product_id: 7, quantity_required: 2 },
      { product_id: 1, quantity_required: 0, unit_price: '999' },
    ], {
      productById: new Map([[1, parCan], [2, subRented]]),
      vendorProductById: new Map([[7, cable]]),
      rentalDays: 2,
      markupFactor: quoteMarkupFactor({ default_markup_pct: 30 }),
    })
    // 64*3*2 + 40*1*2 + 130*2
    expect(totals.projectedPrice).toBeCloseTo(384 + 80 + 260)
    // Products travel with the job, purchased items have no product data.
    expect(totals.weightKg).toBeCloseTo(2.5 * 3 + 10)
    expect(totals.replacementCost).toBe(2700)
    expect(totals.volumeM3).toBeCloseTo(0.01 * 3)
  })

  it('is what the job page summary and the quote builder use', () => {
    const page = readFileSync(resolve(process.cwd(), 'src/pages/JobDetailPage.vue'), 'utf8')
    expect(page).toMatch(/summarizeRequirements\(\[\.\.\.requirementRows\.value, \.\.\.rentalRequirementRows\.value\]/)
    expect(page).not.toMatch(/rental_price \|\| product\.daily_rate/)
    const quote = readFileSync(resolve(process.cwd(), 'src/components/QuoteBuilder.vue'), 'utf8')
    expect(quote).toMatch(/requirementLine\(r, /)
    expect(quote).not.toMatch(/rental_price \?\?/)
  })
})

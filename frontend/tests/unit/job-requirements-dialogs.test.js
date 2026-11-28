import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import JobProductRequirementDialog from '../../src/components/JobProductRequirementDialog.vue'
import {
  filterRequirementSourceProducts,
  isVisibleRequirementRow,
  requirementsForBulkSave,
} from '../../src/utils/job-requirements'

describe('job requirement dialog regressions', () => {
  it('treats only non-zero requirement rows as visible', () => {
    expect(isVisibleRequirementRow({ quantity_required: 0, quantity_picked: 0 })).toBe(false)
    expect(isVisibleRequirementRow({ quantity_required: 2, quantity_picked: 0 })).toBe(true)
    expect(isVisibleRequirementRow({ quantity_required: 0, quantity_picked: 1 })).toBe(true)
  })

  it('allows the requirements dialog source list to include rentals only when requested', () => {
    const products = [
      { id: 1, product_type: 'equipment', is_rental_product: false },
      { id: 2, product_type: 'rental', is_rental_product: false },
      { id: 3, product_type: 'equipment', is_rental_product: true },
    ]

    expect(filterRequirementSourceProducts(products)).toEqual([
      { id: 1, product_type: 'equipment', is_rental_product: false },
    ])
    expect(filterRequirementSourceProducts(products, { includeRentalProducts: true })).toEqual(products)
    expect(JobProductRequirementDialog.props.includeRentalProducts).toBeDefined()
  })

  it('keeps requirements pushed after a page loaded when building a bulk save', () => {
    const toPayload = (row) => ({
      product_id: row.product_id ?? null,
      vendor_product_id: row.vendor_product_id ?? null,
      quantity_required: row.quantity_required ?? 1,
    })
    const local = [{ product_id: 1, quantity_required: 3 }]
    const store = [
      { job_id: 7, product_id: 1, quantity_required: 9 }, // stale copy of an edited row
      { job_id: 7, product_id: 2, quantity_required: 1 }, // pushed by Stagewire
      { job_id: 7, vendor_product_id: 4, quantity_required: 2 },
      { job_id: 8, product_id: 3, quantity_required: 5 }, // different job
    ]

    expect(requirementsForBulkSave(local, store, 7, toPayload)).toEqual([
      { product_id: 1, vendor_product_id: null, quantity_required: 3 },
      { product_id: 2, vendor_product_id: null, quantity_required: 1 },
      { product_id: null, vendor_product_id: 4, quantity_required: 2 },
    ])
  })

  it('enables rental inclusion from JobDetailPage', () => {
    const pageSource = readFileSync(resolve(process.cwd(), 'src/pages/JobDetailPage.vue'), 'utf8')

    expect(pageSource).toContain('JobRentalRequirementDialog')
  })
})

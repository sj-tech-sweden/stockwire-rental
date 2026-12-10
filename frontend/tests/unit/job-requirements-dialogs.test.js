import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import {
  filterRequirementSourceProducts,
  isVisibleRequirementRow,
  removedRequirements,
  requirementsForBulkSave,
  toJobRequirementPayload,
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
    const dialogSource = readFileSync(
      resolve(process.cwd(), 'src/components/JobProductRequirementDialog.vue'),
      'utf8',
    )
    expect(dialogSource).toContain('includeRentalProducts: Boolean')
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

  it('does not restore a requirement the user removed (#941)', () => {
    const store = [
      { id: 1, job_id: 7, product_id: 10, quantity_required: 2 },
      { id: 2, job_id: 7, product_id: 11, quantity_required: 1 }, // removed locally
      { id: 3, job_id: 7, product_id: 12, quantity_required: 4 }, // pushed after load
    ]
    const local = [{ id: 1, product_id: 10, quantity_required: 2 }]

    const items = requirementsForBulkSave(local, store, 7, toJobRequirementPayload, [1, 2])

    expect(items.map(item => item.product_id)).toEqual([10, 12])
    expect(removedRequirements(local, store, 7, toJobRequirementPayload, [1, 2]).map(req => req.id)).toEqual([2])
  })

  it('treats every removed row as removed, including the last one', () => {
    const store = [{ id: 5, job_id: 7, vendor_product_id: 9, quantity_required: 1 }]

    expect(requirementsForBulkSave([], store, 7, toJobRequirementPayload, [5])).toEqual([])
  })

  it('passes the loaded requirement ids from both job editors', () => {
    const pageSource = readFileSync(resolve(process.cwd(), 'src/pages/JobDetailPage.vue'), 'utf8')
    const dialogSource = readFileSync(resolve(process.cwd(), 'src/components/JobInfoDialog.vue'), 'utf8')

    expect(pageSource).toContain('{ knownIds: before.map(row => row.id) }')
    expect(dialogSource.match(/knownIds: loadedRequirementIds\.value/g)).toHaveLength(2)
  })

  it('enables rental inclusion from JobDetailPage', () => {
    const pageSource = readFileSync(resolve(process.cwd(), 'src/pages/JobDetailPage.vue'), 'utf8')

    expect(pageSource).toContain('JobRentalRequirementDialog')
  })

  it('preserves scan flags and prices in the bulk payload built for a direct save', () => {
    const items = requirementsForBulkSave(
      [
        { product_id: 1, quantity_required: 3, quantity_picked: 1, is_scannable: false, notes: 'check' },
        { vendor_product_id: 9, unit_price: '12.50', quantity_required: 1 },
        { quantity_required: 5 },
      ],
      [{ job_id: 7, vendor_product_id: 9, quantity_required: 4 }],
      7,
      toJobRequirementPayload,
    )

    expect(items).toHaveLength(2)
    expect(items[0]).toEqual({
      product_id: 1,
      vendor_product_id: null,
      unit_price: null,
      quantity_required: 3,
      quantity_picked: 1,
      notes: 'check',
      is_scannable: false,
    })
    expect(items[1]).toMatchObject({ vendor_product_id: 9, unit_price: 12.5, quantity_required: 1 })
  })

  it('saves requirements when the dialog is done instead of waiting for the job save', () => {
    const dialogPath = resolve(process.cwd(), 'src/components/JobProductRequirementDialog.vue')
    const dialogSource = readFileSync(dialogPath, 'utf8')
    const emitsBlock = dialogSource.match(/defineEmits\(\[([\s\S]*?)\]\)/)?.[1] || ''
    expect(emitsBlock).toContain("'saved'")
    expect(dialogSource).toMatch(/function finish\(\)[\s\S]*?emit\('saved'\)/)
    expect(dialogSource).toContain(':label="t(\'app.actions.done\')" @click="finish"')

    const rentalSource = readFileSync(
      resolve(process.cwd(), 'src/components/JobRentalRequirementDialog.vue'),
      'utf8',
    )
    expect(rentalSource).toContain('@saved="emit(\'saved\')"')

    const pageSource = readFileSync(resolve(process.cwd(), 'src/pages/JobDetailPage.vue'), 'utf8')
    expect(pageSource).toContain('@saved="onRequirementsSaved"')
    expect(pageSource).toContain('jobsStore.persistJobRequirements(jobId, [')
  })
})

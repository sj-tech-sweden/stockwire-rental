import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

import { mergeScannedProgress } from '../../src/utils/job-requirements'

describe('job page keeps up with scanning while an edit is pending', () => {
  it('takes picked counts from the server and keeps the pending edit', () => {
    const local = [{ id: 1, product_id: 7, quantity_required: 6, quantity_picked: 0 }]
    const server = [{ id: 1, product_id: 7, quantity_required: 4, quantity_picked: 3, job_id: 9 }]

    const added = mergeScannedProgress(local, server)

    expect(local).toEqual([{ id: 1, product_id: 7, quantity_required: 6, quantity_picked: 3 }])
    expect(added).toEqual([])
  })

  it('returns lines a scan added, but not unpicked lines the page removed', () => {
    const local = [{ id: 1, product_id: 7, quantity_required: 2, quantity_picked: 0 }]
    const server = [
      { id: 1, product_id: 7, quantity_required: 2, quantity_picked: 0 },
      { id: 2, product_id: 8, quantity_required: 0, quantity_picked: 1 },
      { id: 3, product_id: 9, quantity_required: 1, quantity_picked: 0 },
    ]

    const added = mergeScannedProgress(local, server)

    expect(added.map(row => [row.id, row.product_id, row.quantity_picked])).toEqual([[2, 8, 1]])
  })

  it('matches vendor catalog lines by their vendor product', () => {
    const local = [{ id: 4, product_id: null, vendor_product_id: 5, quantity_required: 1, quantity_picked: 0 }]
    mergeScannedProgress(local, [{ id: 4, product_id: null, vendor_product_id: 5, quantity_picked: 1 }])
    expect(local[0].quantity_picked).toBe(1)
  })
})

describe('JobDetailPage wiring', () => {
  const page = readFileSync(resolve(process.cwd(), 'src/pages/JobDetailPage.vue'), 'utf8')

  it('follows requirement changes live, merging only while an edit is pending or saving', () => {
    expect(page).toMatch(/watch\(\(\) => jobsStore\.requirements, \(\) => \{[\s\S]*?if \(!requirementAutoSaveTimer && !requirementSavesInFlight\) \{\s+syncRequirementRows\(jobId\)\s+return\s+\}\s+mergeScannedProgress\(jobId\)/)
  })

  it('counts a save as in flight until it finishes', () => {
    expect(page).toMatch(/requirementSavesInFlight \+= 1\s+try \{\s+await jobsStore\.persistJobRequirements\([\s\S]*?\} finally \{\s+requirementSavesInFlight -= 1/)
  })
})

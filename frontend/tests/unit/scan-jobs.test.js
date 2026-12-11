import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

import {
  jobDateRange, localIsoDate, orderJobsForScanOut, readScanContext, restorableScanContext, writeScanContext,
} from '../../src/utils/scan-jobs'

const read = file => readFileSync(resolve(process.cwd(), file), 'utf8')

function memoryStorage() {
  const data = new Map()
  return {
    getItem: key => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
    removeItem: key => data.delete(key),
  }
}

describe('scan-out job list', () => {
  const today = '2026-12-11'
  const jobs = [
    { id: 1, job_code: 'PAST', start_date: '2026-11-01', end_date: '2026-11-03', status: 'in_progress' },
    { id: 2, job_code: 'LATER', start_date: '2027-01-10', end_date: '2027-01-12', status: 'confirmed' },
    { id: 3, job_code: 'SOON', start_date: '2026-12-13', end_date: '2026-12-14', status: 'confirmed' },
    { id: 4, job_code: 'NOW-LONG', start_date: '2026-12-01', end_date: '2026-12-20', status: 'in_progress' },
    { id: 5, job_code: 'NOW-SHORT', start_date: '2026-12-11', end_date: '2026-12-11', status: 'confirmed' },
    { id: 6, job_code: 'UNDATED', status: 'draft' },
    { id: 7, job_code: 'DONE', start_date: '2026-12-11', end_date: '2026-12-11', status: 'completed' },
    { id: 8, job_code: 'OLDER', start_date: '2026-10-01', end_date: '2026-10-02', status: 'confirmed' },
  ]

  it('puts running jobs first, then the next to start, undated, and past; leaves closed jobs out', () => {
    expect(orderJobsForScanOut(jobs, today).map(job => job.job_code))
      .toEqual(['NOW-SHORT', 'NOW-LONG', 'SOON', 'LATER', 'UNDATED', 'PAST', 'OLDER'])
  })

  it('formats the date range', () => {
    expect(jobDateRange(jobs[0])).toBe('2026-11-01 – 2026-11-03')
    expect(jobDateRange(jobs[4])).toBe('2026-12-11')
    expect(jobDateRange(jobs[5])).toBe('')
  })

  it('uses the local date', () => {
    expect(localIsoDate(new Date(2026, 0, 5, 23, 30))).toBe('2026-01-05')
  })
})

describe('remembered scan context', () => {
  const jobs = [
    { id: 1, job_code: 'OPEN', status: 'in_progress' },
    { id: 2, job_code: 'CLOSED', status: 'completed' },
  ]

  it('round-trips through storage and ignores junk', () => {
    const storage = memoryStorage()
    writeScanContext({ action: 'job_out', jobId: 1 }, storage)
    expect(readScanContext(storage)).toEqual({ action: 'job_out', jobId: 1 })
    storage.setItem('sw_scan_context', '{not json')
    expect(readScanContext(storage)).toBeNull()
    writeScanContext(null, storage)
    expect(readScanContext(storage)).toBeNull()
  })

  it('restores the action and an open job', () => {
    expect(restorableScanContext({ action: 'job_out', jobId: 1 }, jobs)).toEqual({ action: 'job_out', job: jobs[0] })
    expect(restorableScanContext({ action: 'move', jobId: 1 }, jobs)).toEqual({ action: 'move', job: null })
  })

  it('drops a job that is gone, or closed when scanning out, and unknown actions', () => {
    expect(restorableScanContext({ action: 'job_in', jobId: 9 }, jobs)).toEqual({ action: 'job_in', job: null })
    expect(restorableScanContext({ action: 'job_out', jobId: 2 }, jobs)).toEqual({ action: 'job_out', job: null })
    expect(restorableScanContext({ action: 'job_in', jobId: 2 }, jobs)).toEqual({ action: 'job_in', job: jobs[1] })
    expect(restorableScanContext({ action: 'something_else' }, jobs)).toBeNull()
  })
})

describe('wiring', () => {
  it('Scan restores the context unless a link or packing session chose it, and saves it after', () => {
    const page = read('src/pages/ScanPage.vue')
    expect(page).toMatch(/await applyRouteContext\(\)\s+if \(!linkChoseContext && !packingLink\.value\) restoreScanContext\(\)\s+scanContextRestored = true/)
    expect(page).toMatch(/watch\(\[scanAction, activeJobId\], \(\[action, jobId\]\) => \{\s+if \(!scanContextRestored\) return\s+writeScanContext/)
    expect(page).toMatch(/const openJobSelectOptions = computed\(\(\) => orderJobsForScanOut\(jobsStore\.jobs\)/)
  })

  it('the job page offers Mark completed only when in progress with nothing out', () => {
    const page = read('src/pages/JobDetailPage.vue')
    expect(page).toMatch(/form\.value\.status !== 'in_progress'\) return false\s+if \(unitsOutOnJob\(jobsStore\.requirements, job\.id\) > 0\) return false/)
    expect(page).toMatch(/:label="t\('jobs\.markCompleted'\)" @click="onStatusPicked\('completed'\)"/)
  })

  it('both device dialogs link a device out on a job to Device In on Scan', () => {
    for (const file of ['src/components/DeviceDialog.vue', 'src/components/DeviceInfoDialog.vue']) {
      const source = read(file)
      expect(source).toMatch(/buildScanJobLink\('job_in', \{ id: props\.device\?\.current_job_id, job_code: props\.device\?\.current_job_code \}\)/)
      expect(source).toMatch(/:label="t\('scan\.deviceIn'\)"\s+:to="scanInLink"|:label="t\('scan\.deviceIn'\)" :to="scanInLink"/)
    }
  })

  it('Inventory bulk deletes use translated text', () => {
    const page = read('src/pages/InventoryPage.vue')
    expect(page).not.toMatch(/'Delete Devices'|'Delete Products'|'Bulk (device|product) delete failed'/)
  })
})

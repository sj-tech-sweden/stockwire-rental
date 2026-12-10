import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const page = readFileSync(resolve(process.cwd(), 'src/pages/ScanPage.vue'), 'utf8')

function body(name) {
  const start = page.indexOf(`async function ${name}(`)
  expect(start, `${name} exists`).toBeGreaterThan(-1)
  const next = page.indexOf('\nfunction ', start + 1)
  const nextAsync = page.indexOf('\nasync function ', start + 1)
  const end = Math.min(...[next, nextAsync].filter(index => index > -1))
  return page.slice(start, end)
}

// Scans through a linked packing session used to leave the device list, job
// progress and the manual device selection stale until the page was reloaded.
describe('ScanPage packing scans', () => {
  it('re-reads devices, checked-out rows and job progress after a packing scan', () => {
    const refresh = body('refreshAfterPackingScan')
    expect(refresh).toContain('Promise.allSettled')
    // Only the packed devices and the job's progress, not the whole inventory.
    for (const call of ['store.refreshDevicesAndProducts(deviceIds)', 'store.fetchCheckedOutDevices(', 'store.fetchNewAuditLogs(', 'refreshJobsQuietly(']) {
      expect(refresh).toContain(call)
    }
    const submit = body('submitThroughPacking')
    // In the background, so the next scan doesn't wait.
    expect(submit).toMatch(/if \(!outcome\.queued\) void refreshAfterPackingScan\(/)
  })

  it('clears the previous result first so a repeated message still gives feedback', () => {
    const submit = body('submitThroughPacking')
    const cleared = submit.indexOf("scanResultMessage.value = ''")
    expect(cleared).toBeGreaterThan(-1)
    expect(cleared).toBeLessThan(submit.indexOf('packing.submitScan('))
  })

  it('clears the manual device selection and blocks double taps while packing', () => {
    const manual = body('scanSelectedWorkflowDevice')
    const packingBranch = manual.slice(manual.indexOf('isPackingJobOut()'), manual.indexOf('const jobCode'))
    expect(packingBranch).toContain('workflowActionLoadingProductId.value = row.product_id')
    expect(packingBranch).toContain('updateWorkflowDeviceSelection(row.product_id, null)')
    expect(packingBranch).toContain('workflowActionLoadingProductId.value = null')
  })
})

// Suggested cases used to appear only as a badge on each product row.
describe('ScanPage suggested cases', () => {
  it('lists suggested physical cases with a scan-out action during job out', () => {
    expect(page).toContain('v-for="item in workflowCaseSuggestions"')
    expect(page).toContain('@click="scanOutSuggestedCase(item)"')
    const start = page.indexOf('const workflowCaseSuggestions = computed(')
    const list = page.slice(start, page.indexOf('async function scanOutSuggestedCase', start))
    expect(list).toContain("scanAction.value !== 'job_out'")
    expect(list).toContain('suggestion.case_asset_tag')
    expect(list).toContain("status === 'available'")
  })

  it('scans the case code through the normal scan path and refreshes suggestions', () => {
    const action = body('scanOutSuggestedCase')
    expect(action).toContain('scanCode.value = item.assetTag')
    expect(action).toContain('await runScanAction()')
    expect(action).toContain('caseSuggestionsStore.fetchSuggestions(')
  })
})

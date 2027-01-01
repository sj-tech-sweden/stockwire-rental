import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it, vi } from 'vitest'

import { confirmDeviceDelete, deviceDeleteImpact } from '../../src/utils/device-delete'
import { isClosedJob, unitsOutOnJob } from '../../src/utils/job-requirements'

const read = file => readFileSync(resolve(process.cwd(), file), 'utf8')

describe('jobs with items out', () => {
  it('counts what is still out on one job only', () => {
    const requirements = [
      { job_id: 1, quantity_picked: 2 },
      { job_id: 1, quantity_picked: '1' },
      { job_id: 1, quantity_picked: 0 },
      { job_id: 2, quantity_picked: 5 },
    ]
    expect(unitsOutOnJob(requirements, 1)).toBe(3)
    expect(unitsOutOnJob(requirements, 3)).toBe(0)
  })

  it('treats cancelled and completed jobs as closed', () => {
    expect(isClosedJob({ status: 'cancelled' })).toBe(true)
    expect(isClosedJob({ status: 'completed' })).toBe(true)
    expect(isClosedJob({ status: 'in_progress' })).toBe(false)
    expect(isClosedJob(null)).toBe(false)
  })
})

describe('deleting a device', () => {
  const t = (key, params) => `${key}${params ? JSON.stringify(params) : ''}`

  it('reports the job a device is out on and how many devices a case holds', () => {
    const devices = [{ id: 2, case_device_id: 1 }, { id: 3, case_device_id: 1 }, { id: 4 }]
    expect(deviceDeleteImpact({ id: 1 }, devices)).toEqual({ outOnJob: null, packedCount: 2 })
    expect(deviceDeleteImpact({ id: 4, current_job_id: 9, current_job_code: 'JOB-9' }, devices).outOnJob).toBe('JOB-9')
  })

  it('refuses a device that is out on a job without asking', async () => {
    const $q = { notify: vi.fn(), dialog: vi.fn() }
    await expect(confirmDeviceDelete($q, t, { id: 4, current_job_id: 9, current_job_code: 'JOB-9' }, [])).resolves.toBe(false)
    expect($q.dialog).not.toHaveBeenCalled()
    expect($q.notify).toHaveBeenCalledWith({ type: 'warning', message: 'inventory.deviceOutOnJob{"code":"JOB-9"}' })
  })

  it('warns that a case will be unpacked and resolves with the answer', async () => {
    let handlers = {}
    const chain = { onOk: fn => { handlers.ok = fn; return chain }, onCancel: fn => { handlers.cancel = fn; return chain }, onDismiss: () => chain }
    const $q = { notify: vi.fn(), dialog: vi.fn(() => chain) }

    const answer = confirmDeviceDelete($q, t, { id: 1, asset_tag: 'CASE-1' }, [{ id: 2, case_device_id: 1 }])
    expect($q.dialog.mock.calls[0][0].componentProps.message).toBe('inventory.deleteDeviceConfirm{"name":"CASE-1"} inventory.caseContentsUnpacked{"count":1}')
    handlers.ok()
    await expect(answer).resolves.toBe(true)
  })
})

describe('wiring', () => {
  it('hides closed jobs from the scan-out job list', () => {
    const page = read('src/pages/ScanPage.vue')
    expect(page).toMatch(/v-model="scanJobId"\s+:options="openJobSelectOptions"\s+data-tour="scan-job-select"/)
    // orderJobsForScanOut leaves closed jobs out (tests/unit/scan-jobs.test.js).
    expect(page).toMatch(/const openJobSelectOptions = computed\(\(\) => orderJobsForScanOut\(jobsStore\.jobs\)/)
  })

  it('blocks deleting a job with items out and asks what happens to them on close', () => {
    expect(read('src/components/JobDeleteDialog.vue')).toMatch(/:disable="unitsOut > 0"/)
    const page = read('src/pages/JobDetailPage.vue')
    expect(page).toMatch(/:model-value="form\.status"[\s\S]{0,400}@update:model-value="onStatusPicked"/)
    expect(page).toMatch(/if \(!closing \|\| !\(unitsOut \|\| prepacked\)\) \{\s+applyStatus\(value\)\s+return\s+\}\s+closeDialog\.value = \{ open: true, status: value \}/)
    expect(page).toMatch(/<JobCloseDialog[\s\S]{0,300}@closed="onJobClosed"/)
  })

  it('links an open job to packing and check-in, and a closed job only to check-in', () => {
    const page = read('src/pages/JobDetailPage.vue')
    const card = link => page.slice(page.lastIndexOf('<q-card v-if', page.indexOf(link)), page.indexOf(link))
    const transport = read('src/components/JobTransportCard.vue')
    expect(page).toContain('<JobTransportCard v-if="currentJob?.id && !isNewJob"')
    expect(transport).toContain(':to="{ path: `/packing/${job.id}`, query: { from: \'job\' } }"')
    expect(transport).toMatch(/<div v-if="canPack"[^>]*>\s*<q-btn[^>]*\/packing\//)
    expect(transport).toContain('const canPack = computed(() => authStore.canScan && !isClosedJob(props.job))')
    expect(card(':to="`/check-in/')).toContain('v-if="authStore.canScan && currentJob?.id && !isNewJob"')
    expect(page.indexOf('`/check-in/')).toBeLessThan(page.indexOf("t('jobs.productRequirements')"))
  })

  it('routes both device dialogs through the shared delete check and locks status while out', () => {
    for (const file of ['src/components/DeviceDialog.vue', 'src/components/DeviceInfoDialog.vue']) {
      expect(read(file)).toMatch(/if \(!\(await confirmDeviceDelete\(\$q, t, props\.device, store\.devices\)\)\) return/)
    }
    expect(read('src/components/DeviceDialog.vue')).toMatch(/v-model="deviceForm\.status"[^\n]*:disable="Boolean\(device\?\.current_job_id\)"/)
  })
})

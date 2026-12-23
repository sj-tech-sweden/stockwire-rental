import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const m = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  queueMutation: vi.fn(async () => {}),
  online: { value: true },
}))

vi.mock('../../src/boot/axios', () => ({
  api: { get: (...a) => m.get(...a), post: (...a) => m.post(...a), put: vi.fn(), delete: vi.fn() },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => m.online.value,
  newChangeId: () => 'change-1',
  changeHeaders: id => ({ 'X-Change-Id': id }),
  queueMutation: (...a) => m.queueMutation(...a),
  listQueuedMutations: vi.fn(async () => []),
  cacheSnapshot: vi.fn(async () => {}),
  readSnapshot: vi.fn(async () => null),
}))

import { useInventoryStore } from '../../src/stores/inventory'
import { createNfcReadQueue } from '../../src/utils/scan-nfc'
import { scanPageSource } from './helpers/scan-page-source'

const SCAN = { scan_code: 'SR-1', action: 'job_out', job_code: 'JOB-1' }

beforeEach(() => {
  setActivePinia(createPinia())
  m.get.mockReset()
  m.post.mockReset()
  m.queueMutation.mockClear()
  m.online.value = true
})

describe('inventory processScan', () => {
  it('returns the saved scan even when the refresh after it fails', async () => {
    m.post.mockResolvedValue({ data: { success: true, message: 'Scanned out to job' } })
    m.get.mockRejectedValue(new Error('Network Error'))
    const store = useInventoryStore()

    const response = await store.processScan(SCAN)

    expect(response).toEqual({ success: true, message: 'Scanned out to job' })
  })

  it('queues the scan when the request gets no answer', async () => {
    m.post.mockRejectedValue(new Error('Network Error'))
    const store = useInventoryStore()

    const response = await store.processScan(SCAN)

    expect(response.queued).toBe(true)
    expect(response.message).toBe('')
    expect(m.queueMutation).toHaveBeenCalledWith({ id: 'change-1', method: 'post', url: '/api/v1/inventory/scan/process', data: SCAN })
    // The server may have saved it: it recognises the scan by the id of the first try.
    expect(m.post.mock.calls[0][2]).toEqual({ headers: { 'X-Change-Id': 'change-1' } })
  })

  it('still surfaces server rejections and never queues a lookup', async () => {
    const store = useInventoryStore()
    m.post.mockRejectedValue({ response: { status: 409, data: { detail: 'SR-1 is out on job JOB-2' } } })
    await expect(store.processScan(SCAN)).rejects.toMatchObject({ response: { status: 409 } })
    m.post.mockRejectedValue(new Error('Network Error'))
    await expect(store.processScan({ scan_code: 'SR-1', action: 'lookup' })).rejects.toThrow('Network Error')
    expect(m.queueMutation).not.toHaveBeenCalled()
  })
})

describe('createNfcReadQueue', () => {
  it('runs reads one at a time instead of dropping a tap during a save', async () => {
    const order = []
    let release
    const run = vi.fn(code => new Promise((done) => {
      order.push(`start ${code}`)
      if (code === 'A') release = () => { order.push('end A'); done() }
      else { order.push(`end ${code}`); done() }
    }))
    let clock = 1000
    const onSerial = createNfcReadQueue(run, { now: () => clock })

    onSerial('A')
    clock += 100
    const last = onSerial('B')
    await Promise.resolve()
    expect(order).toEqual(['start A'])
    release()
    await last
    expect(order).toEqual(['start A', 'end A', 'start B', 'end B'])
  })

  it('ignores the same tag read again within the cooldown', async () => {
    const run = vi.fn(async () => {})
    let clock = 1000
    const onSerial = createNfcReadQueue(run, { now: () => clock, cooldownMs: 1800 })
    await onSerial('A')
    clock += 500
    await onSerial('A')
    clock += 2000
    await onSerial('A')
    expect(run).toHaveBeenCalledTimes(2)
  })
})

const page = scanPageSource()

describe('ScanPage scan reliability', () => {
  it('does not show a saved scan as failed when the job refresh fails', () => {
    // Job progress refreshes in the background, never awaited before the result shows.
    expect(page).not.toMatch(/^\s+await (jobsStore\.fetchAll|refreshJobsQuietly)\(/m)
    expect(page).toMatch(/async function refreshJobsQuietly\(jobIds = null\) \{\s+try \{/)
  })

  it('shows a localized message for scans saved offline', () => {
    expect(page).toContain("if (response?.queued) return t('warehouse.packing.savedOffline')")
  })

  it('aborts the NFC scan when it stops', () => {
    expect(page).toContain('await nfcReader.scan({ signal: controller.signal })')
    expect(page).toMatch(/function stopNfcScan\(\) \{[\s\S]*?nfcAbort\.abort\(\)/)
  })

  it('has no hardcoded inspection badge text and reports presence while following packing', () => {
    expect(page).not.toContain('label="Check"')
    expect(page).toContain('packing.postPresence(sessionId)')
    expect(page).toMatch(/onBeforeUnmount\(\(\) => \{[\s\S]*?stopPackingPresence\(\)/)
  })
})

describe('choosing between devices that share a scanned code', () => {
  const page = readFileSync(resolve(__dirname, '../../src/pages/ScanPage.vue'), 'utf8')

  it('offers the matching devices on a failed scan, both direct and while packing', () => {
    expect(page).toContain('if (!response.success) offerScanCandidates(code, response.candidates)')
    expect(page).toMatch(/result\.result === 'rejected'\) \{\s+scanResultMessage\.value = translateScanMessage\(result\)\s+offerScanCandidates\(code, result\.candidates\)/)
  })

  it('redoes the scan with the chosen device\'s asset tag', () => {
    expect(page).toMatch(/async function chooseScanCandidate\(candidate\) \{\s+ambiguousScan\.value = null\s+scanCode\.value = candidate\.asset_tag\s+await runScanAction\(\)/)
    expect(page).toContain('@click="chooseScanCandidate(candidate)"')
  })
})

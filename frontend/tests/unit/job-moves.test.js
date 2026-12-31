import { createApp, h } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'
import { jobsOverlap, otherJobOf, sourceJobs } from '../../src/utils/job-moves'
import { translateScanMessage } from '../../src/utils/scan-messages'

const state = vi.hoisted(() => ({ online: true, answer: null, asked: [] }))
vi.mock('quasar', async () => ({
  ...(await import('quasar/dist/quasar.client.js')),
  useQuasar: () => ({
    dialog: ({ componentProps }) => {
      state.asked.push(componentProps)
      const chain = {
        onOk: run => { if (state.answer) run(state.answer); return chain },
        onDismiss: run => { run(); return chain },
      }
      return chain
    },
  }),
}))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(async () => ({ data: [] })), post: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', async original => ({ ...(await original()), isOnline: () => state.online }))

const A = { id: 1, job_code: 'JOB-A', start_date: '2027-01-01', end_date: '2027-01-03' }
const B = { id: 2, job_code: 'JOB-B', start_date: '2027-01-03', end_date: '2027-01-05' }
const C = { id: 3, job_code: 'JOB-C', start_date: '2027-01-02', end_date: '2027-01-04' }

describe('job move rules', () => {
  it('calls jobs overlapping only when more than the handover day is shared', () => {
    expect(jobsOverlap(A, B)).toBe(false)
    expect(jobsOverlap(A, C)).toBe(true)
    expect(jobsOverlap(A, { ...B, start_date: null })).toBe(false)
  })

  it('knows the other job of a cached device', () => {
    const devices = [{ asset_tag: 'SR-1', current_job_code: 'JOB-A' }, { asset_tag: 'SR-2' }, { asset_tag: 'SR-3', serial_number: 'X', current_job_code: 'JOB-A' }, { asset_tag: 'SR-4', serial_number: 'X' }]
    expect(otherJobOf(devices, ' sr-1', B, [A, B])).toEqual({ device: 'SR-1', job: 'JOB-A' })
    expect(otherJobOf(devices, 'SR-1', C, [A, C])).toEqual({ device: 'SR-1', job: 'JOB-A', jobs_overlap: true })
    expect(otherJobOf(devices, 'SR-1', A, [A])).toBeNull()
    expect(otherJobOf(devices, 'SR-2', B, [A])).toBeNull()
    expect(otherJobOf(devices, 'X', B, [A])).toBeNull()
  })

  it('offers jobs with gear out, the one that ends closest first', () => {
    const old = { id: 4, job_code: 'JOB-0', end_date: '2026-11-01' }
    const rows = [{ job_id: 1, quantity_picked: 2 }, { job_id: 1, quantity_picked: 1 }, { job_id: 4, quantity_picked: 1 }, { job_id: 3, quantity_picked: 0 }, { job_id: 2, quantity_picked: 5 }]
    expect(sourceJobs([old, C, A, B], rows, B)).toEqual([{ job: A, units: 3 }, { job: old, units: 1 }])
  })

  it('has the same texts in both languages, and says what stayed behind', () => {
    expect(Object.keys(sv.jobMoves)).toEqual(Object.keys(en.jobMoves))
    const { t } = createI18n({ legacy: false, locale: 'en', messages: { en } }).global
    expect(translateScanMessage(t, { message_code: 'case_moved_from_job', message_params: { from_job: 'A', job: 'B', left_broken: 'SR-9', jobs_overlap: true } }))
      .toBe('Moved with its contents from job A to job B. Reported broken, so left on job A: SR-9. Job A is not over when this job starts')
  })
})

describe('useSourceJob', () => {
  let app
  let source
  beforeEach(async () => {
    localStorage.clear()
    Object.assign(state, { online: true, answer: null, asked: [] })
    const pinia = createPinia()
    setActivePinia(pinia)
    const { useJobsStore } = await import('../../src/stores/jobs')
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const { useSourceJob } = await import('../../src/composables/useSourceJob')
    useJobsStore().jobs = [A, B]
    useInventoryStore().devices = [{ id: 7, asset_tag: 'SR-1', current_job_code: 'JOB-A' }]
    app = createApp({ setup() { source = useSourceJob(2); return () => h('div') } })
    app.use(pinia).use(createI18n({ legacy: false, locale: 'en', messages: { en } })).mount(document.createElement('div'))
  })
  afterEach(() => app.unmount())

  const refusal = { message_code: 'device_out_on_job', message_params: { device: 'SR-1', job: 'JOB-A' } }

  it('asks when the scan is refused, and sends it again with the job', async () => {
    state.answer = 'once'
    const submit = vi.fn(async fields => {
      if (!fields.from_job) throw { response: { data: refusal } }
      return { success: true }
    })
    expect(await source.send('SR-1', submit)).toEqual({ success: true })
    expect(submit.mock.calls).toEqual([[{}], [{ from_job: 'JOB-A' }]])
    expect(source.source.value).toBeNull()
  })

  it('remembers the job for the next scans when asked to', async () => {
    state.answer = 'all'
    // A packing session answers with a rejection instead of an error.
    await source.send('SR-1', async fields => (fields.from_job ? { result: { result: 'packed' } } : { result: refusal }))
    expect(source.source.value).toEqual({ id: 1, code: 'JOB-A' })
    expect(JSON.parse(localStorage.getItem('sw_source_jobs'))).toEqual({ 2: { id: 1, code: 'JOB-A' } })
    const submit = vi.fn(async () => ({ success: true }))
    await source.send('SR-2', submit)
    expect(submit.mock.calls).toEqual([[{ from_job: 'JOB-A' }]])
    expect(state.asked).toHaveLength(1)
  })

  it('keeps the refusal when the answer is no', async () => {
    const submit = vi.fn(async () => { throw { response: { data: refusal } } })
    await expect(source.send('SR-1', submit)).rejects.toEqual({ response: { data: refusal } })
    expect(submit).toHaveBeenCalledTimes(1)
  })

  it('asks before a scan is saved offline', async () => {
    state.online = false
    const submit = vi.fn(async () => ({ queued: true }))
    await expect(source.send('SR-1', submit)).rejects.toMatchObject({ response: { data: { message_code: 'device_out_on_job' } } })
    expect(submit).not.toHaveBeenCalled()
    state.answer = 'once'
    await source.send('SR-1', submit)
    expect(submit.mock.calls).toEqual([[{ from_job: 'JOB-A' }]])
  })
})

import { computed, unref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { isOnline } from '../services/offline/orbitSync'
import { useInventoryStore } from '../stores/inventory'
import { useJobsStore } from '../stores/jobs'
import { usePackingStore } from '../stores/packing'
import { ask } from '../utils/ask'
import { jobsOverlap, otherJobOf, outOnOtherJob } from '../utils/job-moves'

/**
 * Gear that goes straight from another job to the job of a page, without coming home first.
 *
 * `source` is the job chosen on this device to take gear from. `send(code, submit)` sends a scan out
 * with it: `submit(fields)` does the request. When what is scanned is out on another job, it asks
 * whether to move it, and sends the scan again with that job.
 */
export function useSourceJob(jobId) {
  const $q = useQuasar()
  const { t } = useI18n()
  const inventory = useInventoryStore()
  const jobs = useJobsStore()
  const packing = usePackingStore()

  const id = computed(() => Number(unref(jobId)) || null)
  const source = computed(() => packing.sourceJobs[id.value] || null)
  const job = computed(() => jobs.jobs.find(item => item.id === id.value) || null)

  function fields() {
    return source.value ? { from_job: source.value.code } : {}
  }

  function choose(value) {
    if (id.value) packing.setSourceJob(id.value, value ? { id: value.id, code: value.job_code } : null)
  }

  // Resolves with the fields for the scan, or null when the gear should stay where it is.
  function askMove({ device, job: code, jobs_overlap: overlap }) {
    const text = [t('jobMoves.moveQuestion', { device, from: code, to: job.value?.job_code || '' })]
    if (overlap) text.push(t('jobMoves.overlap', { job: code }))
    return new Promise(resolve => {
      ask($q, t, {
        title: t('scan.deviceOutOnOtherJob', { device, job: code }),
        message: text.join(' '),
        options: [
          { label: t('jobMoves.moveOnce'), value: 'once' },
          { label: t('jobMoves.moveAll', { job: code }), value: 'all' },
        ],
        initial: 'once',
        okLabel: t('jobMoves.moveHere'),
      }).onOk(answer => {
        const from = jobs.jobs.find(item => item.job_code === code)
        if (answer === 'all') choose(from || { id: null, job_code: code })
        resolve({ from_job: code })
      }).onDismiss(() => resolve(null))
    })
  }

  async function send(code, submit) {
    let own = fields()
    if (!isOnline()) {
      // The server can't say it now, and would refuse the scan later.
      const conflict = otherJobOf(inventory.devices, code, job.value, jobs.jobs)
      if (conflict && conflict.job !== own.from_job) {
        own = await askMove(conflict)
        if (!own) throw outOnOtherJob(conflict)
      }
      return submit(own)
    }
    let answer
    let conflict
    try {
      answer = await submit(own)
      conflict = otherJobIn(answer?.result ?? answer)
    } catch (error) {
      conflict = otherJobIn(error?.response?.data)
      if (!conflict) throw error
      own = await askMove(conflict)
      if (!own) throw error
      return submit(own)
    }
    if (!conflict) return answer
    own = await askMove(conflict)
    return own ? submit(own) : answer
  }

  const overlaps = computed(() => jobsOverlap(jobs.jobs.find(item => item.job_code === source.value?.code), job.value))

  return { source, overlaps, fields, choose, send }
}

function otherJobIn(answer) {
  return answer?.message_code === 'device_out_on_job' ? answer.message_params : null
}

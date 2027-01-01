// Gear that goes straight from one job to the next. The rules are in
// backend/app/domain/jobs/job_moves.py; these cover what the app must know itself.
import { resolveDeviceScanCode } from './scan-workflow'

// Whether the next job starts before the first one ends. The day they share is for moving the gear.
export function jobsOverlap(source, job) {
  if (!source?.start_date || !source?.end_date || !job?.start_date || !job?.end_date) return false
  return source.end_date > job.start_date && source.start_date <= job.end_date
}

// The other job that a scanned device is out on, as far as this phone knows. Used without a connection.
export function otherJobOf(devices, code, job, jobs = []) {
  const wanted = String(code || '').trim().toLowerCase()
  if (!wanted || !job) return null
  const matches = (devices || []).filter(device => (
    [device.asset_tag, device.barcode, device.qr_code, device.rfid, device.serial_number]
      .some(value => String(value || '').trim().toLowerCase() === wanted)
  ))
  // A serial number can belong to several devices. The server asks which one it is.
  if (matches.length !== 1) return null
  const [device] = matches
  if (!device.current_job_code || device.current_job_code === job.job_code) return null
  const source = jobs.find(item => item.job_code === device.current_job_code)
  return {
    device: resolveDeviceScanCode(device),
    job: device.current_job_code,
    ...(jobsOverlap(source, job) ? { jobs_overlap: true } : {}),
  }
}

// The error the server would give.
export function outOnOtherJob(params) {
  return Object.assign(new Error('device_out_on_job'), {
    response: { status: 409, data: { message_code: 'device_out_on_job', message_params: params } },
  })
}

// Jobs with gear out that can go on to `job`: first the ones that end closest to when it starts.
export function sourceJobs(jobs, requirements, job) {
  const out = new Map()
  for (const row of requirements || []) {
    const units = Number(row.quantity_picked || 0)
    if (units > 0) out.set(row.job_id, (out.get(row.job_id) || 0) + units)
  }
  const start = Date.parse(job?.start_date || '')
  const distance = item => {
    const days = Math.abs(Date.parse(item.end_date || item.start_date || '') - start)
    return Number.isNaN(days) ? Infinity : days
  }
  return (jobs || [])
    .filter(item => out.has(item.id) && item.id !== job?.id)
    .map(item => ({ job: item, units: out.get(item.id), distance: distance(item) }))
    .sort((a, b) => (a.distance === b.distance ? 0 : a.distance - b.distance) || a.job.job_code.localeCompare(b.job.job_code))
    .map(({ job: item, units }) => ({ job: item, units }))
}

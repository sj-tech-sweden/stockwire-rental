import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot } from '../services/offline/orbitSync'

const RETURNS = '/api/v1/returns'

// Return check-in: a job's expected-against-returned view, the exceptions noted
// on it (missing, damaged, consumed, returned to the partner), closing a job
// with gear still out, and the follow-up list of what is still to come back.
export const useReturnsStore = defineStore('returns', () => {
  const checkIns = ref({})
  const followUps = ref([])
  const followUpsSource = ref('none')

  function checkInKey(jobId) {
    return `returns.checkIn.${jobId}`
  }

  async function fetchCheckIn(jobId) {
    try {
      const { data } = await api.get(`${RETURNS}/jobs/${jobId}`)
      checkIns.value = { ...checkIns.value, [jobId]: data }
      await cacheSnapshot(checkInKey(jobId), data)
      return data
    } catch (error) {
      const cached = await readSnapshot(checkInKey(jobId))
      if (!cached) throw error
      checkIns.value = { ...checkIns.value, [jobId]: cached }
      return cached
    }
  }

  // Offline the exception is queued and replayed in order; the view shows it
  // once the server has it.
  async function recordException(jobId, payload) {
    if (!isOnline()) {
      await queueMutation({
        method: 'post',
        url: `${RETURNS}/jobs/${jobId}/exceptions`,
        data: payload,
        conflictPolicy: 'guarded',
        ordered: true,
      })
      return { queued: true, view: checkIns.value[jobId] || null }
    }
    const { data } = await api.post(`${RETURNS}/jobs/${jobId}/exceptions`, payload)
    checkIns.value = { ...checkIns.value, [jobId]: data }
    await cacheSnapshot(checkInKey(jobId), data)
    return { queued: false, view: data }
  }

  async function closeJob(jobId, payload) {
    if (!isOnline()) {
      await queueMutation({
        method: 'post',
        url: `${RETURNS}/jobs/${jobId}/close`,
        data: payload,
        conflictPolicy: 'guarded',
        ordered: true,
      })
      return { queued: true, job: null }
    }
    const { data } = await api.post(`${RETURNS}/jobs/${jobId}/close`, payload)
    return { queued: false, job: data }
  }

  async function fetchFollowUps() {
    try {
      const { data } = await api.get(`${RETURNS}/follow-ups`)
      followUps.value = data
      followUpsSource.value = 'live'
      await cacheSnapshot('returns.followUps', data)
    } catch (error) {
      const cached = await readSnapshot('returns.followUps')
      if (!Array.isArray(cached)) throw error
      followUps.value = cached
      followUpsSource.value = 'snapshot'
    }
    return followUps.value
  }

  async function writeOff(exceptionId) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: `${RETURNS}/follow-ups/${exceptionId}/write-off`, conflictPolicy: 'guarded' })
      followUps.value = followUps.value.filter(row => row.id !== exceptionId)
      await cacheSnapshot('returns.followUps', followUps.value)
      return { queued: true }
    }
    await api.post(`${RETURNS}/follow-ups/${exceptionId}/write-off`)
    followUps.value = followUps.value.filter(row => row.id !== exceptionId)
    await cacheSnapshot('returns.followUps', followUps.value)
    return { queued: false }
  }

  // Missing counted units turned up (a missing device is found by scanning it in).
  async function markFound(exceptionId, quantity) {
    const url = `${RETURNS}/follow-ups/${exceptionId}/found`
    if (!isOnline()) {
      await queueMutation({ method: 'post', url, data: { quantity }, conflictPolicy: 'guarded' })
      return { queued: true }
    }
    const { data } = await api.post(url, { quantity })
    followUps.value = data.resolved_at
      ? followUps.value.filter(row => row.id !== exceptionId)
      : followUps.value.map(row => (row.id === exceptionId ? data : row))
    await cacheSnapshot('returns.followUps', followUps.value)
    return { queued: false }
  }

  // Bill the customer for a missing or damaged item (a pending charge-back on the job).
  // Without an amount the server uses the product's replace cost.
  async function chargeBack(exceptionId, amount = null) {
    const url = `${RETURNS}/exceptions/${exceptionId}/charge-back`
    const data = amount ? { amount: String(amount) } : {}
    if (!isOnline()) {
      await queueMutation({ method: 'post', url, data, conflictPolicy: 'guarded' })
      return { queued: true, row: null }
    }
    const { data: row } = await api.post(url, data)
    followUps.value = followUps.value.map(item => (item.id === row.id ? row : item))
    for (const [jobId, view] of Object.entries(checkIns.value)) {
      if (!view?.exceptions?.some(item => item.id === row.id)) continue
      checkIns.value = {
        ...checkIns.value,
        [jobId]: { ...view, exceptions: view.exceptions.map(item => (item.id === row.id ? row : item)) },
      }
    }
    return { queued: false, row }
  }

  const settings = ref({ follow_up_days: 7 })

  async function fetchSettings() {
    try {
      const { data } = await api.get(`${RETURNS}/settings`)
      settings.value = data
      await cacheSnapshot('returns.settings', data)
    } catch (error) {
      const cached = await readSnapshot('returns.settings')
      if (!cached) throw error
      settings.value = cached
    }
    return settings.value
  }

  async function saveSettings(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `${RETURNS}/settings`, data: payload, conflictPolicy: 'lww' })
      settings.value = { ...settings.value, ...payload }
      await cacheSnapshot('returns.settings', settings.value)
      return { queued: true }
    }
    const { data } = await api.put(`${RETURNS}/settings`, payload)
    settings.value = data
    await cacheSnapshot('returns.settings', data)
    return { queued: false }
  }

  async function releaseQuarantine(deviceId, payload) {
    if (!isOnline()) {
      await queueMutation({
        method: 'post',
        url: `${RETURNS}/devices/${deviceId}/release-quarantine`,
        data: payload,
        conflictPolicy: 'guarded',
      })
      return { queued: true }
    }
    await api.post(`${RETURNS}/devices/${deviceId}/release-quarantine`, payload)
    return { queued: false }
  }

  return {
    checkIns,
    followUps,
    followUpsSource,
    fetchCheckIn,
    recordException,
    closeJob,
    fetchFollowUps,
    writeOff,
    markFound,
    chargeBack,
    settings,
    fetchSettings,
    saveSettings,
    releaseQuarantine,
  }
})

import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import {
  offlineBulkRequirementRows,
  removedRequirements,
  requirementsForBulkSave,
  toJobRequirementPayload,
} from '../utils/job-requirements'
import {
  cacheSnapshot,
  isOnline,
  queueMutation,
  readSnapshot,
  realId,
} from '../services/offline/orbitSync'
import { withAutoSaveMeta } from '../services/autosave/meta'
import { fetchAllPages } from '../utils/fetch-all-pages'
import { mergeById } from '../utils/merge-by-id'

export const JOB_STATUSES = [
  { label: 'Draft',       value: 'draft',       color: 'grey' },
  { label: 'Confirmed',   value: 'confirmed',   color: 'info' },
  { label: 'In Progress', value: 'in_progress',  color: 'warning' },
  { label: 'Completed',   value: 'completed',   color: 'positive' },
  { label: 'Cancelled',   value: 'cancelled',   color: 'negative' },
]

export const useJobsStore = defineStore('jobs', () => {
  const jobs = ref([])
  const requirements = ref([])
  const loading = ref(false)
  const fetchSource = ref('none')

  // True once jobs/requirements hold real data, from a live fetchAll or the
  // cached snapshot. Before that they are the empty initial arrays.
  let hydrated = false

  async function persistSnapshot() {
    await ensureHydrated()
    await cacheSnapshot('jobs.fetchAll', {
      jobs: jobs.value,
      requirements: requirements.value,
    })
  }

  async function restoreSnapshot() {
    const cached = await readSnapshot('jobs.fetchAll')
    if (!cached || typeof cached !== 'object') {
      return false
    }
    jobs.value = Array.isArray(cached.jobs) ? cached.jobs : []
    requirements.value = Array.isArray(cached.requirements) ? cached.requirements : []
    hydrated = true
    return true
  }

  // A change made before the jobs list was loaded this session (e.g. offline
  // from a job page) must be applied on top of the cached list. Otherwise the
  // snapshot is saved with only that one row and every other cached job is
  // lost. Rows already in memory win over cached copies.
  async function ensureHydrated() {
    if (hydrated) return
    const cached = await readSnapshot('jobs.fetchAll')
    // A live fetchAll may have finished while the snapshot was being read.
    if (hydrated) return
    hydrated = true
    if (!cached || typeof cached !== 'object') return
    jobs.value = mergeById(cached.jobs, jobs.value)
    requirements.value = mergeById(cached.requirements, requirements.value)
  }

  // Reload one job's requirements (scan progress) without fetching every job
  // and every requirement in the system.
  // Bring one job up to date after a realtime change; a 404 means it was deleted.
  async function refreshJob(jobId) {
    const id = Number(jobId)
    if (!id) return
    await ensureHydrated()
    let fresh = null
    try {
      ({ data: fresh } = await api.get(`/api/v1/jobs/${id}`))
    } catch (error) {
      if (error?.response?.status !== 404) throw error
    }
    if (fresh) {
      const exists = jobs.value.some(job => job.id === id)
      jobs.value = exists ? jobs.value.map(job => (job.id === id ? fresh : job)) : [...jobs.value, fresh]
    } else {
      jobs.value = jobs.value.filter(job => job.id !== id)
      requirements.value = requirements.value.filter(row => row.job_id !== id)
    }
    try {
      await persistSnapshot()
    } catch {
      // A failed cache write must not undo the refresh.
    }
  }

  async function fetchRequirementsForJob(jobId) {
    const id = Number(jobId)
    if (!id) return
    await ensureHydrated()
    const { data } = await api.get('/api/v1/jobs/requirements', { params: { job_id: id } })
    const fresh = Array.isArray(data) ? data : []
    requirements.value = [...requirements.value.filter(row => row.job_id !== id), ...fresh]
    try {
      await persistSnapshot()
    } catch {
      // A failed cache write must not undo the refresh.
    }
  }

  async function fetchAll() {
    loading.value = true
    try {
      let allJobs
      let reqRes
      try {
        [allJobs, reqRes] = await Promise.all([
          fetchAllPages('/api/v1/jobs'),
          api.get('/api/v1/jobs/requirements')
        ])
      } catch (error) {
        // Keep what is already loaded: it is at least as fresh as the snapshot.
        if (hydrated) {
          fetchSource.value = 'snapshot'
          return
        }
        const restored = await restoreSnapshot()
        if (restored) {
          fetchSource.value = 'snapshot'
          return
        }
        if (!isOnline()) {
          // Offline with no cached snapshot: keep current in-memory state and skip
          return
        }
        throw error
      }
      jobs.value = allJobs
      requirements.value = reqRes.data
      hydrated = true
      fetchSource.value = 'live'
      try {
        await persistSnapshot()
      } catch {
        // A failed cache write must not replace the live data just loaded.
      }
    } finally {
      loading.value = false
    }
  }

  async function createJob(payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      const tempId = -Date.now()
      const optimistic = { id: tempId, ...payload, _offline_queued: true }
      jobs.value = [...jobs.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/jobs', data: payload, headers: config.headers, clientTempId: optimistic.id })
      await persistSnapshot()
      return optimistic
    }
    const { data } = await api.post('/api/v1/jobs', payload, config)
    jobs.value = [...jobs.value, data]
    await persistSnapshot()
    return data
  }

  async function generateJobCode(prefix = 'JOB-') {
    const { data } = await api.get('/api/v1/jobs/generate-code', { params: { prefix } })
    return data?.job_code || ''
  }

  async function updateJob(id, payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      jobs.value = jobs.value.map(j => j.id === id ? { ...j, ...payload, _offline_queued: true } : j)
      await queueMutation({ method: 'put', url: `/api/v1/jobs/${id}`, data: payload, headers: config.headers })
      await persistSnapshot()
      return jobs.value.find(j => j.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/jobs/${id}`, payload, config)
    jobs.value = jobs.value.map(j => j.id === id ? data : j)
    await persistSnapshot()
    return data
  }

  async function deleteJob(id) {
    await ensureHydrated()
    if (!isOnline()) {
      jobs.value = jobs.value.filter(j => j.id !== id)
      await queueMutation({ method: 'delete', url: `/api/v1/jobs/${id}` })
      await persistSnapshot()
      return
    }
    await api.delete(`/api/v1/jobs/${id}`)
    jobs.value = jobs.value.filter(j => j.id !== id)
    await persistSnapshot()
  }

  async function createEventoryRentals(jobId, instanceId) {
    const { data } = await api.post(`/api/v1/jobs/${jobId}/create-eventory-rentals`, {
      instance_id: instanceId,
    })
    const idx = jobs.value.findIndex(j => j.id === jobId)
    if (idx !== -1) {
      jobs.value[idx] = data
    }
    return data
  }

  async function updateEventoryRentals(jobId, instanceId) {
    const { data } = await api.post(`/api/v1/jobs/${jobId}/update-eventory-rentals`, {
      instance_id: instanceId,
    })
    const idx = jobs.value.findIndex(j => j.id === jobId)
    if (idx !== -1) {
      jobs.value[idx] = data
    }
    return data
  }

  async function createRequirement(payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      const tempId = -Date.now()
      const optimistic = { id: tempId, ...payload, _offline_queued: true }
      requirements.value = [...requirements.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/jobs/requirements', data: payload, headers: config.headers, clientTempId: optimistic.id })
      await persistSnapshot()
      return optimistic
    }
    const { data } = await api.post('/api/v1/jobs/requirements', payload, config)
    requirements.value = [...requirements.value, data]
    await persistSnapshot()
    return data
  }

  async function updateRequirement(id, payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      requirements.value = requirements.value.map(r => (r.id === id ? { ...r, ...payload, _offline_queued: true } : r))
      await queueMutation({ method: 'put', url: `/api/v1/jobs/requirements/${id}`, data: payload, headers: config.headers })
      await persistSnapshot()
      return requirements.value.find(r => r.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/jobs/requirements/${id}`, payload, config)
    requirements.value = requirements.value.map(r => (r.id === id ? data : r))
    await persistSnapshot()
    return data
  }

  async function deleteRequirement(id, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      requirements.value = requirements.value.filter(r => r.id !== id)
      await queueMutation({ method: 'delete', url: `/api/v1/jobs/requirements/${id}`, headers: config.headers })
      await persistSnapshot()
      return
    }
    await api.delete(`/api/v1/jobs/requirements/${id}`, config)
    requirements.value = requirements.value.filter(r => r.id !== id)
    await persistSnapshot()
  }

  async function bulkUpsertRequirements(jobId, items) {
    await ensureHydrated()
    // A job made offline that is still in the queue: its lines wait behind it.
    if (!isOnline() || realId(jobId) < 0) {
      const offlineRows = offlineBulkRequirementRows(requirements.value, items, jobId)
      requirements.value = [
        ...requirements.value.filter(r => r.job_id !== jobId),
        ...offlineRows,
      ]
      await queueMutation({ method: 'put', url: `/api/v1/jobs/${jobId}/requirements/bulk`, data: { items } })
      await persistSnapshot()
      return offlineRows
    }
    const { data } = await api.put(`/api/v1/jobs/${jobId}/requirements/bulk`, { items })
    requirements.value = [
      ...requirements.value.filter(r => r.job_id !== jobId),
      ...data,
    ]
    await persistSnapshot()
    return data
  }

  // The bulk endpoint replaces every requirement on the job, so a direct save
  // from a dialog must include rows the dialog does not know about (e.g. ones
  // pushed by an integration) or they would be deleted. `knownIds` are the
  // requirement ids the editor loaded; any of those missing from `rows` were
  // removed by the user and must stay removed (issue #941).
  async function persistJobRequirements(jobId, rows = [], { knownIds = [] } = {}) {
    await ensureHydrated()
    // The bulk endpoint never deletes integration-owned (external) rows, so a
    // user's explicit removal of one is sent as its own DELETE.
    const removedExternal = removedRequirements(rows, requirements.value, jobId, toJobRequirementPayload, knownIds)
      .filter(req => req.source === 'external' && Number(req.id) > 0)
    const saved = await bulkUpsertRequirements(
      jobId,
      requirementsForBulkSave(rows, requirements.value, jobId, toJobRequirementPayload, knownIds),
    )
    for (const req of removedExternal) {
      await deleteRequirement(req.id)
    }
    if (!removedExternal.length) return saved
    const removedIds = new Set(removedExternal.map(req => req.id))
    return (saved || []).filter(req => !removedIds.has(req.id))
  }

  async function syncJobToProductionPlanner(jobId) {
    loading.value = true
    try {
      const { data } = await api.post(`/api/v1/jobs/${jobId}/sync-productionplanner`)
      await ensureHydrated()
      const job = jobs.value.find(j => j.id === jobId)
      if (job && data.success && data.productionplanner_project_id) {
        job.productionplanner_project_id = data.productionplanner_project_id
        await persistSnapshot()
      }
      return data
    } finally {
      loading.value = false
    }
  }

  async function getJobProductionPlannerInfo(jobId) {
    const { data } = await api.get(`/api/v1/jobs/${jobId}/productionplanner`)
    return data
  }

  function getProductionPlannerUrl(productionPlannerProjectId) {
    return `https://app.productionplanner.io/projects/${productionPlannerProjectId}`
  }

  return {
    jobs,
    requirements,
    fetchSource,
    loading,
    fetchAll,
    fetchRequirementsForJob,
    refreshJob,
    createJob,
    generateJobCode,
    updateJob,
    deleteJob,
    createEventoryRentals,
    updateEventoryRentals,
    createRequirement,
    updateRequirement,
    deleteRequirement,
    bulkUpsertRequirements,
    persistJobRequirements,
    syncJobToProductionPlanner,
    getJobProductionPlannerInfo,
    getProductionPlannerUrl,
  }
})

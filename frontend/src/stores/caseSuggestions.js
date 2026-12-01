import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import {
  cacheSnapshot,
  isOnline,
  queueMutation,
  readSnapshot,
} from '../services/offline/orbitSync'

const CACHE_KEY = 'caseSuggestions.fetchAll'

// In-flight suggestion fetches keyed by job id, so several components (e.g. one
// chip per table row) noticing a stale snapshot at the same time share a single
// request instead of firing one each.
const suggestionsInFlight = new Map()

export const useCaseSuggestionsStore = defineStore('caseSuggestions', () => {
  const settings = ref({ dateBuffers: { pre_days: 1, post_days: 1 }, rules: [] })
  const suggestionsByJob = ref({})
  const excessByJob = ref({})
  const loading = ref(false)
  const saving = ref(false)
  const error = ref(null)

  async function persistSnapshot() {
    await cacheSnapshot(CACHE_KEY, {
      settings: settings.value,
      suggestionsByJob: suggestionsByJob.value,
      excessByJob: excessByJob.value,
    })
  }

  async function restoreSnapshot() {
    const cached = await readSnapshot(CACHE_KEY)
    if (!cached || typeof cached !== 'object') return false
    settings.value = cached.settings || settings.value
    suggestionsByJob.value = cached.suggestionsByJob || {}
    excessByJob.value = cached.excessByJob || {}
    return true
  }

  async function fetchSettings() {
    try {
      const { data } = await api.get('/api/v1/cases/settings')
      settings.value = data
      await persistSnapshot()
      return settings.value
    } catch (err) {
      if (!isOnline()) await restoreSnapshot()
      else error.value = err?.response?.data?.detail || err?.message || 'Failed to load case settings'
      return settings.value
    }
  }

  async function fetchSuggestions(jobId) {
    if (!jobId) return []
    if (suggestionsInFlight.has(jobId)) return suggestionsInFlight.get(jobId)
    const request = (async () => {
      try {
        const { data } = await api.get(`/api/v1/cases/jobs/${jobId}/suggestions`)
        suggestionsByJob.value = { ...suggestionsByJob.value, [jobId]: data }
        await persistSnapshot()
        return data
      } catch (err) {
        if (!isOnline()) await restoreSnapshot()
        else error.value = err?.response?.data?.detail || err?.message || 'Failed to load case suggestions'
        return suggestionsByJob.value[jobId] || { suggestions: [], warnings: [] }
      } finally {
        suggestionsInFlight.delete(jobId)
      }
    })()
    suggestionsInFlight.set(jobId, request)
    return request
  }

  async function fetchReclaimable(jobId) {
    if (!jobId) return []
    try {
      const { data } = await api.get(`/api/v1/cases/jobs/${jobId}/reclaimable-excess`)
      excessByJob.value = { ...excessByJob.value, [jobId]: data }
      await persistSnapshot()
      return data
    } catch (err) {
      if (!isOnline()) await restoreSnapshot()
      else error.value = err?.response?.data?.detail || err?.message || 'Failed to load reclaimable excess'
      return excessByJob.value[jobId] || []
    }
  }

  async function refreshJob(jobId) {
    loading.value = true
    try {
      await Promise.all([fetchSettings(), fetchSuggestions(jobId), fetchReclaimable(jobId)])
    } finally {
      loading.value = false
    }
  }

  async function refreshAll() {
    await fetchSettings()
    const ids = [
      ...new Set([
        ...Object.keys(suggestionsByJob.value),
        ...Object.keys(excessByJob.value),
      ]),
    ]
    await Promise.all(ids.flatMap((id) => [fetchSuggestions(Number(id)), fetchReclaimable(Number(id))]))
  }

  async function saveSettings(payload) {
    saving.value = true
    error.value = null
    try {
      if (!isOnline()) {
        await queueMutation({
          method: 'put',
          url: '/api/v1/cases/settings',
          data: payload,
          conflictPolicy: 'guarded',
        })
        settings.value = payload
      } else {
        const { data } = await api.put('/api/v1/cases/settings', payload)
        settings.value = data
      }
      await persistSnapshot()
      return { ok: true }
    } catch (err) {
      error.value = err?.response?.data?.detail || err?.message || 'Failed to save case settings'
      return { ok: false, error: error.value }
    } finally {
      saving.value = false
    }
  }

  return {
    settings,
    suggestionsByJob,
    excessByJob,
    loading,
    saving,
    error,
    fetchSettings,
    fetchSuggestions,
    fetchReclaimable,
    refreshJob,
    refreshAll,
    saveSettings,
    restoreSnapshot,
  }
})

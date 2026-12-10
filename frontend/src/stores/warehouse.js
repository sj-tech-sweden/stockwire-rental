import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import {
  cacheSnapshot,
  isOnline,
  queueMutation,
  readSnapshot,
} from '../services/offline/orbitSync'

const DASHBOARD_CACHE_KEY = 'warehouse.dashboard'
const PREFERENCES_CACHE_KEY = 'warehouse.preferences'
const DASHBOARD_URL = '/api/v1/warehouse/dashboard'
const PREFERENCES_URL = '/api/v1/warehouse/preferences'

export const useWarehouseStore = defineStore('warehouse', () => {
  const dashboard = ref(null)
  const preferences = ref(null)
  const loading = ref(false)
  const fetchSource = ref('none')
  const lastQuery = ref({ today: null, search: '', statuses: [] })

  async function fetchDashboard(query = {}) {
    const next = {
      today: query.today ?? lastQuery.value.today,
      search: query.search ?? lastQuery.value.search ?? '',
      statuses: query.statuses ?? lastQuery.value.statuses ?? [],
    }
    lastQuery.value = next

    const params = { today: next.today }
    if (next.search) params.search = next.search
    if (next.statuses.length) params.status = next.statuses

    loading.value = true
    try {
      let response
      try {
        response = await api.get(DASHBOARD_URL, { params })
      } catch (error) {
        // A failed refresh keeps the dashboard on screen; the snapshot is only
        // a fallback when nothing has been loaded yet.
        if (dashboard.value) {
          fetchSource.value = 'snapshot'
          return
        }
        const cached = await readSnapshot(DASHBOARD_CACHE_KEY)
        if (!cached) throw error
        dashboard.value = cached
        fetchSource.value = 'snapshot'
        return
      }
      dashboard.value = response.data
      fetchSource.value = 'live'
      await cacheQuietly(DASHBOARD_CACHE_KEY, response.data)
    } finally {
      loading.value = false
    }
  }

  async function fetchPreferences() {
    let response
    try {
      response = await api.get(PREFERENCES_URL)
    } catch {
      if (preferences.value) return
      const cached = await readSnapshot(PREFERENCES_CACHE_KEY)
      if (cached) preferences.value = cached
      return
    }
    preferences.value = response.data
    await cacheQuietly(PREFERENCES_CACHE_KEY, response.data)
  }

  // A failed cache write (storage full, private mode) must not hide live data.
  async function cacheQuietly(key, value) {
    try {
      await cacheSnapshot(key, value)
    } catch {
      // Best effort only.
    }
  }

  async function savePreferences(payload) {
    preferences.value = { ...payload, updated_at: preferences.value?.updated_at ?? null }
    await cacheSnapshot(PREFERENCES_CACHE_KEY, preferences.value)

    if (!isOnline()) {
      await queueMutation({ method: 'put', url: PREFERENCES_URL, data: payload, conflictPolicy: 'lww' })
      return
    }

    try {
      const response = await api.put(PREFERENCES_URL, payload)
      preferences.value = response.data
      await cacheSnapshot(PREFERENCES_CACHE_KEY, response.data)
    } catch (error) {
      if (error?.response) throw error
      await queueMutation({ method: 'put', url: PREFERENCES_URL, data: payload, conflictPolicy: 'lww' })
    }
  }

  async function refresh() {
    await Promise.allSettled([fetchDashboard(), fetchPreferences()])
  }

  return {
    dashboard,
    preferences,
    loading,
    fetchSource,
    lastQuery,
    fetchDashboard,
    fetchPreferences,
    savePreferences,
    refresh,
  }
})

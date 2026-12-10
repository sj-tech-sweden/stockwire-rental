import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'

export const useActivityStore = defineStore('activity', () => {
  const logs = ref([])
  const loading = ref(false)
  // What the activity page last asked for, so a realtime refresh reloads the
  // same view, and only when a page has loaded it at all.
  const lastQuery = ref(null)

  async function refreshLoaded() {
    if (!lastQuery.value) return
    await fetchLogs(lastQuery.value.limit, lastQuery.value.entityType)
  }

  async function fetchLogs(limit = 200, entityType = null) {
    lastQuery.value = { limit, entityType }
    loading.value = true
    try {
      const params = { limit }
      if (entityType) params.entity_type = entityType
      const { data } = await api.get('/api/v1/audit/activity', { params })
      logs.value = Array.isArray(data) ? data : []
      return logs.value
    } finally {
      loading.value = false
    }
  }

  return {
    logs,
    loading,
    fetchLogs,
    refreshLoaded,
  }
})

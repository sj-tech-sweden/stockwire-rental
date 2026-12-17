import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import {
  cacheSnapshot,
  isOnline,
  listQueuedMutations,
  queueMutation,
  readSnapshot,
} from '../services/offline/orbitSync'
import { isNewerSnapshot, newScanId, packingClientId, packingScansUrl } from '../utils/packing'

const WAREHOUSE = '/api/v1/warehouse/packing'

export const usePackingStore = defineStore('packing', () => {
  const snapshot = ref(null)
  const activeSessions = ref([])
  const sessionsLoaded = ref(false)
  const pendingScans = ref([])
  const loading = ref(false)
  const fetchSource = ref('none')

  function cacheKey(sessionId) {
    return `packing.session.${sessionId}`
  }

  function applySnapshot(next) {
    if (!isNewerSnapshot(snapshot.value, next)) return false
    snapshot.value = next
    return true
  }

  // mode "pack" scans gear out to the job; "return" checks it back in.
  async function openJob(jobId, mode = 'pack') {
    loading.value = true
    try {
      const response = await api.post(`${WAREHOUSE}/jobs/${jobId}/session`, null, { params: { mode } })
      applySnapshot(response.data)
      await cacheSnapshot(cacheKey(response.data.session.id), response.data)
      fetchSource.value = 'live'
      return response.data
    } finally {
      loading.value = false
    }
  }

  async function loadSnapshot(sessionId) {
    loading.value = true
    try {
      const response = await api.get(`${WAREHOUSE}/sessions/${sessionId}`)
      applySnapshot(response.data)
      await cacheSnapshot(cacheKey(sessionId), response.data)
      fetchSource.value = 'live'
    } catch (error) {
      const cached = await readSnapshot(cacheKey(sessionId))
      if (!cached) throw error
      applySnapshot(cached)
      fetchSource.value = 'snapshot'
    } finally {
      loading.value = false
    }
  }

  async function loadActiveSessions() {
    try {
      const response = await api.get(`${WAREHOUSE}/active`)
      activeSessions.value = response.data
      sessionsLoaded.value = true
    } catch {
      activeSessions.value = []
      sessionsLoaded.value = false
    }
  }

  async function refreshPending(sessionId) {
    try {
      const rows = await listQueuedMutations()
      const url = packingScansUrl(sessionId)
      pendingScans.value = rows.filter(row => row.url === url && !row.rejected)
    } catch {
      pendingScans.value = []
    }
  }

  // Scans are queued as ordered POSTs, so the boot-level flush replays them in
  // the order they were taken and stops at the first failure.
  // `quantity` answers a bulk-product scan that came back "needs_quantity":
  // send it with that scan's `scanId`.
  async function submitScan(sessionId, scanCode, { scanId = null, quantity = null } = {}) {
    const payload = {
      scan_id: scanId || newScanId(),
      scan_code: String(scanCode || '').trim(),
      client_id: packingClientId(),
    }
    if (quantity) payload.quantity = Number(quantity)
    if (!payload.scan_code) return { queued: false, result: null }

    if (!isOnline()) {
      await queueScan(sessionId, payload)
      return { queued: true, result: null }
    }

    try {
      const response = await api.post(packingScansUrl(sessionId), payload)
      applySnapshot(response.data.snapshot)
      return { queued: false, result: response.data }
    } catch (error) {
      if (error?.response) throw error
      await queueScan(sessionId, payload)
      return { queued: true, result: null }
    }
  }

  async function queueScan(sessionId, payload) {
    await queueMutation({
      method: 'post',
      url: packingScansUrl(sessionId),
      data: payload,
      conflictPolicy: 'guarded',
      resourceKey: `packing-scan:${payload.scan_id}`,
      ordered: true,
    })
    await refreshPending(sessionId)
  }

  async function postPresence(sessionId) {
    try {
      await api.post(`${WAREHOUSE}/sessions/${sessionId}/presence`, { client_id: packingClientId() })
    } catch {
      // Presence is advisory; a missed heartbeat only hides the device for a moment.
    }
  }

  async function closeSession(sessionId) {
    const response = await api.post(`${WAREHOUSE}/sessions/${sessionId}/close`)
    applySnapshot(response.data)
    return response.data
  }

  return {
    snapshot,
    activeSessions,
    sessionsLoaded,
    pendingScans,
    loading,
    fetchSource,
    openJob,
    loadSnapshot,
    loadActiveSessions,
    refreshPending,
    submitScan,
    postPresence,
    closeSession,
    applySnapshot,
  }
})

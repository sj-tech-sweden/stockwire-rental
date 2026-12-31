import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

import { api } from '../boot/axios'
import {
  cacheSnapshot,
  changeHeaders,
  isOnline,
  listQueuedMutations,
  newChangeId,
  queueMutation,
  readSnapshot,
  realId,
} from '../services/offline/orbitSync'
import { isNewerSnapshot, newScanId, openCasesKey, packingClientId, packingScansUrl } from '../utils/packing'
import { addQueuedScan, moveInView } from '../utils/job-cases'
import { useModulesStore } from './modules'
import { usePrepackingStore } from './prepacking'

const WAREHOUSE = '/api/v1/warehouse/packing'

function readStoredJson(key) {
  try {
    return JSON.parse(window.localStorage.getItem(key)) || {}
  } catch {
    return {}
  }
}

export const usePackingStore = defineStore('packing', () => {
  const snapshot = ref(null)
  const activeSessions = ref([])
  const sessionsLoaded = ref(false)
  const pendingScans = ref([])
  const loading = ref(false)
  const fetchSource = ref('none')
  // Pick lists by job id. A job is kept fresh while a page follows it.
  const pickLists = ref({})
  const pickFollowers = new Map()
  const LIGHT_COUNT_KEY = 'sw_pick_light_count'
  const LIT_BINS_KEY = 'sw_pick_lit_bins'
  const modulesStore = useModulesStore()
  const prepackingStore = usePrepackingStore()
  const lightCount = ref(Number(window.localStorage.getItem(LIGHT_COUNT_KEY)) || 0)
  // What is in which case, by job id. Kept fresh while a page follows the job.
  const jobCases = ref({})
  const caseFollowers = new Map()
  // The cases this device is packing in, by job and mode (see openCasesKey): [{ code, name }], each
  // inside the one before.
  // Only this device knows: every scan says which case it goes in.
  const OPEN_CASES_KEY = 'sw_open_cases'
  const openCases = ref(readStoredJson(OPEN_CASES_KEY))
  // Bins this device lit, per job. Only these are switched off again.
  const litBins = ref(readStoredJson(LIT_BINS_KEY))
  const lightFollowers = new Map()
  const lastLightKey = new Map()
  const lightChains = new Map()

  function cacheKey(sessionId) {
    return `packing.session.${sessionId}`
  }

  function applySnapshot(next) {
    if (!isNewerSnapshot(snapshot.value, next)) return false
    snapshot.value = next
    return true
  }

  // mode "pack" scans gear out to the job, "prepack" packs it in the warehouse, "load_home" loads it
  // at the venue, and "return" checks it back in.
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

  // Without a connection a session that this device never opened can't be read, but scans can still be
  // saved for it. The server opens it, or finds the one that is open, before it gets them.
  async function openJobOffline(jobId, mode, jobCode = '') {
    const id = -Date.now()
    await queueMutation({
      method: 'post', url: `${WAREHOUSE}/jobs/${jobId}/session`, params: { mode }, conflictPolicy: 'guarded', ordered: true, clientTempId: id,
    })
    snapshot.value = {
      session: { id, job_id: Number(jobId), job_code: jobCode, status: 'active', mode, version: 0 },
      waiting_for_quantity: [], lines: [], units_needed: 0, units_packed: 0, units_prepacked: 0, lines_complete: 0, lines_total: 0,
      suggestions: [], reclaimable: [], presence: [], recent_scans: [],
    }
    fetchSource.value = 'snapshot'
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

  function pickCacheKey(jobId) {
    return `packing.pickList.${jobId}`
  }

  function setPickList(jobId, list) {
    pickLists.value = { ...pickLists.value, [jobId]: list }
  }

  // Online: the server's list, cached for offline use. Offline or failed: the
  // list in memory, or the last cached one. Never an error for the page.
  async function refreshOnePickList(jobId) {
    if (!jobId) return
    if (isOnline()) {
      try {
        const response = await api.get(`${WAREHOUSE}/jobs/${jobId}/pick-list`)
        setPickList(jobId, response.data)
        await cacheSnapshot(pickCacheKey(jobId), response.data)
        if (lightFollowers.has(Number(jobId))) void syncLights(jobId)
        return
      } catch {
        // Fall through to the cached list below.
      }
    }
    if (!pickLists.value[jobId]) {
      const cached = await readSnapshot(pickCacheKey(jobId))
      if (cached) setPickList(jobId, cached)
    }
  }

  async function refreshPickList(jobId = null) {
    const ids = jobId ? [Number(jobId)] : [...pickFollowers.keys()]
    await Promise.all(ids.map(refreshOnePickList))
  }

  // Keep a job's pick list fresh while a page shows it. Returns the release
  // function; the list is refreshed by every packing.updated event for the job.
  function followPickList(jobId) {
    const id = Number(jobId)
    if (!id) return () => {}
    pickFollowers.set(id, (pickFollowers.get(id) || 0) + 1)
    void refreshOnePickList(id)
    let released = false
    return () => {
      if (released) return
      released = true
      const left = (pickFollowers.get(id) || 1) - 1
      if (left > 0) pickFollowers.set(id, left)
      else pickFollowers.delete(id)
    }
  }

  function onPackingUpdated(payload) {
    const id = Number(payload?.job_id)
    if (pickFollowers.has(id)) void refreshOnePickList(id)
  }

  function setOpenCases(key, stack) {
    const next = { ...openCases.value, [key]: stack }
    if (!stack.length) delete next[key]
    openCases.value = next
    window.localStorage.setItem(OPEN_CASES_KEY, JSON.stringify(next))
  }

  function openCase(key, { code, name = '' }) {
    const stack = openCases.value[key] || []
    // Opening one that is open already goes back to it.
    const index = stack.findIndex(item => item.code === code)
    setOpenCases(key, index < 0 ? [...stack, { code, name }] : stack.slice(0, index + 1))
  }

  // Closes the case being packed. When that one is inside another, that is the open one again.
  function closeCase(key) {
    setOpenCases(key, (openCases.value[key] || []).slice(0, -1))
  }

  function jobCasesCacheKey(jobId) {
    return `packing.jobCases.${jobId}`
  }

  async function setJobCases(jobId, view) {
    jobCases.value = { ...jobCases.value, [jobId]: view }
    await cacheSnapshot(jobCasesCacheKey(jobId), view)
  }

  // Never an error for the page: offline or failed, it keeps what it had.
  async function refreshJobCases(jobId) {
    const id = Number(jobId)
    if (!id) return
    if (isOnline()) {
      try {
        const response = await api.get(`${WAREHOUSE}/jobs/${id}/cases`)
        await setJobCases(id, response.data)
        return
      } catch {
        // Fall through to the cached view below.
      }
    }
    if (!jobCases.value[id]) {
      const cached = await readSnapshot(jobCasesCacheKey(id))
      if (cached && !jobCases.value[id]) jobCases.value = { ...jobCases.value, [id]: cached }
    }
  }

  // Refresh the jobs a page follows, or only one of them.
  async function refreshFollowedCases(jobId = null) {
    const ids = [...caseFollowers.keys()].filter(id => !jobId || id === Number(jobId))
    await Promise.all(ids.map(refreshJobCases))
  }

  function followJobCases(jobId) {
    const id = Number(jobId)
    if (!id) return () => {}
    caseFollowers.set(id, (caseFollowers.get(id) || 0) + 1)
    void refreshJobCases(id)
    let released = false
    return () => {
      if (released) return
      released = true
      const left = (caseFollowers.get(id) || 1) - 1
      if (left > 0) caseFollowers.set(id, left)
      else caseFollowers.delete(id)
    }
  }

  // A scan out that is saved offline shows in its case right away.
  async function noteQueuedScan(jobId, payload) {
    const id = Number(jobId)
    if (!id) return
    if (!jobCases.value[id]) await refreshJobCases(id)
    await setJobCases(id, addQueuedScan(jobCases.value[id], payload))
  }

  // Put something in another case, or take it out. See CaseMoveRequest in the backend.
  async function moveBetweenCases(jobId, payload) {
    const url = `${WAREHOUSE}/jobs/${jobId}/cases/move`
    const saveOffline = async id => {
      await queueMutation({ ...(id ? { id } : {}), method: 'post', url, data: payload, conflictPolicy: 'guarded' })
      await setJobCases(jobId, moveInView(jobCases.value[jobId], payload))
      return { queued: true }
    }
    if (!isOnline()) return saveOffline()
    const id = newChangeId()
    try {
      const response = await api.post(url, payload, { headers: changeHeaders(id) })
      await setJobCases(jobId, response.data)
      return { queued: false }
    } catch (error) {
      if (error?.response) throw error
      return saveOffline(id)
    }
  }

  // A scan taken offline is not on the server yet, so take its unit off the
  // cached lists right away. The next online refresh is authoritative.
  function applyOfflinePick(scanCode) {
    const code = String(scanCode || '').trim().toLowerCase()
    if (!code) return
    for (const [key, list] of Object.entries(pickLists.value)) {
      const matches = item => (item.asset_tag || '').toLowerCase() === code
      if (!list.groups.some(group => group.items.some(matches))) continue
      const groups = list.groups
        .map(group => ({ ...group, items: group.items.filter(item => !matches(item)) }))
        .filter(group => group.items.length)
      const next = { ...list, groups, next_item: groups[0]?.items[0] ?? null }
      setPickList(key, next)
      void cacheSnapshot(pickCacheKey(key), next)
    }
  }

  // Packing and prepacking take units out of a pick list; a check-in and loading at the venue don't.
  function markQueuedScan(sessionId, payload) {
    const session = snapshot.value?.session?.id === sessionId ? snapshot.value.session : null
    const mode = session?.mode || 'pack'
    if (mode === 'return') return
    if (mode !== 'load_home') applyOfflinePick(payload.scan_code)
    if (!session) return
    if (mode === 'pack') void noteQueuedScan(session.job_id, payload)
    void prepackingStore.noteQueuedScan(session.job_id, mode, payload)
  }

  function setLightCount(count) {
    lightCount.value = count
    window.localStorage.setItem(LIGHT_COUNT_KEY, String(count))
  }

  function setLitBins(jobId, ids) {
    litBins.value = { ...litBins.value, [jobId]: ids }
    window.localStorage.setItem(LIT_BINS_KEY, JSON.stringify(litBins.value))
  }

  // LEDs need the server, so offline this does nothing and returns null.
  async function lightNext(jobId, count, previousMappingIds = []) {
    if (!jobId || !isOnline()) return null
    try {
      const response = await api.post(`${WAREHOUSE}/jobs/${jobId}/pick-list/light`, {
        count,
        previous_mapping_ids: previousMappingIds,
      })
      return response.data
    } catch {
      return null
    }
  }

  // The lights should show the first `lightCount` proposed units. Only a changed
  // walk is sent; the bins this device lit before are the only ones switched off.
  // Syncs for one job run one after another, so each sees the bins the last one lit.
  function syncLights(jobId, { force = false } = {}) {
    const id = Number(jobId)
    if (!id) return Promise.resolve()
    const next = (lightChains.get(id) || Promise.resolve()).then(() => runLightSync(id, force))
    lightChains.set(id, next.catch(() => {}))
    return next
  }

  async function runLightSync(id, force) {
    const count = modulesStore.isOn('leds') ? lightCount.value : 0
    const list = pickLists.value[id]
    if (count > 0 && !list) return
    const items = count > 0 ? list.groups.flatMap(group => group.items).slice(0, count) : []
    const key = count > 0 ? `${count}|${items.map(item => `${item.device_id ?? ''}:${item.zone_id ?? ''}:${item.quantity}`).join('|')}` : 'off'
    const previous = litBins.value[id] || []
    if (!force && key === lastLightKey.get(id)) return
    if (key === 'off' && !previous.length) {
      lastLightKey.set(id, key)
      return
    }
    const result = await lightNext(id, count, previous)
    if (!result) return
    lastLightKey.set(id, key)
    setLitBins(id, count > 0 ? result.lit_mapping_ids : [])
  }

  // Switch off this device's bins for a job (page closed, link removed).
  function releaseLights(jobId) {
    const id = Number(jobId)
    if (!id) return Promise.resolve()
    const next = (lightChains.get(id) || Promise.resolve()).then(() => runLightRelease(id))
    lightChains.set(id, next.catch(() => {}))
    return next
  }

  async function runLightRelease(id) {
    const previous = litBins.value[id] || []
    lastLightKey.delete(id)
    if (!previous.length) return
    const result = await lightNext(id, 0, previous)
    if (result) setLitBins(id, [])
  }

  // Keep a job's lights in step with its pick list while a page shows it.
  function followLights(jobId) {
    const id = Number(jobId)
    if (!id) return () => {}
    lightFollowers.set(id, (lightFollowers.get(id) || 0) + 1)
    void syncLights(id)
    let released = false
    return () => {
      if (released) return
      released = true
      const left = (lightFollowers.get(id) || 1) - 1
      if (left > 0) {
        lightFollowers.set(id, left)
        return
      }
      lightFollowers.delete(id)
      void releaseLights(id)
    }
  }

  // After a reconnect the bins may have reset on the controllers: re-send them.
  async function reconnectPickLists() {
    await Promise.all([refreshPickList(), refreshFollowedCases()])
    for (const id of lightFollowers.keys()) await syncLights(id, { force: true })
  }

  watch([lightCount, () => modulesStore.isOn('leds')], () => {
    for (const id of lightFollowers.keys()) void syncLights(id)
  })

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
  // `caseFields` say which case is open, or that this scan opens one (see useOpenCase), and the vehicle.
  async function submitScan(sessionId, scanCode, { scanId = null, quantity = null, owner = null, caseFields = {} } = {}) {
    const payload = {
      scan_id: scanId || newScanId(),
      scan_code: String(scanCode || '').trim(),
      client_id: packingClientId(),
      ...caseFields,
    }
    if (quantity) payload.quantity = Number(quantity)
    if (owner != null) payload.owner_crew_id = owner
    if (!payload.scan_code) return { queued: false, result: null }

    sessionId = realId(sessionId)
    // The session itself waits to be opened.
    if (!isOnline() || sessionId < 0) {
      await queueScan(sessionId, payload)
      markQueuedScan(sessionId, payload)
      return { queued: true, result: null }
    }

    try {
      const response = await api.post(packingScansUrl(sessionId), payload)
      applySnapshot(response.data.snapshot)
      return { queued: false, result: response.data }
    } catch (error) {
      if (error?.response) throw error
      await queueScan(sessionId, payload)
      markQueuedScan(sessionId, payload)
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
    setOpenCases(openCasesKey(response.data.session.job_id, response.data.session.mode), [])
    return response.data
  }

  return {
    snapshot,
    pickLists,
    jobCases,
    openCases,
    openCase,
    closeCase,
    followJobCases,
    refreshJobCases,
    refreshFollowedCases,
    noteQueuedScan,
    moveBetweenCases,
    lightCount,
    activeSessions,
    sessionsLoaded,
    pendingScans,
    loading,
    fetchSource,
    openJob,
    openJobOffline,
    loadSnapshot,
    followPickList,
    refreshPickList,
    onPackingUpdated,
    followLights,
    reconnectPickLists,
    setLightCount,
    loadActiveSessions,
    refreshPending,
    submitScan,
    postPresence,
    closeSession,
    applySnapshot,
  }
})

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot } from '../services/offline/orbitSync'

const SNAPSHOT_KEY = 'sites.fetchAll'

// Sites (physical warehouses). Most installations have one, and then nothing in the UI
// mentions sites: every picker is hidden until a second active site exists (`multiSite`).
export const useSitesStore = defineStore('sites', () => {
  const sites = ref([])
  const mySiteId = ref(null) // the signed-in user's own choice, null when they use the default
  const loading = ref(false)

  const activeSites = computed(() => sites.value.filter(site => site.is_active !== false))
  const multiSite = computed(() => activeSites.value.length > 1)
  const defaultSite = computed(() => sites.value.find(site => site.is_default) || activeSites.value[0] || null)
  // The site new jobs and the site-aware screens start from.
  const currentSiteId = computed(() => mySiteId.value ?? defaultSite.value?.id ?? null)

  function siteName(id) {
    return sites.value.find(site => site.id === id)?.name || ''
  }

  async function persist() {
    await cacheSnapshot(SNAPSHOT_KEY, sites.value)
  }

  async function fetchAll() {
    loading.value = true
    try {
      const { data } = await api.get('/api/v1/sites')
      sites.value = Array.isArray(data) ? data : []
      await persist()
    } catch (error) {
      if (!isOnline()) {
        const cached = await readSnapshot(SNAPSHOT_KEY)
        if (Array.isArray(cached)) {
          sites.value = cached
          return
        }
      }
      throw error
    } finally {
      loading.value = false
    }
  }

  async function fetchMine() {
    try {
      const { data } = await api.get('/api/v1/sites/me/default')
      mySiteId.value = data?.site_id ?? null
    } catch (error) {
      if (isOnline()) throw error
    }
  }

  async function createSite(payload) {
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), is_active: true, is_default: false, zone_count: 0, ...payload, _offline_queued: true }
      sites.value = [...sites.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/sites', data: payload, clientTempId: optimistic.id })
      await persist()
      return optimistic
    }
    await api.post('/api/v1/sites', payload)
    await fetchAll() // a new default site demotes the old one
    return sites.value.find(site => site.code === payload.code) || null
  }

  async function updateSite(id, payload) {
    if (!isOnline()) {
      sites.value = sites.value.map(site => {
        if (site.id === id) return { ...site, ...payload, _offline_queued: true }
        return payload.is_default ? { ...site, is_default: false } : site
      })
      await queueMutation({ method: 'put', url: `/api/v1/sites/${id}`, data: payload })
      await persist()
      return sites.value.find(site => site.id === id)
    }
    await api.put(`/api/v1/sites/${id}`, payload)
    await fetchAll()
    return sites.value.find(site => site.id === id) || null
  }

  // The reference image to trace over in the layout editor (null removes it). Managers may set it,
  // so it has its own endpoint; offline it is queued like any other save.
  async function setFloorPlan(id, plan, removedFileId = null) {
    const params = plan == null && removedFileId != null ? { file_id: removedFileId } : undefined // a late removal does not take another image
    const url = `/api/v1/sites/${id}/floor-plan`
    const body = plan == null ? 'null' : plan
    if (!isOnline()) {
      sites.value = sites.value.map(site => (site.id === id ? { ...site, floor_plan: plan, _offline_queued: true } : site))
      await queueMutation({ method: 'put', url, data: plan == null ? null : plan, params, conflictPolicy: 'lww' })
      await persist()
      return sites.value.find(site => site.id === id)
    }
    const { data } = await api.put(url, body, { params, headers: { 'Content-Type': 'application/json' } })
    sites.value = sites.value.map(site => (site.id === id ? { ...site, ...data } : site))
    await persist()
    return data
  }

  // The picture itself goes through the shared file storage. It needs a connection: a file cannot
  // be addressed by the plan until the server has it.
  async function uploadFloorPlanImage(id, file) {
    const form = new FormData()
    form.append('file', file)
    form.append('entity_type', 'site')
    form.append('entity_id', String(id))
    form.append('category', 'floor_plan')
    const { data } = await api.post('/api/v1/storage/files', form, { headers: { 'Content-Type': 'multipart/form-data' } })
    return data
  }

  // The picture is kept on the device after it was loaded once, so the plan still shows offline.
  async function loadFloorPlanImage(fileId) {
    const key = `sites.floorPlanImage.${fileId}`
    try {
      const { data } = await api.get(`/api/v1/storage/files/${fileId}/download`, { responseType: 'blob' })
      try { await cacheSnapshot(key, data) } catch { /* a full or unavailable store only costs the offline copy */ }
      return data
    } catch (error) {
      const kept = await readSnapshot(key).catch(() => null)
      if (kept) return kept
      throw error
    }
  }

  async function deleteSite(id) {
    if (!isOnline()) {
      sites.value = sites.value.filter(site => site.id !== id)
      await queueMutation({ method: 'delete', url: `/api/v1/sites/${id}` })
      await persist()
      return
    }
    await api.delete(`/api/v1/sites/${id}`)
    sites.value = sites.value.filter(site => site.id !== id)
    if (mySiteId.value === id) mySiteId.value = null
    await persist()
  }

  async function setMySite(siteId) {
    const next = siteId ?? null
    if (!isOnline()) {
      mySiteId.value = next
      await queueMutation({ method: 'put', url: '/api/v1/sites/me/default', data: { site_id: next } })
      return
    }
    const { data } = await api.put('/api/v1/sites/me/default', { site_id: next })
    mySiteId.value = data?.site_id ?? null
  }

  return {
    sites,
    mySiteId,
    loading,
    activeSites,
    multiSite,
    defaultSite,
    currentSiteId,
    siteName,
    fetchAll,
    fetchMine,
    createSite,
    updateSite,
    setFloorPlan,
    uploadFloorPlanImage,
    loadFloorPlanImage,
    deleteSite,
    setMySite,
  }
})

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../boot/axios'
import { useAuthStore } from './auth'
import { useModulesStore } from './modules'
import { isOnline, queueMutation, cacheSnapshot, readSnapshot } from '../services/offline/orbitSync'

export const useWarehouseLedsStore = defineStore('warehouseLeds', () => {
  const controllers = ref([])
  const mappings = ref([])
  const statuses = ref([])
  const loading = ref(false)

  // Mirror stores/inventory.js: persist/restore this store's collections so
  // they survive an offline reload (cacheSnapshot/readSnapshot from orbitSync).
  async function persistFetchAllSnapshot() {
    await cacheSnapshot('warehouseLeds.fetchAll', {
      controllers: controllers.value,
      mappings: mappings.value,
      statuses: statuses.value,
    })
  }

  async function restoreFetchAllSnapshot() {
    const cached = await readSnapshot('warehouseLeds.fetchAll')
    if (!cached || typeof cached !== 'object') return false
    controllers.value = Array.isArray(cached.controllers) ? cached.controllers : controllers.value
    mappings.value = Array.isArray(cached.mappings) ? cached.mappings : mappings.value
    statuses.value = Array.isArray(cached.statuses) ? cached.statuses : statuses.value
    return true
  }

  // Which locations have an LED to light. The locate buttons are only shown where one does:
  // a controller that is active and a bin mapped to the location (what the server needs to light it).
  const activeControllerIds = computed(() => new Set(controllers.value.filter(c => c.is_active !== false).map(c => c.id)))
  const ledZoneIds = computed(() => new Set(
    mappings.value.filter(m => activeControllerIds.value.has(m.controller_id)).map(m => m.zone_id),
  ))
  const modulesStore = useModulesStore()
  // Lighting them takes the warehouse role, so viewers are not offered the buttons.
  const authStore = useAuthStore()
  const hasLeds = computed(() => modulesStore.isOn('leds') && authStore.canScan && ledZoneIds.value.size > 0)
  const zoneHasLed = zoneId => hasLeds.value && zoneId != null && ledZoneIds.value.has(zoneId)
  // The server lights the bins of the device's own location, so that is the one that counts.
  const deviceHasLed = device => zoneHasLed(device?.location_zone_id)

  // Load the setup once so every screen can tell whether to offer the LED buttons. Without
  // a connection it falls back to the saved copy; if there is none, the buttons stay hidden.
  let loadPromise = null
  function ensureLoaded() {
    if (!loadPromise) {
      loadPromise = (async () => {
        try {
          const [{ data: controllerData }, { data: mappingData }] = await Promise.all([
            api.get('/api/v1/warehouse-leds/controllers'),
            api.get('/api/v1/warehouse-leds/mappings'),
          ])
          controllers.value = controllerData
          mappings.value = mappingData
          await persistFetchAllSnapshot()
        } catch {
          // No connection and no usable saved copy: stay empty (buttons hidden) and try again next time.
          loadPromise = null
          await restoreFetchAllSnapshot().catch(() => false)
        }
      })()
    }
    return loadPromise
  }

  async function fetchControllers() {
    loading.value = true
    try {
      const { data } = await api.get('/api/v1/warehouse-leds/controllers')
      controllers.value = data
    } finally {
      loading.value = false
    }
  }

  async function createController(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/warehouse-leds/controllers', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/warehouse-leds/controllers', payload)
    controllers.value = [...controllers.value, data]
    return data
  }

  async function updateController(id, payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'patch', url: `/api/v1/warehouse-leds/controllers/${id}`, data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.patch(`/api/v1/warehouse-leds/controllers/${id}`, payload)
    controllers.value = controllers.value.map(c => c.id === id ? data : c)
    return data
  }

  async function deleteController(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/warehouse-leds/controllers/${id}` })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/warehouse-leds/controllers/${id}`)
    controllers.value = controllers.value.filter(c => c.id !== id)
  }

  async function fetchControllerZones(controllerId) {
    const { data } = await api.get(`/api/v1/warehouse-leds/controllers/${controllerId}/zones`)
    return data
  }

  async function setControllerZones(controllerId, zoneIds) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/warehouse-leds/controllers/${controllerId}/zones`, data: { zone_ids: zoneIds } })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/warehouse-leds/controllers/${controllerId}/zones`, { zone_ids: zoneIds })
    return data
  }

  async function fetchMappings(params = {}) {
    loading.value = true
    try {
      const { data } = await api.get('/api/v1/warehouse-leds/mappings', { params })
      mappings.value = data
    } finally {
      loading.value = false
    }
  }

  async function createMapping(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/warehouse-leds/mappings', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/warehouse-leds/mappings', payload)
    mappings.value = [...mappings.value, data]
    return data
  }

  async function updateMapping(id, payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/warehouse-leds/mappings/${id}`, data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/warehouse-leds/mappings/${id}`, payload)
    mappings.value = mappings.value.map(m => m.id === id ? data : m)
    return data
  }

  async function deleteMapping(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/warehouse-leds/mappings/${id}` })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/warehouse-leds/mappings/${id}`)
    mappings.value = mappings.value.filter(m => m.id !== id)
  }

  async function bulkCreateMappings(items) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/warehouse-leds/mappings/bulk', data: { items } })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/warehouse-leds/mappings/bulk', { items })
    return data
  }

  async function highlightJob(jobId) {
    const { data } = await api.post(`/api/v1/warehouse-leds/highlight-job/${jobId}`)
    return data
  }

  async function locateDevice(deviceId) {
    const { data } = await api.post(`/api/v1/warehouse-leds/locate/${deviceId}`)
    return data
  }

  async function showReturnLocation(zoneId) {
    const { data } = await api.post(`/api/v1/warehouse-leds/return/${zoneId}`)
    return data
  }

  async function clearAll() {
    const { data } = await api.post('/api/v1/warehouse-leds/clear')
    return data
  }

  async function identifyAll() {
    const { data } = await api.post('/api/v1/warehouse-leds/identify')
    return data
  }

  async function fetchStatuses() {
    const { data } = await api.get('/api/v1/warehouse-leds/status')
    statuses.value = data
    return data
  }

  async function getEspHomeYaml(controllerId) {
    const { data } = await api.get(`/api/v1/warehouse-leds/esphome/${controllerId}.yaml`)
    return data
  }

  async function getEspHomeSecretsTemplate() {
    const { data } = await api.get('/api/v1/warehouse-leds/esphome/secrets-template')
    return data
  }

  return {
    controllers,
    mappings,
    statuses,
    loading,
    hasLeds,
    zoneHasLed,
    deviceHasLed,
    ensureLoaded,
    fetchControllers,
    createController,
    updateController,
    deleteController,
    fetchControllerZones,
    setControllerZones,
    fetchMappings,
    createMapping,
    updateMapping,
    deleteMapping,
    bulkCreateMappings,
    highlightJob,
    locateDevice,
    showReturnLocation,
    clearAll,
    identifyAll,
    fetchStatuses,
    getEspHomeYaml,
    getEspHomeSecretsTemplate,
    persistFetchAllSnapshot,
    restoreFetchAllSnapshot,
  }
})

import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot } from '../services/offline/orbitSync'
import { withAutoSaveMeta } from '../services/autosave/meta'
import { fetchAllPages } from '../utils/fetch-all-pages'

export const useVenuesStore = defineStore('venues', () => {
  const venues = ref([])
  const loading = ref(false)
  // Venue id -> the venue's page in Stagewire, for the venues that are linked there.
  const stagewireUrls = ref({})

  async function fetchAll() {
    loading.value = true
    try {
      venues.value = await fetchAllPages('/api/v1/venues')
      await cacheSnapshot('venues.fetchAll', venues.value)
    } catch (error) {
      if (!isOnline()) {
        const cached = await readSnapshot('venues.fetchAll')
        if (Array.isArray(cached)) {
          venues.value = cached
          return
        }
      }
      throw error
    } finally {
      loading.value = false
    }
  }

  async function createVenue(payload, opts = {}) {
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), ...payload, _offline_queued: true }
      venues.value = [...venues.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/venues', data: payload, headers: config.headers, clientTempId: optimistic.id })
      await cacheSnapshot('venues.fetchAll', venues.value)
      return optimistic
    }
    const { data } = await api.post('/api/v1/venues', payload, config)
    venues.value = [...venues.value, data]
    await cacheSnapshot('venues.fetchAll', venues.value)
    return data
  }

  async function updateVenue(id, payload, opts = {}) {
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      venues.value = venues.value.map(venue => venue.id === id ? { ...venue, ...payload, _offline_queued: true } : venue)
      await queueMutation({ method: 'put', url: `/api/v1/venues/${id}`, data: payload, headers: config.headers })
      await cacheSnapshot('venues.fetchAll', venues.value)
      return venues.value.find(venue => venue.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/venues/${id}`, payload, config)
    venues.value = venues.value.map(venue => venue.id === id ? data : venue)
    await cacheSnapshot('venues.fetchAll', venues.value)
    return data
  }

  async function deleteVenue(id) {
    if (!isOnline()) {
      venues.value = venues.value.filter(venue => venue.id !== id)
      await queueMutation({ method: 'delete', url: `/api/v1/venues/${id}` })
      await cacheSnapshot('venues.fetchAll', venues.value)
      return
    }
    await api.delete(`/api/v1/venues/${id}`)
    venues.value = venues.value.filter(venue => venue.id !== id)
    await cacheSnapshot('venues.fetchAll', venues.value)
  }

  // Stagewire is another site, so without a connection there is nothing to open and nothing to queue.
  async function fetchStagewireUrls() {
    if (!isOnline()) return
    try {
      const { data } = await api.get('/api/v1/settings/integrations/stagewire/venue-links')
      stagewireUrls.value = Object.fromEntries((data || []).map(link => [link.venue_id, link.url]))
    } catch {
      // The links are an extra: the venues work without them.
    }
  }

  return { venues, loading, stagewireUrls, fetchStagewireUrls, fetchAll, createVenue, updateVenue, deleteVenue }
})
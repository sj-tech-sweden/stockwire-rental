import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../boot/axios'
import {
  isOnline,
  queueMutation,
  cacheSnapshot,
  readSnapshot,
} from '../services/offline/orbitSync'

export const useNotificationsStore = defineStore('notifications', () => {
  const subscriptions = ref([])
  const templates = ref([])
  const preferences = ref([])
  const myPreferences = ref([])
  const loading = ref(false)

  // Mirror stores/inventory.js: persist/restore this store's collections so
  // they survive an offline reload (cacheSnapshot/readSnapshot from orbitSync).
  async function persistFetchAllSnapshot() {
    await cacheSnapshot('notifications.fetchAll', {
      subscriptions: subscriptions.value,
      templates: templates.value,
      preferences: preferences.value,
      myPreferences: myPreferences.value,
    })
  }

  async function restoreFetchAllSnapshot() {
    const cached = await readSnapshot('notifications.fetchAll')
    if (!cached || typeof cached !== 'object') return false
    subscriptions.value = Array.isArray(cached.subscriptions) ? cached.subscriptions : subscriptions.value
    templates.value = Array.isArray(cached.templates) ? cached.templates : templates.value
    preferences.value = Array.isArray(cached.preferences) ? cached.preferences : preferences.value
    myPreferences.value = Array.isArray(cached.myPreferences) ? cached.myPreferences : myPreferences.value
    return true
  }

  // --- Reads --------------------------------------------------------------- #

  async function fetchVapidPublicKey() {
    const { data } = await api.get('/api/v1/notifications/vapid-public-key')
    return data
  }

  async function fetchSubscriptions() {
    const { data } = await api.get('/api/v1/notifications/subscriptions')
    subscriptions.value = Array.isArray(data) ? data : []
    return subscriptions.value
  }

  async function fetchPreferences() {
    loading.value = true
    try {
      const { data } = await api.get('/api/v1/notifications/preferences')
      preferences.value = Array.isArray(data) ? data : []
      await persistFetchAllSnapshot()
    } catch (error) {
      const restored = await restoreFetchAllSnapshot()
      if (!restored) {
        console.error('Failed to load notification preferences:', error)
        throw error
      }
    } finally {
      loading.value = false
    }
    return preferences.value
  }

  async function fetchTemplates() {
    loading.value = true
    try {
      const { data } = await api.get('/api/v1/notifications/templates')
      templates.value = Array.isArray(data) ? data : []
      await persistFetchAllSnapshot()
    } catch (error) {
      const restored = await restoreFetchAllSnapshot()
      if (!restored) {
        console.error('Failed to load notification templates:', error)
        throw error
      }
    } finally {
      loading.value = false
    }
    return templates.value
  }

  async function fetchMyPreferences() {
    loading.value = true
    try {
      const { data } = await api.get('/api/v1/notifications/my-preferences')
      myPreferences.value = Array.isArray(data) ? data : []
      await persistFetchAllSnapshot()
    } catch (error) {
      const restored = await restoreFetchAllSnapshot()
      if (!restored) {
        console.error('Failed to load notification preferences:', error)
        throw error
      }
    } finally {
      loading.value = false
    }
    return myPreferences.value
  }

  // The pages show the lists of this store, so a change goes into its row here. That also
  // puts it in the offline snapshot before the server has seen it.
  function patchRow(rows, field, key, changes) {
    const row = rows.find(item => item[field] === key)
    if (row) Object.assign(row, changes)
  }

  // --- Mutations (offline-capable) --------------------------------------- #

  async function createSubscription(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/notifications/subscriptions', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/notifications/subscriptions', payload)
    await persistFetchAllSnapshot()
    return data
  }

  async function deleteSubscription(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/notifications/subscriptions/${id}` })
      subscriptions.value = subscriptions.value.filter((s) => s.id !== id)
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/notifications/subscriptions/${id}`)
    subscriptions.value = subscriptions.value.filter((s) => s.id !== id)
    await persistFetchAllSnapshot()
  }

  async function createTemplate(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/notifications/templates', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/notifications/templates', payload)
    await persistFetchAllSnapshot()
    return data
  }

  async function updateTemplate(id, payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/notifications/templates/${id}`, data: payload })
      patchRow(templates.value, 'id', id, payload)
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/notifications/templates/${id}`, payload)
    patchRow(templates.value, 'id', id, payload)
    await persistFetchAllSnapshot()
    return data
  }

  async function deleteTemplate(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/notifications/templates/${id}` })
      templates.value = templates.value.filter((t) => t.id !== id)
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/notifications/templates/${id}`)
    templates.value = templates.value.filter((t) => t.id !== id)
    await persistFetchAllSnapshot()
  }

  async function updatePreference(id, payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/notifications/preferences/${id}`, data: payload })
      patchRow(preferences.value, 'id', id, payload)
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/notifications/preferences/${id}`, payload)
    patchRow(preferences.value, 'id', id, payload)
    await persistFetchAllSnapshot()
    return data
  }

  async function updateMyPreference(eventType, payload) {
    if (!isOnline()) {
      await queueMutation({
        method: 'put',
        url: `/api/v1/notifications/my-preferences/${eventType}`,
        data: payload,
      })
      patchRow(myPreferences.value, 'event_type', eventType, { ...payload, is_override: true })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/notifications/my-preferences/${eventType}`, payload)
    patchRow(myPreferences.value, 'event_type', eventType, { ...payload, is_override: true })
    await persistFetchAllSnapshot()
    return data
  }

  async function resetMyPreference(eventType) {
    if (!isOnline()) {
      await queueMutation({
        method: 'delete',
        url: `/api/v1/notifications/my-preferences/${eventType}`,
      })
      const standard = preferences.value.find(row => row.event_type === eventType)
      patchRow(myPreferences.value, 'event_type', eventType, {
        is_override: false,
        ...(standard && { email_enabled: standard.email_enabled, web_push_enabled: standard.web_push_enabled }),
      })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/notifications/my-preferences/${eventType}`)
    await persistFetchAllSnapshot()
  }

  // --- Admin / transient (online-only) ----------------------------------- #

  async function seedDefaults() {
    const { data } = await api.post('/api/v1/notifications/seed-defaults')
    return data
  }

  async function testNotification(templateId = null) {
    const { data } = await api.post(
      templateId != null
        ? `/api/v1/notifications/test?template_id=${templateId}`
        : '/api/v1/notifications/test',
    )
    return data
  }

  return {
    subscriptions,
    templates,
    preferences,
    myPreferences,
    loading,
    fetchVapidPublicKey,
    fetchSubscriptions,
    fetchPreferences,
    fetchTemplates,
    fetchMyPreferences,
    createSubscription,
    deleteSubscription,
    createTemplate,
    updateTemplate,
    deleteTemplate,
    updatePreference,
    updateMyPreference,
    resetMyPreference,
    seedDefaults,
    testNotification,
    persistFetchAllSnapshot,
    restoreFetchAllSnapshot,
  }
})

import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot } from '../services/offline/orbitSync'

export const CUSTOM_FIELD_ENTITY_TYPES = [
  { label: 'Products', value: 'product' },
  { label: 'Jobs', value: 'job' },
  { label: 'Customers', value: 'customer' },
  { label: 'Venues', value: 'venue' },
  { label: 'Devices', value: 'device' },
]

export const CUSTOM_FIELD_VALUE_TYPES = [
  { label: 'Text', value: 'text' },
  { label: 'Number', value: 'number' },
  { label: 'Boolean', value: 'boolean' },
  { label: 'Date', value: 'date' },
  { label: 'Select', value: 'select' },
]

export const useCustomFieldsStore = defineStore('custom-fields', () => {
  const definitions = ref([])
  const loading = ref(false)

  // Always every entity type. Forms filter the list themselves, and a list for one
  // type would leave the forms for the other types without fields.
  async function fetchDefinitions() {
    loading.value = true
    try {
      const { data } = await api.get('/api/v1/custom-fields/definitions')
      definitions.value = data
      await cacheSnapshot('custom-fields.definitions.all', data)
      return data
    } catch (error) {
      if (!isOnline()) {
        const cached = await readSnapshot('custom-fields.definitions.all')
        if (Array.isArray(cached)) {
          definitions.value = cached
          return cached
        }
      }
      throw error
    } finally {
      loading.value = false
    }
  }

  async function createDefinition(payload) {
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), ...payload, _offline_queued: true }
      definitions.value = [...definitions.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/custom-fields/definitions', data: payload, clientTempId: optimistic.id })
      return optimistic
    }
    const { data } = await api.post('/api/v1/custom-fields/definitions', payload)
    definitions.value = [...definitions.value, data]
    return data
  }

  async function updateDefinition(id, payload) {
    if (!isOnline()) {
      definitions.value = definitions.value.map(definition => (definition.id === id ? { ...definition, ...payload, _offline_queued: true } : definition))
      await queueMutation({ method: 'put', url: `/api/v1/custom-fields/definitions/${id}`, data: payload })
      return definitions.value.find(definition => definition.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/custom-fields/definitions/${id}`, payload)
    definitions.value = definitions.value.map(definition => (definition.id === id ? data : definition))
    return data
  }

  async function deleteDefinition(id) {
    if (!isOnline()) {
      definitions.value = definitions.value.filter(definition => definition.id !== id)
      await queueMutation({ method: 'delete', url: `/api/v1/custom-fields/definitions/${id}` })
      return
    }
    await api.delete(`/api/v1/custom-fields/definitions/${id}`)
    definitions.value = definitions.value.filter(definition => definition.id !== id)
  }

  async function fetchAllValues(entityType) {
    const { data } = await api.get('/api/v1/custom-fields/values/bulk', { params: { entity_type: entityType } })
    return data
  }

  async function fetchEntityValues(entityType, entityId) {
    const snapshot = `custom-fields.values.${entityType}.${entityId}`
    try {
      const { data } = await api.get(`/api/v1/custom-fields/values/${entityType}/${entityId}`)
      await cacheSnapshot(snapshot, data)
      return data
    } catch (error) {
      const cached = isOnline() ? null : await readSnapshot(snapshot)
      if (!Array.isArray(cached?.values)) throw error
      return cached
    }
  }

  async function saveEntityValues(entityType, entityId, rows) {
    // The server takes text only, also for number fields.
    const values = rows.map(({ field_definition_id, value }) => ({
      field_definition_id,
      value: value == null ? null : String(value),
    }))
    if (!isOnline()) {
      await queueMutation({
        method: 'put',
        url: `/api/v1/custom-fields/values/${entityType}/${entityId}`,
        data: { values },
        conflictPolicy: 'merge',
      })
      // Opened again before the connection is back, the form shows what was entered.
      const snapshot = `custom-fields.values.${entityType}.${entityId}`
      const cached = await readSnapshot(snapshot)
      if (Array.isArray(cached?.values)) {
        const entered = new Map(values.map(row => [row.field_definition_id, row.value]))
        await cacheSnapshot(snapshot, {
          ...cached,
          values: cached.values.map(row => (entered.has(row.field_definition_id) ? { ...row, value: entered.get(row.field_definition_id) } : row)),
        })
      }
      return { queued: true, values }
    }
    const { data } = await api.put(`/api/v1/custom-fields/values/${entityType}/${entityId}`, { values })
    return data
  }

  return {
    definitions,
    loading,
    fetchDefinitions,
    createDefinition,
    updateDefinition,
    deleteDefinition,
    fetchAllValues,
    fetchEntityValues,
    saveEntityValues,
  }
})

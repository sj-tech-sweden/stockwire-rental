import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'

const PRESETS_URL = '/api/v1/displays/presets'

export const useDashboardPresetsStore = defineStore('dashboardPresets', () => {
  const presets = ref([])
  const loading = ref(false)

  async function fetchPresets() {
    loading.value = true
    try {
      const response = await api.get(PRESETS_URL)
      presets.value = response.data
    } finally {
      loading.value = false
    }
  }

  async function createPreset(payload) {
    const response = await api.post(PRESETS_URL, payload)
    await fetchPresets()
    return response.data
  }

  async function updatePreset(id, payload) {
    const response = await api.put(`${PRESETS_URL}/${id}`, payload)
    await fetchPresets()
    return response.data
  }

  async function deletePreset(id) {
    await api.delete(`${PRESETS_URL}/${id}`)
    await fetchPresets()
  }

  return { presets, loading, fetchPresets, createPreset, updatePreset, deletePreset }
})

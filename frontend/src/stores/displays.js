import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'

const DISPLAYS_URL = '/api/v1/displays'

export const useDisplaysStore = defineStore('displays', () => {
  const displays = ref([])
  const loading = ref(false)

  async function fetchDisplays() {
    loading.value = true
    try {
      const response = await api.get(DISPLAYS_URL)
      displays.value = response.data
    } finally {
      loading.value = false
    }
  }

  async function claimDisplay(code, name) {
    const response = await api.post(`${DISPLAYS_URL}/claim`, { code, name })
    await fetchDisplays()
    return response.data
  }

  async function updateDisplay(id, payload) {
    const response = await api.put(`${DISPLAYS_URL}/${id}`, payload)
    await fetchDisplays()
    return response.data
  }

  async function revokeDisplay(id) {
    await api.delete(`${DISPLAYS_URL}/${id}`)
    await fetchDisplays()
  }

  return {
    displays,
    loading,
    fetchDisplays,
    claimDisplay,
    updateDisplay,
    revokeDisplay,
  }
})

import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { getApiBaseUrl } from '../utils/runtime-config'

const URL = '/api/v1/backups'
// Reading a list from S3 or the start of a large file can take a while.
const SLOW = { timeout: 90000 }
const PIECE_TRIES = 4

// Backups are made and restored on the server, so nothing here is saved for later when offline.
export const useBackupsStore = defineStore('backups', () => {
  const backups = ref([])
  const s3Error = ref(null)
  const overview = ref(null)
  const settings = ref(null)

  async function fetchList() {
    const { data } = await api.get(URL, SLOW)
    backups.value = data.backups
    s3Error.value = data.s3_error
  }

  async function fetchOverview() {
    const { data } = await api.get(`${URL}/overview`)
    overview.value = data
  }

  async function fetchSettings() {
    const { data } = await api.get(`${URL}/settings`)
    settings.value = data
  }

  // Someone else changed something. Only screens that show it reload.
  async function refreshLoaded() {
    if (!overview.value) return
    await Promise.allSettled([fetchOverview(), fetchList()])
  }

  async function saveSettings(payload) {
    const { data } = await api.put(`${URL}/settings`, payload)
    settings.value = data
  }

  const testS3 = payload => api.post(`${URL}/settings/test-s3`, payload, SLOW)
  const newKey = async () => (await api.post(`${URL}/settings/new-key`)).data.key
  const showKeys = async password => (await api.post(`${URL}/settings/keys`, { password })).data

  async function backUpNow() {
    await api.post(URL)
    await fetchOverview()
  }

  async function remove(name) {
    try {
      await api.delete(`${URL}/files/${name}`, SLOW)
      backups.value = backups.value.filter(backup => backup.name !== name)
    } catch (error) {
      // The copy on the server can be gone while the one in S3 is not.
      fetchList().catch(() => {})
      throw error
    }
  }

  // The browser saves the file itself, because it can be too large to hold in memory.
  async function downloadUrl(name, place) {
    const { data } = await api.post(`${URL}/files/${name}/download-link`, null, { params: { place } })
    return `${getApiBaseUrl()}${data.path}`
  }

  async function resume() {
    await api.post(`${URL}/resume`)
    await fetchOverview()
  }

  const inspect = async (name, key) => (await api.post(`${URL}/files/${name}/inspect`, { key: key || null }, SLOW)).data

  async function restore(name, key, password) {
    const { data } = await api.post(`${URL}/files/${name}/restore`, { key: key || null, password }, SLOW)
    return data.id
  }

  async function sendPiece(url, piece) {
    for (let attempt = 1; ; attempt += 1) {
      try {
        await api.put(url, piece, { ...SLOW, headers: { 'Content-Type': 'application/octet-stream' } })
        return
      } catch (error) {
        const status = error?.response?.status
        if (attempt >= PIECE_TRIES || (status && status < 500)) throw error
        await new Promise(resolve => setTimeout(resolve, 1000 * attempt))
      }
    }
  }

  /** Send a backup file in pieces and give its name in the list. `onProgress` gets 0 to 1. */
  async function upload(file, onProgress = () => {}) {
    const about = { filename: file.name, size: file.size }
    const { data } = await api.post(`${URL}/uploads`, about)
    try {
      for (let offset = 0; offset < file.size; offset += data.piece_bytes) {
        await sendPiece(`${URL}/uploads/${data.id}?offset=${offset}`, file.slice(offset, offset + data.piece_bytes))
        onProgress(Math.min(1, (offset + data.piece_bytes) / file.size))
      }
    } catch (error) {
      // Free the space again. If that fails too, the server does it later.
      api.delete(`${URL}/uploads/${data.id}`).catch(() => {})
      throw error
    }
    const { data: finished } = await api.post(`${URL}/uploads/${data.id}/finish`, about)
    await fetchList()
    return finished.name
  }

  return {
    backups, s3Error, overview, settings,
    fetchList, fetchOverview, fetchSettings, refreshLoaded, saveSettings, testS3, newKey, showKeys,
    backUpNow, remove, downloadUrl, resume, inspect, restore, upload,
  }
})

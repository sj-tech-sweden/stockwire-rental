import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot, removeSnapshot } from '../services/offline/orbitSync'
import { indexModels, modelKey } from '../utils/product-models'

const SNAPSHOT_KEY = 'productModels.fetchAll'
const KEPT_FILES_KEY = 'productModels.files' // the ids of the model files kept on this device
const fileKey = id => `productModels.file.${id}`
const urlFor = (scope, ref) => `/api/v1/inventory/models/${scope}/${encodeURIComponent(ref)}`

// Which 3D model each product, category and product type is drawn with, and the uploaded files.
export const useProductModelsStore = defineStore('productModels', () => {
  const models = ref([])
  const loaded = ref(false)
  const connections = ref(0) // goes up when the server is back: time to try failed files again
  let fromDevice = false // showing the copy kept on this device, not what the server has now
  const index = computed(() => indexModels(models.value))

  const find = (scope, id) => index.value.get(modelKey(scope, id)) || null

  function put(model) {
    const key = modelKey(model.scope, model.ref)
    models.value = [...models.value.filter(item => modelKey(item.scope, item.ref) !== key), model]
  }
  function drop(scope, id) {
    const key = modelKey(scope, id)
    models.value = models.value.filter(item => modelKey(item.scope, item.ref) !== key)
  }

  async function persist() {
    try { await cacheSnapshot(SNAPSHOT_KEY, models.value) } catch { /* a full or unavailable store only costs the offline copy */ }
  }

  async function fetchAll() {
    try {
      const { data } = await api.get('/api/v1/inventory/models')
      models.value = Array.isArray(data) ? data : []
      loaded.value = true
      fromDevice = false
      await persist()
      await dropUnusedFiles()
    } catch (error) {
      // What is on screen is at least as fresh as the copy on the device.
      if (loaded.value) return
      const cached = await readSnapshot(SNAPSHOT_KEY).catch(() => null)
      if (!Array.isArray(cached)) throw error
      models.value = cached
      loaded.value = true
      fromDevice = true
    }
  }

  // Many screens can ask at once (each open dialog, the 3D view): one request serves them all.
  let loading = null
  function ensureLoaded() {
    if (loaded.value) return Promise.resolve()
    loading ||= fetchAll().finally(() => { loading = null })
    return loading
  }

  // The realtime connection is up. `missed` says events may have been lost while it was down.
  async function onConnected(missed) {
    if (loaded.value && (missed || fromDevice)) await fetchAll().catch(() => {})
    connections.value += 1
  }

  // settings: { base_model, fit, turn, color }. Without a base_model it changes how the uploaded model is drawn.
  async function setModel(scope, id, settings) {
    if (!isOnline()) {
      const before = find(scope, id)
      put({
        scope, ref: String(id), fit: 'contain', turn: 0, color: null, file_id: null, file_name: null, triangles: null,
        ...(settings.base_model ? {} : before), ...settings,
        source: settings.base_model ? 'base' : 'file', base_model: settings.base_model || null, _offline_queued: true,
      })
      await queueMutation({ method: 'put', url: urlFor(scope, id), data: settings, conflictPolicy: 'lww' })
      await persist()
      return
    }
    const { data } = await api.put(urlFor(scope, id), settings)
    put(data)
    await persist()
  }

  async function removeModel(scope, id) {
    if (isOnline()) await api.delete(urlFor(scope, id))
    else await queueMutation({ method: 'delete', url: urlFor(scope, id), conflictPolicy: 'lww' })
    drop(scope, id)
    await persist()
  }

  // Bulk editing chose one model for many products, as the server does it: with null they follow
  // their category or type. Sending it is up to the inventory store.
  async function choseForProducts(ids, baseModel) {
    if (!loaded.value) return
    const refs = new Set(ids.map(String))
    const kept = models.value.filter(model => (
      model.scope !== 'product' || !refs.has(model.ref) || (baseModel && model.base_model === baseModel)
    ))
    const have = new Set(kept.filter(model => model.scope === 'product').map(model => model.ref))
    const added = baseModel ? [...refs].filter(id => !have.has(id)) : []
    models.value = [...kept, ...added.map(id => ({
      scope: 'product', ref: id, source: 'base', base_model: baseModel, file_id: null, file_name: null, triangles: null, fit: 'contain', turn: 0, color: null,
    }))]
    await persist()
  }

  // The file itself needs a connection: the server checks it before anything can be drawn with it.
  async function uploadModel(scope, id, file) {
    const form = new FormData()
    form.append('file', file)
    const { data } = await api.post(`${urlFor(scope, id)}/file`, form, { headers: { 'Content-Type': 'multipart/form-data' } })
    put(data)
    await persist()
  }

  async function keptFiles() {
    const ids = await readSnapshot(KEPT_FILES_KEY).catch(() => null)
    return Array.isArray(ids) ? ids : []
  }
  async function dropUnusedFiles() {
    try {
      const kept = await keptFiles()
      const used = new Set(models.value.map(model => model.file_id))
      const unused = kept.filter(id => !used.has(id))
      if (!unused.length) return
      for (const id of unused) await removeSnapshot(fileKey(id))
      await cacheSnapshot(KEPT_FILES_KEY, kept.filter(id => used.has(id)))
    } catch { /* tried again at the next load */ }
  }

  // One write at a time to the list of kept files, or two models loading together lose one.
  let keeping = Promise.resolve()
  function keepFile(fileId, buffer) {
    keeping = keeping.then(async () => {
      await cacheSnapshot(fileKey(fileId), buffer)
      const kept = await keptFiles()
      if (!kept.includes(fileId)) await cacheSnapshot(KEPT_FILES_KEY, [...kept, fileId])
    }).catch(() => { /* a full store only costs the offline copy */ })
  }

  // The bytes of an uploaded model. A file never changes (a new upload gets a new id), so the copy
  // on the device is used first and the model is downloaded once.
  async function loadFile(fileId) {
    const kept = await readSnapshot(fileKey(fileId)).catch(() => null)
    if (kept?.byteLength) return kept
    const { data } = await api.get(`/api/v1/storage/files/${fileId}/download`, { responseType: 'arraybuffer' })
    keepFile(fileId, data)
    return data
  }

  return { models, loaded, connections, index, onConnected, find, fetchAll, ensureLoaded, setModel, removeModel, choseForProducts, uploadModel, loadFile }
})

import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, listQueuedMutations, queueMutation, readSnapshot } from '../services/offline/orbitSync'
import { ownerValue, PRODUCT_OWNER } from '../utils/bulk-stock'

const STOCKTAKES = '/api/v1/stocktakes'

function snapshotKey(id) {
  return `stocktake.view.${id}`
}

function norm(code) {
  return String(code || '').trim()
}

// Find what a scanned code is in a count's cached view, so a phone can count
// without the server: a device by asset tag or another of its codes, a bulk
// product by barcode or SKU, or a zone of the count by its code.
export function matchCode(view, rawCode) {
  const code = norm(rawCode)
  if (!view || !code) return null
  const devices = [...(view.expected_devices || []), ...(view.counted_devices || [])]
  const byTag = devices.find(device => device.asset_tag === code)
  if (byTag) return { kind: 'device', device: byTag }
  const byCode = devices.filter(device => (device.codes || []).includes(code))
  const unique = [...new Map(byCode.map(device => [device.device_id, device])).values()]
  if (unique.length === 1) return { kind: 'device', device: unique[0] }
  if (unique.length > 1) return { kind: 'ambiguous' }
  const product = (view.bulk_products || []).find(row => row.barcode === code || row.sku === code)
  if (product) return { kind: 'bulk', product }
  const zone = (view.zones || []).find(row => [row.code, row.barcode, row.qr_code].includes(code))
  if (zone) return { kind: 'zone', zone }
  return null
}

// Apply a count to the cached view the way the server will, so the list ticks
// off while offline. The server's answer replaces it once it is back.
export function applyLocalCount(view, change) {
  if (!view) return view
  const now = new Date().toISOString()
  const lines = [...(view.lines || [])]
  if (change.kind === 'device') {
    const device = change.device
    const index = lines.findIndex(line => line.kind === 'device' && line.device_id === device.device_id)
    const line = {
      ...(index >= 0 ? lines[index] : {}),
      id: index >= 0 ? lines[index].id : -Date.now(),
      kind: 'device',
      device_id: device.device_id,
      device_label: device.label,
      product_id: device.product_id,
      product_name: device.product_name,
      zone_id: change.zoneId,
      counted_quantity: 1,
      counted_at: now,
      _queued: true,
    }
    if (index >= 0) lines[index] = line
    else lines.push(line)
    const counted = (view.counted_devices || []).filter(row => row.device_id !== device.device_id)
    return { ...view, lines, counted_devices: [...counted, device], counted_lines: lines.filter(l => l.counted_at).length }
  }
  if (change.kind === 'uncount') {
    return {
      ...view,
      lines: lines.filter(line => !(line.kind === 'device' && line.device_id === change.deviceId)),
      counted_devices: (view.counted_devices || []).filter(row => row.device_id !== change.deviceId),
    }
  }
  if (change.kind === 'bulk') {
    const isOwner = row => change.owner == null || ownerValue(row) === change.owner
    const index = lines.findIndex(
      line => line.kind === 'bulk' && line.product_id === change.productId && line.zone_id === change.zoneId && isOwner(line),
    )
    const expected = (view.expected_stock || []).find(
      row => row.product_id === change.productId && row.zone_id === change.zoneId && isOwner(row),
    )
    const product = (view.bulk_products || []).find(row => row.product_id === change.productId)
    const line = {
      ...(index >= 0 ? lines[index] : {}),
      id: index >= 0 ? lines[index].id : -Date.now(),
      kind: 'bulk',
      product_id: change.productId,
      product_name: product?.product_name || lines[index]?.product_name || null,
      zone_id: change.zoneId,
      owner_crew_id: expected?.owner_crew_id ?? (change.owner || null),
      is_product_owner: change.owner === PRODUCT_OWNER,
      owner_name: expected?.owner_name ?? lines[index]?.owner_name ?? null,
      expected_quantity: expected?.on_hand ?? 0,
      counted_quantity: change.counted,
      counted_at: now,
      _queued: true,
    }
    if (index >= 0) lines[index] = line
    else lines.push(line)
    return { ...view, lines }
  }
  return view
}

// Stocktake: counts of a zone (or of some products), counted on a phone that
// may be offline, reviewed and then applied to stock.
export const useStocktakeStore = defineStore('stocktake', () => {
  const sessions = ref([])
  const views = ref({})
  const suggestions = ref([])
  const firstCountIds = ref([])
  const shrinkage = ref({ periods: [], products: [] })
  const source = ref('none')
  // Codes scanned offline that the cached view could not place.
  const unresolved = ref({})

  function setView(view) {
    if (!view?.id) return view
    views.value = { ...views.value, [view.id]: view }
    void cacheSnapshot(snapshotKey(view.id), view)
    sessions.value = sessions.value.map(row => (row.id === view.id ? { ...row, ...summaryOf(view) } : row))
    return view
  }

  function summaryOf(view) {
    const { id, name, status, scope_zone_id, scope_zone_name, scope_product_ids, notes, created_at, submitted_at, applied_at, counted_lines, variances } = view
    return { id, name, status, scope_zone_id, scope_zone_name, scope_product_ids, notes, created_at, submitted_at, applied_at, counted_lines, variances }
  }

  async function fetchSessions() {
    try {
      const { data } = await api.get(STOCKTAKES)
      sessions.value = data
      source.value = 'live'
      await cacheSnapshot('stocktake.sessions', data)
    } catch (error) {
      const cached = await readSnapshot('stocktake.sessions')
      if (!Array.isArray(cached)) throw error
      sessions.value = cached
      source.value = 'snapshot'
    }
    return sessions.value
  }

  async function fetchOverview() {
    const [suggestionsRes, firstRes] = await Promise.allSettled([
      api.get(`${STOCKTAKES}/suggestions`),
      api.get(`${STOCKTAKES}/first-count`),
    ])
    if (suggestionsRes.status === 'fulfilled') suggestions.value = suggestionsRes.value.data
    if (firstRes.status === 'fulfilled') firstCountIds.value = firstRes.value.data.product_ids || []
  }

  async function fetchShrinkage(params = {}) {
    const { data } = await api.get(`${STOCKTAKES}/shrinkage`, { params })
    shrinkage.value = data
    return data
  }

  async function fetchSession(id) {
    try {
      const { data } = await api.get(`${STOCKTAKES}/${id}`)
      return setView(data)
    } catch (error) {
      const cached = await readSnapshot(snapshotKey(id))
      if (!cached) throw error
      views.value = { ...views.value, [id]: cached }
      return cached
    }
  }

  // Starting a count needs the server: it works out what the count covers.
  async function createSession(payload) {
    const { data } = await api.post(STOCKTAKES, payload)
    setView(data)
    sessions.value = [summaryOf(data), ...sessions.value.filter(row => row.id !== data.id)]
    await cacheSnapshot('stocktake.sessions', sessions.value)
    return data
  }

  async function queueCount(id, mutation, change) {
    await queueMutation({ ...mutation, conflictPolicy: 'lww', ordered: true })
    const view = applyLocalCount(views.value[id], change)
    if (view) {
      views.value = { ...views.value, [id]: view }
      await cacheSnapshot(snapshotKey(id), view)
    }
    return { queued: true, view }
  }

  async function countDevice(id, device, zoneId) {
    const mutation = { method: 'put', url: `${STOCKTAKES}/${id}/devices`, data: { device_id: device.device_id, zone_id: zoneId } }
    if (!isOnline()) return queueCount(id, mutation, { kind: 'device', device, zoneId })
    const { data } = await api.put(mutation.url, mutation.data)
    return { queued: false, view: setView(data) }
  }

  async function uncountDevice(id, deviceId) {
    const url = `${STOCKTAKES}/${id}/devices/${deviceId}`
    if (!isOnline()) return queueCount(id, { method: 'delete', url }, { kind: 'uncount', deviceId })
    const { data } = await api.delete(url)
    return { queued: false, view: setView(data) }
  }

  async function countQuantity(id, productId, zoneId, counted, owner = null) {
    const mutation = {
      method: 'put',
      url: `${STOCKTAKES}/${id}/quantities`,
      data: { product_id: productId, zone_id: zoneId, counted, ...(owner == null ? {} : { owner_crew_id: owner }) },
    }
    if (!isOnline()) {
      // Send what the shelf held as the phone saw it: the queue may replay after
      // units went out or came back, and those must not count as a difference.
      const level = (views.value[id]?.expected_stock || []).find(
        row => row.product_id === productId && row.zone_id === zoneId && (owner == null || ownerValue(row) === owner),
      )
      mutation.data.expected = level?.on_hand ?? 0
      return queueCount(id, mutation, { kind: 'bulk', productId, zoneId, counted, owner })
    }
    const { data } = await api.put(mutation.url, mutation.data)
    return { queued: false, view: setView(data) }
  }

  // A code the phone could not place: online the server resolves it; offline
  // it is queued as a scan and listed until the queue is replayed.
  async function scanCode(id, code, zoneId, quantity = null) {
    const data = { code: norm(code), zone_id: zoneId, quantity }
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: `${STOCKTAKES}/${id}/scan`, data, conflictPolicy: 'lww', ordered: true })
      unresolved.value = { ...unresolved.value, [id]: [...(unresolved.value[id] || []), { code: data.code, zoneId }] }
      return { queued: true, result: null }
    }
    const { data: result } = await api.post(`${STOCKTAKES}/${id}/scan`, data)
    if (result.view) setView(result.view)
    return { queued: false, result }
  }

  // Counts for this stocktake still waiting in the offline queue (not set aside).
  async function pendingCounts(id) {
    const prefix = `${STOCKTAKES}/${id}/`
    const rows = await listQueuedMutations()
    return rows.filter(row => !row.rejected && String(row.url || '').startsWith(prefix)).length
  }

  async function transition(id, action, { flush = null } = {}) {
    // Finishing before the phone's queued counts reach the server would list
    // the devices it counted as missing: send them first, and stop if any are left.
    if (action === 'submit') {
      if (flush) await flush()
      const pending = await pendingCounts(id)
      if (pending) {
        const error = new Error('Counts still waiting to sync')
        error.pendingCounts = pending
        throw error
      }
    }
    const { data } = await api.post(`${STOCKTAKES}/${id}/${action}`)
    if (action === 'apply') {
      setView(data.view)
      return data
    }
    return setView(data)
  }

  async function setAccepted(id, lineId, accepted) {
    const { data } = await api.put(`${STOCKTAKES}/${id}/lines/${lineId}`, { accepted })
    return setView(data)
  }

  function clearUnresolved(id) {
    unresolved.value = { ...unresolved.value, [id]: [] }
  }

  return {
    sessions,
    views,
    suggestions,
    firstCountIds,
    shrinkage,
    source,
    unresolved,
    fetchSessions,
    fetchOverview,
    fetchShrinkage,
    fetchSession,
    createSession,
    countDevice,
    uncountDevice,
    countQuantity,
    scanCode,
    transition,
    setAccepted,
    clearUnresolved,
  }
})

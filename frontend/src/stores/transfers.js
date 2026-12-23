import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot } from '../services/offline/orbitSync'
import { useSitesStore } from './sites'

const SNAPSHOT_KEY = 'transfers.fetchAll'

// What the server takes of a line; the optimistic copy keeps the product's name and sku as well.
const wireLines = lines => (lines || []).map(line => ({ product_id: line.product_id, quantity: line.quantity }))

// Transfer orders: gear moving between sites. The server holds the stock rules (what may be
// packed, which location is at which site), so a scan made offline is queued as it was entered
// and only the counts we can know (bulk quantities, status changes) are shown optimistically.
export const useTransfersStore = defineStore('transfers', () => {
  const transfers = ref([])
  const loading = ref(false)
  let lastParams = {}

  async function persist() {
    await cacheSnapshot(SNAPSHOT_KEY, transfers.value)
  }

  function replace(transfer) {
    const exists = transfers.value.some(item => item.id === transfer.id)
    transfers.value = exists
      ? transfers.value.map(item => (item.id === transfer.id ? transfer : item))
      : [transfer, ...transfers.value]
  }

  function byId(id) {
    return transfers.value.find(item => item.id === Number(id)) || null
  }

  async function fetchAll(params = {}) {
    lastParams = params
    loading.value = true
    try {
      const { data } = await api.get('/api/v1/transfers', { params })
      transfers.value = Array.isArray(data) ? data : []
      await persist()
    } catch (error) {
      if (!isOnline()) {
        const cached = await readSnapshot(SNAPSHOT_KEY)
        if (Array.isArray(cached)) {
          transfers.value = cached
          return
        }
      }
      throw error
    } finally {
      loading.value = false
    }
  }

  // The realtime refresh: the same list the page last asked for.
  async function refreshAll() {
    await fetchAll(lastParams)
  }

  async function fetchOne(id) {
    const { data } = await api.get(`/api/v1/transfers/${id}`)
    replace(data)
    await persist()
    return data
  }

  async function createTransfer(payload) {
    if (!isOnline()) {
      const sites = useSitesStore()
      const optimistic = {
        id: -Date.now(),
        code: null,
        status: 'draft',
        from_site_id: payload.from_site_id,
        from_site_name: sites.siteName(payload.from_site_id),
        to_site_id: payload.to_site_id,
        to_site_name: sites.siteName(payload.to_site_id),
        notes: payload.notes || null,
        lines: (payload.lines || []).map(line => ({
          product_id: line.product_id,
          product_name: line.product_name || '',
          sku: line.sku || null,
          quantity: line.quantity,
          packed_quantity: 0,
          received_quantity: 0,
        })),
        items: [],
        _offline_queued: true,
      }
      const data = {
        from_site_id: payload.from_site_id,
        to_site_id: payload.to_site_id,
        notes: payload.notes || null,
        lines: wireLines(payload.lines),
      }
      replace(optimistic)
      await queueMutation({ method: 'post', url: '/api/v1/transfers', data, clientTempId: optimistic.id })
      await persist()
      return optimistic
    }
    const { data } = await api.post('/api/v1/transfers', { ...payload, lines: wireLines(payload.lines) })
    replace(data)
    await persist()
    return data
  }

  async function updateTransfer(id, payload) {
    if (!isOnline()) {
      const current = byId(id)
      if (current) {
        replace({
          ...current,
          notes: 'notes' in payload ? payload.notes : current.notes,
          lines: payload.lines
            ? payload.lines.map(line => {
              const old = current.lines.find(item => item.product_id === line.product_id)
              return { ...(old || { product_name: line.product_name || '', sku: line.sku || null, packed_quantity: 0, received_quantity: 0 }), product_id: line.product_id, quantity: line.quantity }
            })
            : current.lines,
          _offline_queued: true,
        })
      }
      await queueMutation({ method: 'put', url: `/api/v1/transfers/${id}`, data: { ...payload, ...(payload.lines ? { lines: wireLines(payload.lines) } : {}) } })
      await persist()
      return byId(id)
    }
    const { data } = await api.put(`/api/v1/transfers/${id}`, { ...payload, ...(payload.lines ? { lines: wireLines(payload.lines) } : {}) })
    replace(data)
    await persist()
    return data
  }

  // Run one step on a transfer: online it is the server's answer; offline it is queued and the
  // optimistic change below keeps the screen in step until the queue is replayed.
  async function step(id, action, body, optimistic) {
    const url = `/api/v1/transfers/${id}/${action}`
    if (!isOnline()) {
      const current = byId(id)
      if (current) replace({ ...optimistic(current), _offline_queued: true })
      // In order: a shipment must not overtake the packing scans before it.
      await queueMutation({ method: 'post', url, data: body, ordered: true })
      await persist()
      return byId(id)
    }
    const { data } = await api.post(url, body)
    replace(data)
    await persist()
    return data
  }

  const pending = (current, entry) => [...(current._pending || []), entry]

  function pack(id, body) {
    return step(id, 'pack', body, current => {
      if (body.product_id != null && !body.code && body.device_id == null) {
        return {
          ...current,
          status: 'packing',
          lines: current.lines.map(line => (
            line.product_id === body.product_id ? { ...line, packed_quantity: line.packed_quantity + (body.quantity || 0) } : line
          )),
        }
      }
      return { ...current, _pending: pending(current, { action: 'pack', code: body.code || String(body.device_id) }) }
    })
  }

  function receive(id, body) {
    return step(id, 'receive', body, current => {
      if (body.product_id != null && !body.code && body.device_id == null) {
        return {
          ...current,
          lines: current.lines.map(line => (
            line.product_id === body.product_id ? { ...line, received_quantity: line.received_quantity + (body.quantity || 0) } : line
          )),
        }
      }
      return { ...current, _pending: pending(current, { action: 'receive', code: body.code || String(body.device_id) }) }
    })
  }

  const ship = id => step(id, 'ship', undefined, current => ({ ...current, status: 'in_transit' }))
  const cancel = id => step(id, 'cancel', undefined, current => ({ ...current, status: 'cancelled' }))
  // A shipment that arrived short: what has not arrived is written off.
  const closeShort = id => step(id, 'close-short', undefined, current => ({ ...current, status: 'received' }))

  return { transfers, loading, byId, fetchAll, refreshAll, fetchOne, createTransfer, updateTransfer, pack, receive, ship, cancel, closeShort }
})

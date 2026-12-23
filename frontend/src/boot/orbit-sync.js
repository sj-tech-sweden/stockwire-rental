import { Notify } from 'quasar'
import { i18n } from '../i18n'
import { api } from './axios'
import { watchSnapshotOwner } from '../services/offline/snapshot-owner'
import { checkRestore } from '../services/restore'
import { useAuthStore } from '../stores/auth'
import {
  changeHeaders,
  checkBackendReachability,
  flushQueuedMutations,
  initOrbitSync,
  isOnline,
  setBackendReachable,
} from '../services/offline/orbitSync'

export async function flushQueue() {
  // A failed reachability check is otherwise only redone when the browser
  // reports going online, which never happens if the wifi itself stayed up.
  if (!isOnline() && typeof navigator !== 'undefined' && navigator.onLine) {
    await checkBackendReachability({ force: true })
  }
  if (!isOnline()) return
  // Never send changes to data that they weren't made to.
  if (!await checkRestore()) return
  const token = typeof window !== 'undefined' ? window.localStorage.getItem('sw_token') : null
  if (token && !api.defaults.headers.common['Authorization']) {
    api.defaults.headers.common['Authorization'] = `Bearer ${token}`
  }
  const result = await flushQueuedMutations(async (mutation) => {
    const response = await api.request({
      method: mutation.method,
      url: mutation.url,
      data: mutation.data,
      params: mutation.params,
      headers: { ...mutation.headers, ...changeHeaders(mutation.id) },
    })
    throwIfBulkQuantityMissing(mutation, response)
    return response
  })
  // Tell the user once about scans newly refused, not on every flush.
  const fresh = (result?.rejectedIds || []).filter(id => !announcedRejections.has(id))
  fresh.forEach(id => announcedRejections.add(id))
  if (fresh.length) {
    Notify.create({
      type: 'warning',
      message: i18n.global.t('warehouse.packing.offlineScansRejected', { count: fresh.length }),
      timeout: 8000,
    })
  }
  return result
}

const announcedRejections = new Set()

// A scan queued offline for a counted (bulk) product without a quantity books
// nothing: the server only asks how many. Refuse it like any other scan the
// server won't take, so it is set aside and the user is told, not dropped.
export function throwIfBulkQuantityMissing(mutation, response) {
  const url = String(mutation?.url || '')
  if (!url.endsWith('/inventory/scan/process') && !/\/stocktakes\/\d+\/scan$/.test(url)) return
  // A stocktake scan says so in `kind` (it is not an inventory scan response).
  if (url.includes('/stocktakes/')) {
    if (response?.data?.kind !== 'bulk_quantity_required') return
    const error = new Error('Bulk count needs a quantity')
    error.response = {
      status: 409,
      data: {
        detail: `${response.data.product_name || 'This product'} is counted by quantity. Scan it again and enter how many.`,
        message_code: 'bulk_quantity_required',
        message_params: { product: response.data.product_name || '' },
      },
    }
    throw error
  }
  if (response?.data?.message_code !== 'bulk_quantity_required') return
  const error = new Error('Bulk scan needs a quantity')
  error.response = {
    status: 409,
    data: {
      detail: `${response.data.message} Scan it again and enter how many.`,
      message_code: 'bulk_quantity_required',
      message_params: response.data.message_params || {},
    },
  }
  throw error
}

export default async ({ store } = {}) => {
  await initOrbitSync()
  watchSnapshotOwner(useAuthStore(store))

  // Check backend reachability on startup
  await checkBackendReachability()

  await flushQueue()

  if (typeof window !== 'undefined') {
    window.addEventListener('online', async () => {
      // Re-check backend reachability when browser reports online
      await checkBackendReachability()
      void flushQueue()
    })

    window.addEventListener('offline', () => {
      setBackendReachable(false)
    })
  }
}

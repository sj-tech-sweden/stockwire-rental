import { Notify } from 'quasar'
import { i18n } from '../i18n'
import { api } from './axios'
import {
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
  const token = typeof window !== 'undefined' ? window.localStorage.getItem('sw_token') : null
  if (token && !api.defaults.headers.common['Authorization']) {
    api.defaults.headers.common['Authorization'] = `Bearer ${token}`
  }
  const result = await flushQueuedMutations(async (mutation) => {
    return api.request({
      method: mutation.method,
      url: mutation.url,
      data: mutation.data,
      params: mutation.params,
      headers: mutation.headers,
    })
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

export default async () => {
  await initOrbitSync()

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

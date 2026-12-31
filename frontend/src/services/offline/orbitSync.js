import { getApiBaseUrl } from '../../utils/runtime-config'
const DB_NAME = 'stockwire-offline'
const DB_VERSION = 1
const SNAPSHOT_STORE = 'snapshots'
const QUEUE_STORE = 'queue'
const BLOCKED_TEMPORARY_ID_TTL_HOURS = 24

let orbitInitialized = false
let orbitAvailable = false

function openDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION)

    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains(SNAPSHOT_STORE)) {
        db.createObjectStore(SNAPSHOT_STORE, { keyPath: 'key' })
      }
      if (!db.objectStoreNames.contains(QUEUE_STORE)) {
        db.createObjectStore(QUEUE_STORE, { keyPath: 'id' })
      }
    }

    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

async function withStore(storeName, mode, run) {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(storeName, mode)
    const store = tx.objectStore(storeName)
    const result = run(store)
    tx.oncomplete = () => resolve(result)
    tx.onerror = () => reject(tx.error)
    tx.onabort = () => reject(tx.error)
  })
}

function putRequest(store, value) {
  return new Promise((resolve, reject) => {
    const req = store.put(toIndexedDbSafeValue(value))
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

function toIndexedDbSafeValue(value) {
  try {
    return structuredClone(value)
  } catch {
    return toPlainValue(value)
  }
}

function toPlainValue(value, seen = new WeakMap()) {
  if (value === null || value === undefined) return value

  const valueType = typeof value
  if (valueType === 'string' || valueType === 'number' || valueType === 'boolean' || valueType === 'bigint') {
    return value
  }
  if (valueType === 'function' || valueType === 'symbol') {
    return undefined
  }

  if (value instanceof Date) {
    return value.toISOString()
  }

  if (Array.isArray(value)) {
    return value.map(item => toPlainValue(item, seen))
  }

  if (value instanceof Map) {
    const out = {}
    for (const [key, mapValue] of value.entries()) {
      out[String(key)] = toPlainValue(mapValue, seen)
    }
    return out
  }

  if (value instanceof Set) {
    return Array.from(value, item => toPlainValue(item, seen))
  }

  if (value instanceof Error) {
    return {
      name: value.name,
      message: value.message,
      stack: value.stack,
    }
  }

  if (valueType === 'object') {
    if (seen.has(value)) {
      return seen.get(value)
    }

    const out = {}
    seen.set(value, out)

    for (const [key, objectValue] of Object.entries(value)) {
      const normalized = toPlainValue(objectValue, seen)
      if (normalized !== undefined) {
        out[key] = normalized
      }
    }

    return out
  }

  return value
}

function getRequest(store, key) {
  return new Promise((resolve, reject) => {
    const req = store.get(key)
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

function getAllRequest(store) {
  return new Promise((resolve, reject) => {
    const req = store.getAll()
    req.onsuccess = () => resolve(req.result || [])
    req.onerror = () => reject(req.error)
  })
}

function deleteRequest(store, key) {
  return new Promise((resolve, reject) => {
    const req = store.delete(key)
    req.onsuccess = () => resolve(true)
    req.onerror = () => reject(req.error)
  })
}

export async function initOrbitSync() {
  if (orbitInitialized) return orbitAvailable
  orbitInitialized = true

  try {
    const modules = await Promise.all([
      import('@orbit/data'),
      import('@orbit/memory'),
      import('@orbit/indexeddb'),
    ])
    orbitAvailable = modules.every(Boolean)
  } catch {
    orbitAvailable = false
  }

  return orbitAvailable
}

let _backendReachable = true
let _lastCheckTime = 0
const CHECK_INTERVAL_MS = 30000 // Re-check backend reachability every 30 seconds

export function isOnline() {
  if (typeof navigator === 'undefined') return true
  return navigator.onLine && _backendReachable
}

export async function checkBackendReachability({ force = false } = {}) {
  const now = Date.now()
  if (!force && now - _lastCheckTime < CHECK_INTERVAL_MS) {
    return _backendReachable
  }
  _lastCheckTime = now

  try {
    // The API can live on another origin than the app, and only
    // /health/live exists: '/api/v1/health' on the app's own origin either
    // 404s (app seen as offline for good) or hits the SPA fallback (always
    // "reachable", even with the API down).
    const response = await fetch(`${getApiBaseUrl()}/api/v1/health/live`, {
      method: 'GET',
      cache: 'no-store',
      signal: AbortSignal.timeout(5000),
    })
    _backendReachable = response.ok
  } catch {
    _backendReachable = false
  }
  return _backendReachable
}

export function setBackendReachable(reachable) {
  _backendReachable = reachable
}

export async function cacheSnapshot(key, payload) {
  await withStore(SNAPSHOT_STORE, 'readwrite', async (store) => {
    await putRequest(store, {
      key,
      payload,
      updatedAt: new Date().toISOString(),
    })
  })
}

export async function readSnapshot(key) {
  return withStore(SNAPSHOT_STORE, 'readonly', async (store) => {
    const row = await getRequest(store, key)
    return row?.payload ?? null
  })
}

export async function removeSnapshot(key) {
  await withStore(SNAPSHOT_STORE, 'readwrite', async (store) => {
    await deleteRequest(store, key)
  })
}

// The saved copies hold what one user could see, amounts included. Queued changes are kept.
export async function clearSnapshots() {
  await withStore(SNAPSHOT_STORE, 'readwrite', async (store) => {
    store.clear()
  })
}

// Rows queued within the same millisecond keep their queue order on replay.
let queueSequence = 0

// Sent with a change that is kept until it was answered. The server saves a change with the same id
// only once, however often it is sent. (randomUUID needs https, this doesn't.)
export function newChangeId() {
  const random = Array.from(crypto.getRandomValues(new Uint8Array(12)), byte => byte.toString(16).padStart(2, '0')).join('')
  return `${Date.now()}-${random}`
}

export function changeHeaders(id) {
  return { 'X-Change-Id': String(id) }
}

export async function queueMutation(request) {
  const mutation = withCreatedIds(request)
  const conflictPolicy = mutation.conflictPolicy || inferConflictPolicy(mutation)
  const resourceKey = mutation.resourceKey || inferResourceKey(mutation)
  const queued = {
    id: newChangeId(),
    createdAt: new Date().toISOString(),
    seq: (queueSequence += 1),
    conflictPolicy,
    resourceKey,
    ...mutation,
  }

  await withStore(QUEUE_STORE, 'readwrite', async (store) => {
    await putRequest(store, queued)
  })

  return queued
}

export async function listQueuedMutations() {
  return withStore(QUEUE_STORE, 'readonly', async (store) => {
    const rows = await getAllRequest(store)
    return rows.sort((a, b) => (
      String(a.createdAt || '').localeCompare(String(b.createdAt || ''))
      || (Number(a.seq) || 0) - (Number(b.seq) || 0)
    ))
  })
}

export async function removeQueuedMutation(id) {
  await withStore(QUEUE_STORE, 'readwrite', async (store) => {
    await deleteRequest(store, id)
  })
}

export async function clearQueuedMutations() {
  const rows = await listQueuedMutations()
  for (const row of rows) {
    if (row?.id) {
      await removeQueuedMutation(row.id)
    }
  }
}

// After a backup was restored, the queued changes were made to other data. They wait until someone
// has looked at them (HeldChangesBanner).
export async function holdQueuedMutations() {
  await setHeld(row => !row.held, true)
}

export async function releaseHeldMutations() {
  await setHeld(row => row.held, false, { releasedAt: new Date().toISOString() })
}

async function setHeld(match, held, extra = {}) {
  const rows = (await listQueuedMutations()).filter(match)
  await withStore(QUEUE_STORE, 'readwrite', async (store) => {
    for (const row of rows) await putRequest(store, { ...row, held, ...extra })
  })
}

let activeFlush = null

// What was created offline has a temporary id until the server gives it a real one. Remembered after
// the flush, because a page can still show it under the temporary one.
const createdIds = new Map()

// The server's id for something created offline, or the id as it is.
export function realId(id) {
  return createdIds.get(asTemporaryId(id)) ?? id
}

// One flush at a time. Going online, the live connection and a page can all ask for one at the same
// moment; two of them would send every change twice.
export function flushQueuedMutations(executor) {
  if (!isOnline()) return Promise.resolve(emptyFlushResult())
  if (!activeFlush) {
    activeFlush = withFlushLock(() => sendQueuedMutations(executor)).finally(() => {
      activeFlush = null
    })
  }
  return activeFlush
}

function emptyFlushResult() {
  return { flushed: 0, failed: 0, failedIds: [], deferred: 0, deferredIds: [], pruned: 0, prunedIds: [], rejected: 0, rejectedIds: [] }
}

// Other tabs share the queue, so they wait for each other too.
async function withFlushLock(run) {
  const locks = typeof navigator === 'undefined' ? null : navigator.locks
  return locks?.request ? locks.request('stockwire-offline-flush', run) : run()
}

// Sends every saved change, in the order they were made. None is left out in favour of a later one to
// the same address: each holds only the fields, the scan or the counted item it was made for.
async function sendQueuedMutations(executor) {
  const pruneResult = await pruneStaleBlockedQueuedMutations()
  const rows = []
  // Something can be saved while this is sending: go on until there is nothing new.
  const addNewRows = async () => {
    const known = new Set(rows.map(row => row.id))
    const added = (await listQueuedMutations()).filter(row => !row.held && !known.has(row.id))
    rows.push(...added)
    return added.length > 0
  }
  const failedIds = []
  const rejectedIds = []
  const deferredIds = []
  const failedUrls = new Set()
  let flushed = 0

  for (let index = 0; index < rows.length || await addNewRows(); index += 1) {
    const row = rows[index]
    // The server already refused this row; retrying cannot change that.
    if (row?.rejected) {
      rejectedIds.push(row.id)
      continue
    }
    const mutation = withCreatedIds(row)
    if (temporaryIdsIn(mutation).size) {
      deferredIds.push(row.id)
      continue
    }
    // An older edit that waits for a new try must not land on top of this one.
    if (isEdit(mutation) && failedUrls.has(mutation.url)) continue
    try {
      const result = await executor(toRequestMutation(mutation))
      const created = createdBy(row, result?.data)
      if (created.length) {
        for (const [temporaryId, id] of created) createdIds.set(temporaryId, id)
        // Saved in the queue too, so what fails now can be sent later.
        await rewriteQueuedTemporaryIds(row.id)
      }
      await removeQueuedMutation(row.id)
      flushed += 1
    } catch (error) {
      // A scan the server refuses for good (device already out, packing
      // session closed, ...) is set aside with the reason instead of being
      // retried on every flush, and no longer holds up the rows behind it.
      // So is an edit: if it was let through later, it would undo newer ones.
      // And a change that the server may have saved before it was interrupted: someone has to look.
      if (isMaybeSaved(error) || ((isScanMutation(mutation) || isEdit(mutation)) && isFinalRejection(error))) {
        await markQueuedMutationRejected(mutation, error)
        rejectedIds.push(row.id)
        continue
      }
      failedIds.push(row.id)
      // Ordered rows (such as packing scans) must not be overtaken by later rows.
      if (mutation.ordered || Number(error?.response?.status || 0) === 401) break
      if (isEdit(mutation)) failedUrls.add(mutation.url)
    }
  }

  return {
    flushed,
    failed: failedIds.length,
    failedIds,
    deferred: deferredIds.length,
    deferredIds,
    pruned: pruneResult.pruned,
    prunedIds: pruneResult.prunedIds,
    rejected: rejectedIds.length,
    rejectedIds,
  }
}

function isEdit(mutation) {
  return ['put', 'patch', 'delete'].includes(String(mutation?.method || '').toLowerCase())
}

const SCAN_URLS = [/^\/api\/v1\/inventory\/scan\/process$/, /^\/api\/v1\/warehouse\/packing\/sessions\/\d+\/scans$/]

// Counts in a stocktake (scans, device ticks, quantities, undo) are scans too:
// one the server refuses for good (the count was finished or cancelled on
// another phone) is set aside instead of holding up the queue behind it.
const STOCKTAKE_COUNT_URL = /^\/api\/v1\/stocktakes\/\d+\/(scan|devices|devices\/\d+|quantities)$/

// So are the steps of a transfer order: packing into one that was shipped or
// cancelled in the meantime will never succeed.
const TRANSFER_STEP_URL = /^\/api\/v1\/transfers\/\d+\/(pack|receive|ship|cancel|close-short)$/

// And receiving an order: a serial number that is already used stays used.
const RECEIVE_URL = /^\/api\/v1\/purchasing\/purchase-orders\/\d+\/receive$/

// Moving or naming a category or a location that is gone, or moving it to where it can't be, fails every time too.
const TREE_STEP_URL = /^\/api\/v1\/inventory\/(categories\/\d+\/(move|translations)|zones\/\d+\/move)$/

export function isScanMutation(mutation) {
  const method = String(mutation?.method || '').toLowerCase()
  const url = String(mutation?.url || '')
  if (STOCKTAKE_COUNT_URL.test(url)) return ['post', 'put', 'delete'].includes(method)
  return method === 'post' && [...SCAN_URLS, TRANSFER_STEP_URL, RECEIVE_URL, TREE_STEP_URL].some(pattern => pattern.test(url))
}

// A client error the same request will always get again. Not: no response,
// 5xx, auth (401), timeouts and rate limits, or "retry shortly".
export function isFinalRejection(error) {
  const status = Number(error?.response?.status || 0)
  if (status < 400 || status >= 500) return false
  if ([401, 408, 425, 429].includes(status)) return false
  const detail = error?.response?.data?.detail
  return !/retry/i.test(typeof detail === 'string' ? detail : '')
}

function isMaybeSaved(error) {
  return error?.response?.data?.message_code === 'maybe_saved'
}

async function markQueuedMutationRejected(row, error) {
  const detail = error?.response?.data?.detail
  await withStore(QUEUE_STORE, 'readwrite', async (store) => {
    await putRequest(store, {
      ...row,
      rejected: {
        status: Number(error?.response?.status || 0),
        detail: typeof detail === 'string' ? detail : (detail?.message || ''),
        at: new Date().toISOString(),
        maybeSaved: isMaybeSaved(error),
      },
    })
  })
}

// Tries what the server refused once more, when someone asks for it.
export async function retryRejectedMutations() {
  const rows = (await listQueuedMutations()).filter(row => row.rejected)
  await withStore(QUEUE_STORE, 'readwrite', async (store) => {
    for (const { rejected, ...row } of rows) {
      if (rejected.maybeSaved) {
        // Someone looked and wants it sent: as a new change, or the server would ask again.
        await deleteRequest(store, row.id)
        row.id = newChangeId()
      }
      await putRequest(store, row)
    }
  })
}

// Removes changes to something that was created offline and never reached the server. As long as its
// creation waits in the queue, however long the device was offline, they are kept.
export async function pruneStaleBlockedQueuedMutations({ maxAgeHours = BLOCKED_TEMPORARY_ID_TTL_HOURS } = {}) {
  const rows = await listQueuedMutations()
  const maxAgeMs = Math.max(Number(maxAgeHours || 0), 0) * 60 * 60 * 1000
  const cutoff = Date.now() - maxAgeMs
  const waiting = new Set(rows.flatMap(temporaryIdsOf))
  const prunedIds = []

  for (const row of rows) {
    if (!row?.id || row.held) continue
    if (![...temporaryIdsIn(row)].some(id => !waiting.has(id))) continue
    const createdAtMs = toTimestamp(row.releasedAt || row.createdAt)
    if (createdAtMs == null || createdAtMs > cutoff) continue
    await removeQueuedMutation(row.id)
    prunedIds.push(row.id)
  }

  return { pruned: prunedIds.length, prunedIds }
}

// Temporary ids are the negative time in milliseconds (-Date.now()), so they can't be mistaken for
// another negative number.
function asTemporaryId(value) {
  const number = typeof value === 'number' || (typeof value === 'string' && /^-\d+$/.test(value)) ? Number(value) : 0
  return Number.isInteger(number) && number <= -1e12 ? number : null
}

// The temporary ids of what a queued request creates.
function temporaryIdsOf(row) {
  return [row?.clientTempId, row?.meta?.tempDefectId, ...(row?.clientTempIds || [])]
    .map(asTemporaryId)
    .filter(id => id != null)
}

// Pairs of a temporary id and the one the server gave. A request that creates several answers with a
// list in the same order, or names each one by the `temp_id` it had in the request.
function createdBy(row, data) {
  const ids = temporaryIdsOf(row)
  const rows = Array.isArray(data?.created)
    ? (row?.data?.create || []).map(item => data.created.find(made => made.temp_id === item.temp_id))
    : Array.isArray(data) ? data : [data]
  if (ids.length !== rows.length) return []
  // A packing session is answered with its whole snapshot.
  return ids.map((id, index) => [id, rows[index]?.id ?? rows[index]?.session?.id]).filter(([, id]) => typeof id === 'number')
}

function mapValues(value, change) {
  if (Array.isArray(value)) return value.map(item => mapValues(item, change))
  if (value && typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype) {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, mapValues(item, change)]))
  }
  return change(value)
}

function mapTemporaryIds(row, change) {
  const swap = (value) => {
    const id = asTemporaryId(value)
    const next = id == null ? undefined : change(id)
    if (next === undefined) return value
    return typeof value === 'string' ? String(next) : next
  }
  return {
    ...row,
    url: String(row?.url || '').split('/').map(swap).join('/'),
    data: mapValues(row?.data, swap),
    params: mapValues(row?.params, swap),
  }
}

export function withCreatedIds(row) {
  if (!createdIds.size) return row
  return mapTemporaryIds(row, id => createdIds.get(id))
}

function temporaryIdsIn(row) {
  const ids = new Set()
  mapTemporaryIds(row, (id) => { ids.add(id) })
  return ids
}

async function rewriteQueuedTemporaryIds(skipId) {
  const rows = (await listQueuedMutations())
    .filter(row => row?.id && row.id !== skipId && [...temporaryIdsIn(row)].some(id => createdIds.has(id)))
  if (!rows.length) return
  await withStore(QUEUE_STORE, 'readwrite', async (store) => {
    for (const row of rows) await putRequest(store, withCreatedIds(row))
  })
}

// Multipart rows (e.g. queued defect photos) store their fields, including the
// File/Blob, as plain data because FormData cannot be kept in IndexedDB.
function toRequestMutation(mutation) {
  if (!mutation?.multipart || !mutation.data || typeof mutation.data !== 'object') return mutation
  const form = new FormData()
  for (const [key, value] of Object.entries(mutation.data)) {
    if (value == null) continue
    if (typeof Blob !== 'undefined' && value instanceof Blob) {
      form.append(key, value, value.name || mutation.fileName || 'upload')
    } else {
      form.append(key, String(value))
    }
  }
  const { multipart: _multipart, ...rest } = mutation
  return { ...rest, data: form }
}

function toTimestamp(value) {
  if (!value) return null
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return null
  return parsed.getTime()
}

function inferResourceKey(mutation) {
  return String(mutation?.url || '')
}

function inferConflictPolicy(mutation) {
  const method = String(mutation?.method || '').toLowerCase()
  const url = String(mutation?.url || '')

  if (method === 'post') return 'guarded'
  if (!url) return 'lww'
  if (url.includes('/api/v1/custom-fields/values/')) return 'merge'
  if (url.includes('/api/v1/settings/')) return 'guarded'
  return 'lww'
}

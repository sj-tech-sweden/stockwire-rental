export function isRentalProduct(product) {
  return Boolean(product?.is_rental_product) || String(product?.product_type || '').toLowerCase() === 'rental'
}

export function isVisibleRequirementRow(row) {
  return Number(row?.quantity_required || 0) > 0 || Number(row?.quantity_picked || 0) > 0
}

export function filterRequirementSourceProducts(products = [], { includeRentalProducts = false } = {}) {
  return products.filter(product => includeRentalProducts || !isRentalProduct(product))
}

function normalizeRequirementId(value) {
  if (value === undefined || value === null || value === '') return null
  if (typeof value === 'number' && Number.isNaN(value)) return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function normalizeRequirementPrice(value) {
  return value === undefined || value === null || value === '' || Number.isNaN(Number(value))
    ? null
    : Number(value)
}

export function toJobRequirementPayload(item = {}) {
  return {
    product_id: normalizeRequirementId(item.product_id),
    vendor_product_id: normalizeRequirementId(item.vendor_product_id),
    unit_price: normalizeRequirementPrice(item.unit_price),
    quantity_required: Number(item.quantity_required || 0),
    quantity_picked: Number(item.quantity_picked || 0),
    notes: item.notes || null,
    is_scannable: item.is_scannable !== false,
  }
}

function requirementKey(payload) {
  if (payload.product_id == null && payload.vendor_product_id == null) return null
  return payload.product_id ?? `vp:${payload.vendor_product_id}`
}

function toIdSet(ids) {
  // Negative ids are temporary ids of rows saved offline; they are unique in the
  // store too, so a row added and then removed offline stays removed.
  return new Set([...(ids || [])].map(Number).filter(id => Number.isFinite(id) && id !== 0))
}

/**
 * Store requirements for the job that the editor loaded (their id is in
 * `knownIds`) but no longer has in its local rows: the user removed them.
 */
export function removedRequirements(localRows, storeRequirements, jobId, toPayload, knownIds = []) {
  const known = toIdSet(knownIds)
  if (!known.size) return []
  const localKeys = new Set(localRows.map(row => requirementKey(toPayload(row))).filter(key => key != null))
  return storeRequirements.filter(req => (
    req.job_id === jobId
    && known.has(Number(req.id))
    && !localKeys.has(requirementKey(toPayload(req)))
  ))
}

/**
 * Build the complete requirement list a bulk save must send.
 *
 * The bulk endpoint deletes every row it does not receive. A page opened before
 * Stagewire (or another tab) pushed a requirement has that row in the shared store
 * but not in its local editable rows, so it would otherwise be deleted on save.
 * Local rows are added first so an editor's changes win on a matching product or
 * vendor-product key over a stale store row.
 *
 * `knownIds` are the requirement ids the editor loaded. A store row with one of
 * those ids that is missing from the local rows was removed by the user, so it
 * must not be added back (issue #941); only rows the editor never saw are kept.
 */
export function requirementsForBulkSave(localRows, storeRequirements, jobId, toPayload, knownIds = []) {
  const removedIds = new Set(
    removedRequirements(localRows, storeRequirements, jobId, toPayload, knownIds).map(req => Number(req.id)),
  )
  const byKey = new Map()
  const add = (row) => {
    const payload = toPayload(row)
    const key = requirementKey(payload)
    if (key == null) return
    if (!byKey.has(key)) byKey.set(key, payload)
  }
  for (const row of localRows) add(row)
  for (const req of storeRequirements) {
    if (req.job_id !== jobId) continue
    if (removedIds.has(Number(req.id))) continue
    add(req)
  }
  return [...byKey.values()]
}

/**
 * Optimistic job requirement rows for a bulk save made while offline, mirroring
 * what the bulk endpoint will do on replay (#946):
 * - rows matching an existing requirement (same product / vendor-product key)
 *   keep that requirement's id, so editors still recognise them as loaded;
 * - new rows get a unique temporary negative id;
 * - integration-owned (`source: 'external'`) rows that were not sent are kept,
 *   because the server never deletes those on a bulk save.
 */
export function offlineBulkRequirementRows(storeRequirements, items, jobId, now = Date.now()) {
  const jobRows = storeRequirements.filter(req => req.job_id === jobId)
  const existingByKey = new Map()
  for (const req of jobRows) {
    const key = requirementKey(toJobRequirementPayload(req))
    if (key != null && !existingByKey.has(key)) existingByKey.set(key, req)
  }
  const sentKeys = new Set()
  const rows = items.map((item, idx) => {
    const key = requirementKey(item)
    if (key != null) sentKeys.add(key)
    const existing = key != null ? existingByKey.get(key) : null
    return existing
      ? { ...existing, ...item, _offline_queued: true }
      : { id: -(now + idx), job_id: jobId, source: 'manual', ...item, _offline_queued: true }
  })
  const keptExternal = jobRows.filter(req => (
    req.source === 'external' && !sentKeys.has(requirementKey(toJobRequirementPayload(req)))
  ))
  return [...rows, ...keptExternal]
}

// While a requirement edit is pending on the job page, bring in what scans
// changed meanwhile without touching the edit: each local line takes the
// server's picked count, and lines a scan added (picked, unknown locally) are
// returned so the page can show them. Mutates the local rows' picked counts.
export function mergeScannedProgress(localRows, serverRows) {
  const key = row => `${row.product_id ?? ''}:${row.vendor_product_id ?? ''}`
  const serverByKey = new Map(serverRows.map(req => [key(req), req]))
  const localKeys = new Set()
  for (const row of localRows) {
    localKeys.add(key(row))
    const server = serverByKey.get(key(row))
    if (server) row.quantity_picked = Number(server.quantity_picked || 0)
  }
  return serverRows
    .filter(req => !localKeys.has(key(req)) && Number(req.quantity_picked || 0) > 0)
    .map(req => ({
      id: req.id,
      product_id: req.product_id,
      vendor_product_id: req.vendor_product_id ?? null,
      unit_price: req.unit_price ?? null,
      quantity_required: req.quantity_required,
      quantity_picked: req.quantity_picked,
      is_scannable: req.is_scannable !== false,
      notes: req.notes || null,
    }))
}

// Nothing new goes out on a job in these states; gear can still come back.
export const CLOSED_JOB_STATUSES = ['cancelled', 'completed']

export function isClosedJob(job) {
  return CLOSED_JOB_STATUSES.includes(String(job?.status || '').toLowerCase())
}

// Items (devices and rental units) still out on a job: scanning out raises a
// line's picked count and scanning in lowers it again.
export function unitsOutOnJob(requirements = [], jobId) {
  return requirements
    .filter(req => req.job_id === jobId)
    .reduce((sum, req) => sum + Math.max(Number(req.quantity_picked || 0), 0), 0)
}

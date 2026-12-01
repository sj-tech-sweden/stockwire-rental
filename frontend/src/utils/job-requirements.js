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

/**
 * Build the complete requirement list a bulk save must send.
 *
 * The bulk endpoint deletes every row it does not receive. A page opened before
 * Stagewire (or another tab) pushed a requirement has that row in the shared store
 * but not in its local editable rows, so it would otherwise be deleted on save.
 * Local rows are added first so an editor's changes win on a matching product or
 * vendor-product key over a stale store row.
 */
export function requirementsForBulkSave(localRows, storeRequirements, jobId, toPayload) {
  const byKey = new Map()
  const add = (row) => {
    const payload = toPayload(row)
    if (payload.product_id == null && payload.vendor_product_id == null) return
    const key = payload.product_id ?? `vp:${payload.vendor_product_id}`
    if (!byKey.has(key)) byKey.set(key, payload)
  }
  for (const row of localRows) add(row)
  for (const req of storeRequirements) {
    if (req.job_id !== jobId) continue
    add(req)
  }
  return [...byKey.values()]
}

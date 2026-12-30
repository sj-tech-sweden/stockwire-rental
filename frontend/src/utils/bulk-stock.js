// Bulk (quantity-tracked) stock: products counted by quantity instead of one
// device per unit. The server keeps units on the shelf per location and units
// out per job; see backend/app/domain/inventory/bulk_stock.py.

export const TRACKING_MODES = ['serialized', 'bulk']

// Product types that can be counted by quantity. A consumable always is.
export const BULK_PRODUCT_TYPES = ['equipment', 'accessory', 'consumable']

export function isBulkProduct(product) {
  return product?.tracking_mode === 'bulk'
}

// The tracking mode a product form should hold after its type changes.
export function trackingModeForType(productType, current, isRentalProduct = false) {
  if (productType === 'consumable') return 'bulk'
  if (isRentalProduct || !BULK_PRODUCT_TYPES.includes(productType)) return 'serialized'
  return current || 'serialized'
}

// A bulk product whose barcode or SKU is the scanned code (for asking the
// quantity before queueing an offline scan; the server also matches bins).
export function findBulkProductByCode(products, code) {
  const needle = String(code || '').trim()
  if (!needle) return null
  const matches = (products || []).filter(product => isBulkProduct(product) && (product.barcode === needle || product.sku === needle))
  if (matches.length === 1) return matches[0]
  return matches.find(product => product.sku === needle) || null
}

// A scan of a bulk product without a quantity comes back asking for one.
export function needsBulkQuantity(response) {
  return response?.message_code === 'bulk_quantity_required' || response?.result === 'needs_quantity'
}

// --- Owners -------------------------------------------------------------------
// The server lists `owners` ([{ owner_crew_id, owner_name, quantity }]) only when units of a
// product have an owner of their own. In a request 0 is the product's own owner, and that is also
// how units that nobody owns are chosen.

export const PRODUCT_OWNER = 0

// The product owner's units are chosen with 0, so a choice also means them when the product has got
// another owner since the list was read.
export const ownerValue = row => (row?.is_product_owner ? PRODUCT_OWNER : row?.owner_crew_id ?? PRODUCT_OWNER)

// Adds the product's own owner to a list without them, to choose for units found somewhere new.
export function withProductOwner(owners, product) {
  if (!owners.length || owners.some(row => ownerValue(row) === PRODUCT_OWNER)) return owners
  return [...owners, {
    owner_crew_id: product?.owner_crew_id ?? null, owner_name: product?.owner?.name ?? null, is_product_owner: true, quantity: 0,
  }]
}

// Everybody known to own units of a product, on the shelf or out on a job.
export const ownersInStock = stock => ownersInLevels([...(stock?.levels || []), ...(stock?.out_on_jobs || [])])

// What the server says when a scan needs a quantity, from the stock that was read before.
export function stockForQuantity(stock, action, jobRow) {
  const levels = stock?.levels || []
  return {
    on_hand: stock?.on_hand ?? null,
    stock_levels: levels,
    owners: action === 'job_in' ? jobRow?.owners || [] : ownersInLevels(levels),
  }
}

// Whose units there are in one location, or in all of them.
export function ownersInLevels(levels, zoneId = null) {
  const totals = new Map()
  for (const level of levels || []) {
    if (zoneId != null && level.zone_id !== zoneId) continue
    for (const row of level.owners || []) {
      const total = totals.get(ownerValue(row)) || { ...row, quantity: 0 }
      totals.set(ownerValue(row), { ...total, quantity: total.quantity + row.quantity })
    }
  }
  return [...totals.values()].sort((a, b) => b.quantity - a.quantity)
}

export function ownerOptions(t, owners) {
  return (owners || []).map(row => ({
    label: `${row.owner_name || t('inventory.noOwner')} (${row.quantity})`,
    value: ownerValue(row),
  }))
}

// "Ann: 40 · Bo: 20", or nothing when the product has one owner.
export function ownersText(t, owners) {
  return (owners || []).map(row => `${row.owner_name || t('inventory.noOwner')}: ${row.quantity}`).join(' · ')
}

function withOwner(owners, owner, delta, context) {
  const next = owners.map(row => ({ ...row }))
  let row = next.find(item => ownerValue(item) === owner)
  if (!row) {
    const id = owner || context.productOwner || null
    row = { owner_crew_id: id, owner_name: context.names.get(id) || null, is_product_owner: owner === PRODUCT_OWNER, quantity: 0 }
    next.push(row)
  }
  row.quantity = Math.max(row.quantity + delta, 0)
  return next.filter(item => item.quantity > 0)
}

function zoneName(zones, zoneId) {
  return (zones || []).find(zone => zone.id === zoneId)?.name || ''
}

function withLevel(levels, zoneId, delta, owner, context) {
  const next = levels.map(level => ({ ...level }))
  let level = next.find(item => item.zone_id === zoneId)
  if (!level) {
    level = { zone_id: zoneId, zone_name: zoneName(context.zones, zoneId), zone_code: null, on_hand: 0 }
    next.push(level)
  }
  // Like the server, list the owners everywhere as soon as units have one of their own. A
  // location without a list holds the product owner's units.
  if (owner !== PRODUCT_OWNER || next.some(item => item.owners?.length)) {
    for (const item of next) {
      if (!item.owners?.length) item.owners = withOwner([], PRODUCT_OWNER, item.on_hand, context)
    }
    level.owners = withOwner(level.owners, owner, delta, context)
  }
  level.on_hand = Math.max(level.on_hand + delta, 0)
  return next.filter(item => item.on_hand > 0).sort((a, b) => b.on_hand - a.on_hand)
}

// The stock a queued (offline) change will leave, so the UI can show it before
// the server confirms. Mirrors receive / count / move / change-owner in bulk_stock.py.
// `crew` names the owners: [{ id, name }]; `productOwner` is the id of the product's own owner.
export function applyStockChangeLocally(stock, kind, payload, { zones = [], crew = [], productOwner = null } = {}) {
  let levels = stock.levels || []
  const quantity = Number(payload.quantity) || 0
  const context = {
    zones: zones || [],
    names: new Map((crew || []).map(member => [member.id, member.name])),
    productOwner,
  }
  const chosen = owner => (owner == null || owner === productOwner ? PRODUCT_OWNER : owner)
  const unitsIn = (zoneId, owner) => {
    const level = levels.find(item => item.zone_id === zoneId)
    if (!level?.owners?.length) return owner === PRODUCT_OWNER ? level?.on_hand || 0 : 0
    return level.owners.find(row => ownerValue(row) === owner)?.quantity || 0
  }
  // Without a choice the units are the only owner's here.
  const whose = (zoneId, owner) => {
    const here = ownersInLevels(levels, zoneId)
    return owner == null && here.length ? ownerValue(here[0]) : chosen(owner)
  }
  const change = (zoneId, delta, owner) => { levels = withLevel(levels, zoneId, delta, owner, context) }

  if (kind === 'receive') {
    change(payload.zone_id, quantity, chosen(payload.owner_crew_id))
  } else if (kind === 'count') {
    const owner = whose(payload.zone_id, payload.owner_crew_id)
    change(payload.zone_id, (Number(payload.counted) || 0) - unitsIn(payload.zone_id, owner), owner)
  } else if (kind === 'move') {
    const owner = whose(payload.from_zone_id, payload.owner_crew_id)
    const moved = Math.min(quantity, unitsIn(payload.from_zone_id, owner))
    change(payload.from_zone_id, -moved, owner)
    change(payload.to_zone_id, moved, owner)
  } else if (kind === 'change-owner') {
    const owner = whose(payload.zone_id, payload.from_owner_crew_id)
    const given = Math.min(quantity, unitsIn(payload.zone_id, owner))
    change(payload.zone_id, -given, owner)
    change(payload.zone_id, given, chosen(payload.to_owner_crew_id))
  }
  return {
    ...stock,
    levels,
    on_hand: levels.reduce((sum, level) => sum + level.on_hand, 0),
  }
}

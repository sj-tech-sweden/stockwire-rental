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
// The units of a product in one location have one `owner` ({ owner_crew_id, owner_name, quantity }),
// and the units out on a job have a list of `owners`. The server sends them only when units of the
// product have an owner of their own. In a request 0 is the product's own owner, and that is also
// how units that nobody owns are chosen.

export const PRODUCT_OWNER = 0

// The product owner's units are chosen with 0, so a choice also means them when the product has got
// another owner since the list was read.
export const ownerValue = row => (row?.is_product_owner ? PRODUCT_OWNER : row?.owner_crew_id ?? PRODUCT_OWNER)

// Everybody known to own units of a product, to choose for units found somewhere new. Empty when
// they are all its owner's. The products are kept for offline use, with their owners.
export function ownersOfProduct(product) {
  const others = (product?.stock_owners || []).filter(row => row.id !== product.owner_crew_id)
  if (!others.length) return []
  return [
    { owner_crew_id: product.owner_crew_id ?? null, owner_name: product.owner?.name ?? null, is_product_owner: true },
    ...others.map(row => ({ owner_crew_id: row.id, owner_name: row.name })),
  ]
}

// What the server says when a scan needs a quantity, from the stock that was read before.
export function stockForQuantity(stock, action, jobRow) {
  const levels = stock?.levels || []
  return {
    on_hand: stock?.on_hand ?? null,
    stock_levels: levels,
    owners: action === 'job_in' ? jobRow?.owners || [] : ownersInLevels(levels),
  }
}

// Whose units there are in one location, or in all of them. Also for the jobs they are out on.
export function ownersInLevels(levels, zoneId = null) {
  const totals = new Map()
  for (const level of levels || []) {
    if (zoneId != null && level.zone_id !== zoneId) continue
    for (const row of level.owners || (level.owner ? [level.owner] : [])) {
      const total = totals.get(ownerValue(row)) || { ...row, quantity: 0 }
      totals.set(ownerValue(row), { ...total, quantity: total.quantity + row.quantity })
    }
  }
  return [...totals.values()].sort((a, b) => b.quantity - a.quantity)
}

export function ownerOptions(t, owners) {
  return (owners || []).map(row => ({
    label: `${row.owner_name || t('inventory.noOwner')}${row.quantity == null ? '' : ` (${row.quantity})`}`,
    value: ownerValue(row),
  }))
}

// "Ann: 40 · Bo: 20", or nothing when the product has one owner.
export function ownersText(t, owners) {
  return (owners || []).map(row => `${row.owner_name || t('inventory.noOwner')}: ${row.quantity}`).join(' · ')
}

function zoneName(zones, zoneId) {
  return (zones || []).find(zone => zone.id === zoneId)?.name || ''
}

// The stock a queued (offline) change will leave, so the UI can show it before
// the server confirms. Mirrors receive / count / move / change-owner in bulk_stock.py.
// `crew` names the owners: [{ id, name }]; `productOwner` is the id of the product's own owner.
export function applyStockChangeLocally(stock, kind, payload, { zones = [], crew = [], productOwner = null } = {}) {
  const levels = (stock.levels || []).map(level => ({ ...level }))
  const quantity = Number(payload.quantity) || 0
  const ownerRow = owner => {
    const id = owner || productOwner || null
    return {
      owner_crew_id: id,
      owner_name: (crew || []).find(member => member.id === id)?.name || null,
      is_product_owner: !owner || owner === productOwner,
    }
  }
  const at = zoneId => {
    let level = levels.find(item => item.zone_id === zoneId)
    if (!level) {
      level = { zone_id: zoneId, zone_name: zoneName(zones, zoneId), zone_code: null, on_hand: 0 }
      levels.push(level)
    }
    return level
  }
  // Units that come to an empty location bring their owner. Others join the owner there.
  const add = (zoneId, units, owner) => {
    const level = at(zoneId)
    if (!level.on_hand) level.owner = owner
    level.on_hand += units
  }

  if (kind === 'receive') {
    add(payload.zone_id, quantity, ownerRow(payload.owner_crew_id))
  } else if (kind === 'count') {
    const level = at(payload.zone_id)
    add(payload.zone_id, (Number(payload.counted) || 0) - level.on_hand, ownerRow(payload.owner_crew_id))
  } else if (kind === 'move') {
    const from = at(payload.from_zone_id)
    const moved = Math.min(quantity, from.on_hand)
    from.on_hand -= moved
    if (moved) add(payload.to_zone_id, moved, from.owner || ownerRow(null))
  } else if (kind === 'change-owner') {
    at(payload.zone_id).owner = ownerRow(payload.owner_crew_id)
  }
  // Like the server, name the owners only when units have one of their own.
  const showOwners = (stock.levels || []).some(level => level.owner) || levels.some(level => level.owner && !level.owner.is_product_owner)
  const left = levels
    .filter(level => level.on_hand > 0)
    .map(level => ({ ...level, owner: showOwners ? { ...(level.owner || ownerRow(null)), quantity: level.on_hand } : null }))
    .sort((a, b) => b.on_hand - a.on_hand)
  return { ...stock, levels: left, on_hand: left.reduce((sum, level) => sum + level.on_hand, 0) }
}

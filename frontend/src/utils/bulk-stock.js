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

function zoneName(zones, zoneId) {
  return (zones || []).find(zone => zone.id === zoneId)?.name || ''
}

function withLevel(levels, zoneId, delta, zones) {
  const next = levels.map(level => ({ ...level }))
  let level = next.find(item => item.zone_id === zoneId)
  if (!level) {
    level = { zone_id: zoneId, zone_name: zoneName(zones, zoneId), zone_code: null, on_hand: 0 }
    next.push(level)
  }
  level.on_hand = Math.max(level.on_hand + delta, 0)
  return next.filter(item => item.on_hand > 0).sort((a, b) => b.on_hand - a.on_hand)
}

// The stock a queued (offline) change will leave, so the UI can show it before
// the server confirms. Mirrors receive / count / move in bulk_stock.py.
export function applyStockChangeLocally(stock, kind, payload, zones = []) {
  let levels = stock.levels || []
  const quantity = Number(payload.quantity) || 0
  if (kind === 'receive') {
    levels = withLevel(levels, payload.zone_id, quantity, zones)
  } else if (kind === 'count') {
    const current = levels.find(level => level.zone_id === payload.zone_id)?.on_hand || 0
    levels = withLevel(levels, payload.zone_id, (Number(payload.counted) || 0) - current, zones)
  } else if (kind === 'move') {
    const available = levels.find(level => level.zone_id === payload.from_zone_id)?.on_hand || 0
    const moved = Math.min(quantity, available)
    levels = withLevel(withLevel(levels, payload.from_zone_id, -moved, zones), payload.to_zone_id, moved, zones)
  }
  return {
    ...stock,
    levels,
    on_hand: levels.reduce((sum, level) => sum + level.on_hand, 0),
  }
}

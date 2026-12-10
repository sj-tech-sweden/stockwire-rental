// Pricing for job requirement lines, shared by the job page summary and the
// quote builder so the two never disagree (the PDF quote in
// backend/app/services/pdf_service.py follows the same rules).
//
// Product prices arrive from the API as decimal strings ("0.00"), so never
// chain them with `||`/`??`: "0.00" is truthy and not nullish.
// `daily_rate` is the client price. `rental_price` is the supplier price for
// sub-rented products (PRICE2 for imports) and is never charged to the client.

function hasPrice(value) {
  return value !== null && value !== undefined && value !== ''
}

export function productClientRate(product) {
  return Number(product?.daily_rate) || 0
}

export function quoteMarkupFactor(settings) {
  return 1 + (Number(settings?.default_markup_pct) || 0) / 100
}

// Purchase lines (vendor catalog items) are bought once: the line's own price,
// otherwise vendor cost plus the default markup. Rental lines (own or
// sub-rented products) are per day: the line's own price, otherwise the
// product's client price.
export function requirementLine(req, { product = null, vendorProduct = null, rentalDays = 1, markupFactor = 1 } = {}) {
  const quantity = Math.max(0, Number(req?.quantity_required) || 0)
  const ownPrice = hasPrice(req?.unit_price) ? Number(req.unit_price) || 0 : null
  if (req?.vendor_product_id) {
    const unitPrice = ownPrice ?? (Number(vendorProduct?.unit_cost) || 0) * markupFactor
    return { source: 'purchase', unitPrice, quantity, lineTotal: unitPrice * quantity }
  }
  const unitPrice = ownPrice ?? productClientRate(product)
  return { source: 'rental', unitPrice, quantity, lineTotal: unitPrice * rentalDays * quantity }
}

// Totals for the job page. Weight, volume and replacement cost come from the
// products on the job (own and sub-rented); the price sums every line.
export function summarizeRequirements(rows, { productById, vendorProductById, rentalDays = 1, markupFactor = 1 } = {}) {
  const totals = { weightKg: 0, volumeM3: 0, replacementCost: 0, projectedPrice: 0 }
  for (const row of rows || []) {
    const product = row?.product_id ? productById?.get(row.product_id) || null : null
    const vendorProduct = row?.vendor_product_id ? vendorProductById?.get(row.vendor_product_id) || null : null
    const line = requirementLine(row, { product, vendorProduct, rentalDays, markupFactor })
    if (line.quantity <= 0) continue
    totals.projectedPrice += line.lineTotal
    if (!product || row.vendor_product_id) continue
    const qty = line.quantity
    totals.weightKg += (Number(product.weight_kg) || 0) * qty
    totals.volumeM3 += ((Number(product.height_cm) || 0) * (Number(product.width_cm) || 0) * (Number(product.depth_cm) || 0) / 1000000) * qty
    totals.replacementCost += (Number(product.replace_cost) || 0) * qty
  }
  return totals
}

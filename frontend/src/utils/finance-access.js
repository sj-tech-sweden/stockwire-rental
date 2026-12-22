// Table columns that show amounts. The server sends null for these to users who may not see
// money, so the column is left out instead of showing empty cells.
const MONEY_COLUMNS = new Set([
  'sales_price', 'invoice_paid', 'daily_rate', 'rental_price', 'replace_cost', 'unit_cost', 'line_total', 'grand_total_base',
  // Warehouse reports
  'purchasePrice', 'value', 'lostValue', 'foundValue', 'netValue', 'cost', 'costPerDevice',
])

export function columnsFor(columns, canSeeFinances) {
  return canSeeFinances ? columns : columns.filter(column => !MONEY_COLUMNS.has(column.name))
}

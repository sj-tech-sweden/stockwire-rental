// How wide the columns of DataTable are, by their name, so that a date is as wide in every table. See columns.js in
// @sj-tech-sweden/ui for what the numbers mean. A column in a page can set its own, which wins.
const fixed = width => ({ width, grow: 0 })
const group = (size, ...names) => Object.fromEntries(names.map(name => [name, size]))

const SIZES = {
  ...group({ min: 170, grow: 3 }, 'name', 'full_name', 'title', 'message'),
  ...group({ min: 130, grow: 2 }, 'description', 'notes', 'error_message', 'url', 'product', 'product_name', 'company',
    'company_name', 'customer_name', 'contact_person', 'contact_person_name', 'venue_name', 'project_name', 'supplier_name', 'address', 'email'),
  ...group({ min: 145, grow: 1 }, 'job_code', 'sku', 'asset_tag', 'serial_number', 'location', 'location_zone_id'),
  ...group(fixed(150), 'phone'),
  ...group({ min: 140 }, 'transaction_type', 'vendor'),
  ...group(fixed(75), 'id'),
  ...group(fixed(100), 'is_active', 'currency', 'in_store_devices', 'on_site_devices', 'damaged_devices', 'total_devices', 'usage_hours', 'job_count'),
  ...group(fixed(120), 'start_date', 'end_date', 'due_date', 'action', 'created_at', 'amount', 'daily_rate', 'rental_price', 'replace_cost', 'sales_price'),
  ...group(fixed(135), 'status', 'severity', 'condition', 'scheduled_date', 'completed_date', 'expected_delivery_date'),
  // With a time
  ...group(fixed(200), 'transaction_date', 'updated_at', 'last_seen', 'last_synced_at', 'createdAt'),
}

const OTHERS = { min: 100 }

/**
 * The columns with a width for each. For the column with the buttons of a row, `buttons` is how many small round buttons
 * it has at most: { name: 'actions', buttons: 3 }.
 */
export const withSizes = columns => columns.map(({ buttons, ...column }) => ({
  ...(buttons ? fixed(40 + buttons * 37) : OTHERS),
  ...SIZES[column.name],
  ...column,
}))

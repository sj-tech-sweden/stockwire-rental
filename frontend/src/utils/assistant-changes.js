// What the tools of the assistant that change something are called in the app.
const TITLES = {
  update_product_manufacturer: 'manufacturer',
  batch_update_manufacturers: 'manufacturer',
  update_product_category: 'category',
  add_item_to_job: 'addToJob',
  update_job_manifest: 'changeJobLine',
  create_job: 'createJob',
  create_customer: 'createCustomer',
  update_customer: 'updateCustomer',
  flag_damaged_device: 'reportDamage',
  update_device_status: 'deviceStatus',
}

/** The name of the change, or null for a tool that only looks something up. */
export function changeTitle(t, { tool, args }) {
  if (tool === 'update_job_manifest' && args?.action === 'remove') return t('assistant.changes.removeJobLine')
  return TITLES[tool] ? t(`assistant.changes.${TITLES[tool]}`) : null
}

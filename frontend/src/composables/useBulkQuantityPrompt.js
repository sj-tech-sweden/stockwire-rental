import { reactive } from 'vue'

// Asks how many units a bulk-product scan is for, with BulkQuantityDialog.
// Bind `prompt.props` and `prompt.open` on the dialog, wire its submit and
// cancel to `prompt.answer` and `prompt.cancel`, and await `ask()`: it resolves
// with { quantity, from_zone_id, zone_id, owner_crew_id }, or null when cancelled. For a scan out it
// also has `from_job`: the job the units come straight from, or null for the warehouse.
export function useBulkQuantityPrompt() {
  let pending = null
  const prompt = reactive({
    open: false,
    props: {},
    answer(value) {
      const resolve = pending
      pending = null
      prompt.open = false
      if (resolve) resolve(value)
    },
    cancel() {
      prompt.answer(null)
    },
  })

  function ask(response, { action, zones = [], presetToZoneId = null, fromJob = null } = {}) {
    if (pending) pending(null)
    prompt.props = {
      productName: response?.product_name || response?.message_params?.product || '',
      action,
      suggestedQuantity: response?.suggested_quantity ?? null,
      onHand: response?.on_hand ?? null,
      levels: response?.stock_levels || [],
      owners: response?.owners || [],
      presetFromZoneId: response?.zone_id ?? null,
      zones,
      presetToZoneId,
      sources: response?.out_on_jobs || [],
      presetSource: fromJob,
    }
    prompt.open = true
    return new Promise(resolve => {
      pending = resolve
    })
  }

  return { prompt, ask }
}

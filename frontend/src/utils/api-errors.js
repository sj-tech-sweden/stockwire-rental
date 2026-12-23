// Names of the fields that input errors are about, borrowed from the forms they are filled in on.
const FIELD_LABELS = {
  job_code: 'jobs.jobCode',
  sales_price: 'jobs.salesPrice',
  start_date: 'jobs.startDate',
  end_date: 'jobs.endDate',
  sku: 'inventory.sku',
  asset_tag: 'inventory.deviceDialog.assetTag',
  code: 'inventory.code',
  daily_rate: 'inventory.dailyRate',
  replace_cost: 'inventory.replacementCost',
  purchase_price: 'inventory.deviceDialog.purchasePrice',
  sold_price: 'inventory.deviceDialog.soldPrice',
  hourly_rate: 'crew.hourlyRate',
  crew_hourly_rate: 'crew.hourlyRate',
  default_hourly_rate: 'crew.defaultHourlyRate',
  default_daily_rate: 'crew.defaultDailyRate',
}

function fieldName(t, field) {
  if (FIELD_LABELS[field]) return t(FIELD_LABELS[field])
  const words = String(field || '').replace(/_/g, ' ').trim()
  return words ? words[0].toUpperCase() + words.slice(1) : t('inputErrors.value')
}

function validationText(t, item) {
  const field = fieldName(t, (item?.loc || []).filter(part => typeof part === 'string' && part !== 'body').pop())
  if (item?.type === 'greater_than_equal') return t('inputErrors.tooLow', { field, min: item.ctx?.ge })
  if (item?.type === 'missing') return t('inputErrors.missing', { field })
  return `${field}: ${item?.msg || ''}`
}

/** The text for an error body from the server, or null to keep the body's own detail. */
export function inputErrorText(t, data) {
  if (data?.message_code === 'value_taken') {
    return t('inputErrors.taken', { field: fieldName(t, data.message_params?.field) })
  }
  if (data?.message_code === 'dates_reversed') return t('inputErrors.datesReversed')
  if (data?.message_code === 'value_missing') {
    return t('inputErrors.missing', { field: fieldName(t, data.message_params?.field) })
  }
  if (data?.message_code === 'value_not_storable') return t('inputErrors.notStorable')
  if (data?.message_code === 'reference_missing') return t('inputErrors.referenceMissing')
  if (data?.message_code === 'maybe_saved') return t('inputErrors.maybeSaved')
  if (data?.message_code === 'invalid_status') return t('inputErrors.invalidStatus')
  if (Array.isArray(data?.detail) && data.detail.length) {
    return data.detail.map(item => validationText(t, item)).join('; ')
  }
  return null
}

/** Put the readable text where every screen already looks for it: response.data.detail.
 * `inputRefused` tells that the person has to change what they filled in. */
export function withReadableDetail(t, error) {
  const data = error?.response?.data
  const text = inputErrorText(t, data)
  if (text) {
    data.detail = text
    error.inputRefused = true
  }
  return error
}

/** Both dates are ISO dates (YYYY-MM-DD) and the end comes before the start. */
export function datesReversed(start, end) {
  return Boolean(start && end && end < start)
}

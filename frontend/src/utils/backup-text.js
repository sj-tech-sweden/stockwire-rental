/** What the server is doing, or an empty text for a step this version doesn't know. */
export function stepLabel({ t, te }, step) {
  const key = `backup.steps.${step}`
  return step && te(key) ? t(key) : ''
}

/** The text for an error code from the server. */
export function backupErrorText({ t, te }, code) {
  const key = `backup.errors.${code}`
  return code && te(key) ? t(key) : t('backup.errors.failed')
}

/** The same for a failed request. */
export function requestErrorText(i18n, error) {
  const detail = error?.response?.data?.detail
  if (detail?.code) return backupErrorText(i18n, detail.code)
  if (typeof detail === 'string') return detail
  return error?.response ? i18n.t('backup.errors.failed') : i18n.t('backup.errors.noConnection')
}

export function errorCode(error) {
  return error?.response?.data?.detail?.code || null
}

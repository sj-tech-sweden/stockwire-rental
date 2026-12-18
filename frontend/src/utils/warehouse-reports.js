// Helpers for the warehouse reports page and widgets.

export function formatPercent(ratio) {
  if (ratio === null || ratio === undefined || ratio === '') return '–'
  const value = Number(ratio)
  if (!Number.isFinite(value)) return '–'
  return `${(value * 100).toFixed(1)} %`
}

export function toYmd(date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

// The default report window: the last 365 days up to today (as the server does).
export function defaultPeriod(today = new Date()) {
  const from = new Date(today)
  from.setDate(from.getDate() - 364)
  return { date_from: toYmd(from), date_to: toYmd(today) }
}

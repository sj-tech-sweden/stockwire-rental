// Pure helpers for the configured pre/post-job overlap buffers.

export const DEFAULT_DATE_BUFFERS = { pre_days: 1, post_days: 1 }

export function normalizeBuffers(value) {
  const result = { ...DEFAULT_DATE_BUFFERS }
  for (const field of ['pre_days', 'post_days']) {
    const number = Number(value?.[field])
    if (Number.isInteger(number) && number >= 0 && number <= 30) result[field] = number
  }
  return result
}

function parseDate(value) {
  if (!value) return null
  const date = new Date(String(value).slice(0, 10))
  return Number.isNaN(date.getTime()) ? null : date
}

function toYmd(date) {
  if (!date) return null
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export function bufferedWindow(startDate, endDate, buffers) {
  const start = parseDate(startDate)
  const end = parseDate(endDate)
  const { pre_days: pre, post_days: post } = normalizeBuffers(buffers)
  if (!start || !end) return { start: null, end: null }
  start.setDate(start.getDate() - pre)
  end.setDate(end.getDate() + post)
  return { start: toYmd(start), end: toYmd(end) }
}

export function windowsOverlap(first, second) {
  if (!first?.start || !first?.end || !second?.start || !second?.end) return false
  return first.start <= second.end && second.start <= first.end
}

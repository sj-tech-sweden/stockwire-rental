import { i18n } from '../i18n'

const REGIONS = { en: 'en-GB', sv: 'sv-SE' }

// The locale to write dates and numbers in: the language of the app, not of the browser.
// When the browser has the same language, its region is kept (for example en-US).
export function displayLocale(language = i18n.global.locale.value) {
  const base = String(language || 'en').toLowerCase().split(/[-_]/)[0]
  const regional = (navigator.languages || []).find(tag => tag.toLowerCase().startsWith(`${base}-`))
  return regional || REGIONS[base] || base
}

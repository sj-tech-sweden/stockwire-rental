// What this app puts on its labels, and what it says when printing goes wrong. The printing itself is in the shared
// package @sj-tech-sweden/label-printing, which Stagewire uses too.
import {
  PRESETS,
  createDesign,
  designSize,
  getPreset,
  isInMm,
  normalizeElement,
  printDesign,
  printOnPaper,
} from '@sj-tech-sweden/label-printing'
import { useSettingsStore } from '../stores/settings'
import { useInventoryStore } from '../stores/inventory'
import { getApiBaseUrl } from './runtime-config'

const settings = useSettingsStore()
const inventoryStore = useInventoryStore()
const apiBaseUrl = getApiBaseUrl()

// Build the row objects for each entity type, enriching device/case rows with
// their parent product and current zone (flat fields + nested objects reachable
// via dot-path sources like `product.sku` / `zone.name`).
export function buildRowsByEntityType() {
  const productById = new Map((inventoryStore.products || []).map(item => [item.id, item]))
  const zoneById = new Map((inventoryStore.zones || []).map(item => [item.id, item]))

  const zonePath = (zone) => {
    if (!zone) return ''
    const parts = []
    const seen = new Set()
    let cur = zone
    while (cur && !seen.has(cur.id)) {
      seen.add(cur.id)
      parts.unshift(cur.name || '')
      cur = cur.parent_id != null ? zoneById.get(cur.parent_id) || null : null
    }
    return parts.filter(Boolean).join(' / ')
  }

  const enrichDevice = (device) => {
    const product = productById.get(device.product_id) || null
    const zone = device.location_zone_id != null ? (zoneById.get(device.location_zone_id) || null) : null
    return {
      ...device,
      product,
      zone,
      product_name: product?.name ?? '',
      product_sku: product?.sku ?? '',
      product_category: product?.category ?? '',
      product_brand: product?.brand ?? '',
      product_description: product?.description ?? '',
      location_name: zone?.name ?? '',
      zone_tree: zonePath(zone),
    }
  }

  const devices = inventoryStore.devices || []
  return {
    device: devices.map(enrichDevice),
    product: inventoryStore.products || [],
    location: inventoryStore.zones || [],
    case: devices
      .filter((device) => {
        const product = productById.get(device.product_id)
        return product?.product_type === 'case'
      })
      .map(enrichDevice),
  }
}

export function getNestedValue(obj, path) {
  if (obj == null) return ''
  let cur = obj
  for (const part of String(path).split('.')) {
    if (cur == null) return ''
    cur = cur[part]
  }
  return cur == null ? '' : cur
}

// Resolve a (possibly dotted) source path against a row, e.g. `product.sku`.
// Also handles `business.*` (company profile) and `custom_fields.*`.
export function resolveValue(row, source) {
  const key = String(source || '').trim()
  if (!key) return ''
  if (key.startsWith('business.')) {
    const businessKey = key.slice('business.'.length)
    return settings.companyProfile?.[businessKey] ?? ''
  }
  if (key.startsWith('custom_fields.')) {
    const customKey = key.slice('custom_fields.'.length)
    return row?.custom_fields?.[customKey] ?? ''
  }
  return getNestedValue(row, key) ?? ''
}

export function resolveLogoUrl() {
  const profile = settings.companyProfile || {}
  const darkWideId = Number(profile.logo_dark_wide_file_id || 0)
  const darkSmallId = Number(profile.logo_dark_small_file_id || 0)
  const defaultId = Number(profile.logo_file_id || 0)
  const lightWideId = Number(profile.logo_light_wide_file_id || 0)
  const lightSmallId = Number(profile.logo_light_small_file_id || 0)

  const publicRaw = [
    darkWideId > 0 ? `/api/v1/storage/public/company-logo/dark-wide?v=${darkWideId}` : '',
    darkSmallId > 0 ? `/api/v1/storage/public/company-logo/dark-small?v=${darkSmallId}` : '',
    defaultId > 0 ? `/api/v1/storage/public/company-logo?v=${defaultId}` : '',
    lightWideId > 0 ? `/api/v1/storage/public/company-logo/light-wide?v=${lightWideId}` : '',
    lightSmallId > 0 ? `/api/v1/storage/public/company-logo/light-small?v=${lightSmallId}` : '',
  ].find(Boolean)

  const raw = publicRaw || [
    profile.logo_dark_wide_url,
    profile.logo_dark_small_url,
    profile.logo_url,
    profile.logo_light_wide_url,
    profile.logo_light_small_url,
  ].map(value => String(value || '').trim()).find(Boolean) || ''
  if (!raw) return ''
  if (/^(https?:|data:|blob:)/i.test(raw)) return raw
  if (raw.startsWith('/')) return `${apiBaseUrl}${raw}`
  return `${apiBaseUrl}/${raw}`
}

export function resolveLogoUrlBySource(source) {
  const key = String(source || '').trim()
  const profile = settings.companyProfile || {}
  if (!key) return resolveLogoUrl()

  const bySource = {
    'business.logo_url': {
      id: Number(profile.logo_file_id || 0),
      publicPath: '/api/v1/storage/public/company-logo',
      fallbackUrl: profile.logo_url,
    },
    'business.logo_light_wide_url': {
      id: Number(profile.logo_light_wide_file_id || 0),
      publicPath: '/api/v1/storage/public/company-logo/light-wide',
      fallbackUrl: profile.logo_light_wide_url,
    },
    'business.logo_light_small_url': {
      id: Number(profile.logo_light_small_file_id || 0),
      publicPath: '/api/v1/storage/public/company-logo/light-small',
      fallbackUrl: profile.logo_light_small_url,
    },
    'business.logo_dark_wide_url': {
      id: Number(profile.logo_dark_wide_file_id || 0),
      publicPath: '/api/v1/storage/public/company-logo/dark-wide',
      fallbackUrl: profile.logo_dark_wide_url,
    },
    'business.logo_dark_small_url': {
      id: Number(profile.logo_dark_small_file_id || 0),
      publicPath: '/api/v1/storage/public/company-logo/dark-small',
      fallbackUrl: profile.logo_dark_small_url,
    },
  }

  const selected = bySource[key]
  if (!selected) return resolveLogoUrl()
  if (selected.id > 0) return `${apiBaseUrl}${selected.publicPath}?v=${selected.id}`

  const fallback = String(selected.fallbackUrl || '').trim()
  if (!fallback) return ''
  if (/^(https?:|data:|blob:)/i.test(fallback)) return fallback
  if (fallback.startsWith('/')) return `${apiBaseUrl}${fallback}`
  return `${apiBaseUrl}/${fallback}`
}

export function resolveLogoUrlForElement(item) {
  if (item?.kind !== 'logo') return ''
  return resolveLogoUrlBySource(item?.source)
}

// A code without a value of its own shows what identifies the item.
function labelValue(element, row) {
  const value = resolveValue(row, element.source)
  if (value || !['barcode', 'qrcode'].includes(element.kind)) return value
  // In a design in mm a code can mix fields. One of them may be empty then.
  if (element.text && element.text !== `{${element.source}}`) return value
  return row?.asset_tag || row?.sku || row?.code || ''
}

/** What the elements of a design show, for the shared package and its editor. */
export const labelContent = { value: labelValue, logo: resolveLogoUrlForElement }

/** The design of a saved template. One from before the design in mm keeps its canvas, and prints as it always did. */
export function designOf(template) {
  if (template.design) return createDesign(template.design)
  const canvas = { width: Number(template.canvas?.width || 420), height: Number(template.canvas?.height || 280) }
  return {
    elements: (template.elements || []).map(normalizeElement),
    canvas,
    ...designSize(canvas, getPreset(template.print_preset)),
  }
}

const SHEET = PRESETS['a4-3x8']

/** What is saved as the size of a design: `a4-3x8` for one that fits a sheet of labels, else such as `62x29`. */
export function presetOf({ widthMm, heightMm }) {
  if (widthMm === SHEET.labelW && heightMm === SHEET.labelH) return SHEET.key
  return `${Math.round(widthMm)}x${Math.round(heightMm)}`
}

/**
 * Prints one label for each row, and tells the user how it went.
 * @param {object} job
 * @param {'brother'|'system'} job.target The connected Brother printer, or the print window of the browser
 * @param {object[]} job.rows
 * @param {object} job.design As `designOf` gives it
 * @param {string} [job.printPreset] The saved size, for an older design. One in mm says itself if it goes on a sheet.
 * @param {boolean} [job.cut]
 * @param {(message: object) => void} notify
 * @param {(key: string, values?: object) => string} t
 */
export async function printLabels({ target, rows, design, printPreset, cut = true }, notify, t) {
  const preset = getPreset(isInMm(design) ? presetOf(design) : printPreset)
  const job = { design, items: rows, content: labelContent }
  try {
    if (target === 'brother') tellPrinted(await printDesign({ ...job, cut }), notify, t)
    else await printOnPaper({ ...job, sheet: preset.mode === 'grid' ? preset : undefined, title: t('labels.printLabelsTitle') })
  } catch (error) {
    notify({ type: 'negative', timeout: 8000, message: labelErrorText(error, t) })
  }
}

/** Says how many labels were sent to the Brother printer, and what the printer complains about. */
export function tellPrinted({ count, errors }, notify, t) {
  notify({ type: 'positive', message: t('labels.directPrintSuccess', { count }) })
  if (errors.length) {
    notify({
      type: 'warning',
      timeout: 8000,
      message: `${t('labels.printerStatusErrors')}: ${errors.map((error) => error.message).join(', ')}`,
    })
  }
}

const ERROR_KEYS = {
  'not-connected': 'labels.brotherNotConnected',
  'unsupported-printer': 'labels.unsupportedPrinter',
  'unknown-media': 'labels.unknownRoll',
  'wrong-media': 'labels.wrongRoll',
  'bad-barcode': 'labels.badBarcode',
  'popup-blocked': 'labels.popupBlocked',
}

export function labelErrorText(error, t) {
  const key = ERROR_KEYS[error?.code]
  return key ? t(key, { ...error.details, loaded: error.details?.loaded?.name }) : `${t('labels.directPrintFailed')}: ${error?.message || error}`
}

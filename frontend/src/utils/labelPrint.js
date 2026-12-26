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

const sizeOf = (product) => {
  const sides = [product?.width_cm, product?.depth_cm, product?.height_cm].map(Number)
  return sides.every((side) => side > 0) ? `${sides.join(' × ')} cm` : ''
}
const joined = (values) => [...new Set(values.filter(Boolean))].join(', ')

/** The product of a device, or of a row in a list of contents */
const productFields = (product) => ({
  product_name: product?.name ?? '',
  product_sku: product?.sku ?? '',
  product_category: product?.category ?? '',
  product_brand: product?.brand ?? '',
  product_manufacturer: product?.manufacturer ?? '',
  product_description: product?.description ?? '',
  product_weight_kg: product?.weight_kg ?? '',
  product_power_watts: product?.power_consumption_watts ?? '',
  product_daily_rate: product?.daily_rate ?? '',
  product_replace_cost: product?.replace_cost ?? '',
  product_size: sizeOf(product),
})

/** Rows of the same product as one, with how many there are and their asset tags. */
function byProduct(entries) {
  const products = new Map()
  for (const { product, quantity, device, location_name } of entries) {
    const id = product?.id ?? `device ${device?.id}`
    if (!products.has(id)) products.set(id, { product, quantity: 0, tags: [], places: [] })
    const row = products.get(id)
    row.quantity += quantity
    row.tags.push(device?.asset_tag)
    row.places.push(location_name)
  }
  return [...products.values()]
    .map(({ product, quantity, tags, places }) => ({
      quantity,
      ...productFields(product),
      asset_tags: joined(tags),
      location_name: joined(places),
    }))
    .sort((a, b) => a.product_name.localeCompare(b.product_name, undefined, { numeric: true }))
}

// Build the row objects for each entity type, enriching device/case rows with
// their parent product and current zone (flat fields + nested objects reachable
// via dot-path sources like `product.sku` / `zone.name`).
// What is in a location or a case is worked out when a label asks for it.
export function buildRowsByEntityType() {
  const { products = [], zones = [], devices = [], stockLevels = [] } = inventoryStore
  const productById = new Map(products.map(item => [item.id, item]))
  const zoneById = new Map(zones.map(item => [item.id, item]))
  const deviceById = new Map(devices.map(item => [item.id, item]))
  const grouped = (rows, key) => {
    const groups = new Map()
    for (const row of rows) {
      if (row[key] == null) continue
      if (!groups.has(row[key])) groups.set(row[key], [])
      groups.get(row[key]).push(row)
    }
    return (id) => groups.get(id) ?? []
  }
  const zonesUnder = grouped(zones, 'parent_id')
  const devicesInZone = grouped(devices, 'location_zone_id')
  const devicesInCase = grouped(devices, 'case_device_id')
  const levelsInZone = grouped(stockLevels, 'zone_id')
  const levelsOfProduct = grouped(stockLevels, 'product_id')
  const devicesOfProduct = grouped(devices, 'product_id')

  /** The row and everything below it. A loop in the data doesn't stop it. */
  const withAllBelow = (row, below) => {
    const all = new Map([[row.id, row]])
    for (const each of all.values()) {
      for (const child of below(each.id)) if (!all.has(child.id)) all.set(child.id, child)
    }
    return [...all.values()]
  }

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

  /** Where a device is. One in a case can be without a location of its own: then it is where the case is. */
  const zoneOf = (device) => {
    const seen = new Set()
    for (let each = device; each && !seen.has(each); each = deviceById.get(each.case_device_id)) {
      if (zoneById.has(each.location_zone_id)) return zoneById.get(each.location_zone_id)
      seen.add(each)
    }
    return null
  }
  const enrichDevice = (device) => {
    const product = productById.get(device.product_id) || null
    const zone = zoneOf(device)
    return {
      ...device,
      product,
      zone,
      ...productFields(product),
      owner_name: device.effective_owner?.name ?? '',
      case_name: productById.get(deviceById.get(device.case_device_id)?.product_id)?.name ?? '',
      location_name: zone?.name ?? '',
      location_code: zone?.code ?? '',
      zone_tree: zonePath(zone),
    }
  }

  const contents = (row, entries, inside) => {
    let found
    const get = () => (found ??= entries())
    return {
      ...row,
      get contents() { return byProduct(get()) },
      get content_devices() { return inside().map(enrichDevice).sort((a, b) => a.asset_tag.localeCompare(b.asset_tag, undefined, { numeric: true })) },
      get contents_text() { return byProduct(get()).map((each) => `${each.quantity} × ${each.product_name}`).join(', ') },
      get contents_names() { return byProduct(get()).map((each) => each.product_name).join(', ') },
      get contents_tags() { return byProduct(get()).map((each) => each.asset_tags).filter(Boolean).join(', ') },
      get contents_count() { return get().reduce((sum, each) => sum + each.quantity, 0) },
    }
  }
  const asEntry = (device) => ({ product: productById.get(device.product_id), quantity: 1, device, location_name: zoneOf(device)?.name })

  const zoneRow = (zone) => {
    // What is packed in a case that stands there is there too.
    const inside = () => [...new Set(withAllBelow(zone, zonesUnder)
      .flatMap((each) => devicesInZone(each.id))
      .flatMap((device) => withAllBelow(device, devicesInCase)))]
    const counted = () => withAllBelow(zone, zonesUnder).flatMap((each) => levelsInZone(each.id).map((level) => ({
      product: productById.get(level.product_id),
      quantity: level.on_hand,
      location_name: each.name,
    })))
    const parent = zoneById.get(zone.parent_id)
    const row = { ...zone, zone_tree: zonePath(zone), parent_name: parent?.name ?? '', parent_code: parent?.code ?? '' }
    return contents(row, () => [...inside().map(asEntry), ...counted()], inside)
  }
  const caseRow = (device) => {
    const inside = () => withAllBelow(device, devicesInCase).slice(1)
    return contents(enrichDevice(device), () => inside().map(asEntry), inside)
  }
  const productRow = (product) => ({
    ...product,
    size: sizeOf(product),
    owner_name: product.owner?.name ?? '',
    in_stock: product.tracking_mode === 'bulk' ? product.on_hand_quantity : product.in_store_devices,
    get asset_tags() { return joined(devicesOfProduct(product.id).map((device) => device.asset_tag)) },
    get stored_in() {
      const places = [...devicesOfProduct(product.id).map((device) => zoneOf(device)?.id), ...levelsOfProduct(product.id).map((level) => level.zone_id)]
      return joined(places.map((id) => zoneById.get(id)?.name))
    },
  })

  return {
    device: devices.map(enrichDevice),
    product: products.map(productRow),
    location: zones.map(zoneRow),
    case: devices.filter((device) => productById.get(device.product_id)?.product_type === 'case').map(caseRow),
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
// In a repeated part `row` is one of what is repeated, and `whole` what the label is for.
function labelValue(element, row, whole) {
  const has = !whole || String(element.source).split('.')[0] in Object(row)
  const value = resolveValue(has ? row : whole, element.source)
  if (value || !['barcode', 'qrcode'].includes(element.kind)) return value
  // In a design in mm a code can mix fields. One of them may be empty then.
  if (element.text && element.text !== `{${element.source}}`) return value
  return row?.asset_tag || row?.sku || row?.code || ''
}

/** What the elements of a design show, for the shared package and its editor. */
export const labelContent = {
  value: labelValue,
  logo: resolveLogoUrlForElement,
  items: (element, row) => row?.[element.source] ?? [],
}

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

// A case is a device that holds things, as a location does. What a location calls its name, a case calls otherwise.
const LOCATION_IN_CASE = {
  name: 'product_name',
  code: 'asset_tag',
  parent_name: 'location_name',
  parent_code: 'location_code',
  zone_type: 'zone.zone_type',
  effective_address: 'zone.effective_address',
  effective_city: 'zone.effective_city',
}
const TEMPLATES_FOR = { case: ['case', 'location', 'device'] }

/** The templates that work for a type of item. Those that were made for it come first. */
export function templatesFor(templates, entity) {
  return (TEMPLATES_FOR[entity] ?? [entity]).flatMap((type) => (templates || []).filter((template) => template.entity_type === type))
}

/** As `designOf`, for a type of item that can be another than the one that the template was made for. */
export function designFor(template, entity) {
  const design = designOf(template)
  if (entity !== 'case' || template.entity_type !== 'location') return design
  const other = (key) => LOCATION_IN_CASE[key] ?? key
  const inCase = (element) => ({
    ...element,
    ...(element.text && { text: element.text.replace(/\{([^{}]+)\}/g, (_, key) => `{${other(key)}}`) }),
    ...(element.source && { source: other(element.source) }),
    ...(element.elements && { elements: element.elements.map(inCase) }),
  })
  return { ...design, elements: design.elements.map(inCase) }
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

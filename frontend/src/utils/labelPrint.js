// What this app puts on its labels, and what it says when printing goes wrong. The printing itself is in the shared
// package @sj-tech-sweden/label-printing, which Stagewire uses too.
import {
  checkItems,
  convertDesign,
  createDesign,
  designSize,
  getPreset,
  isInMm,
  normalizeElement,
  printDesign,
  printOnPaper,
} from '@sj-tech-sweden/label-printing'
import { SHEETS } from './labelEditor'
import { i18n } from '../i18n'
import { useAuthStore } from '../stores/auth'
import { useCompaniesStore } from '../stores/companies'
import { useInventoryStore } from '../stores/inventory'
import { useJobsStore } from '../stores/jobs'
import { usePersonsStore } from '../stores/persons'
import { useProjectsStore } from '../stores/projects'
import { useSettingsStore } from '../stores/settings'
import { useVenuesStore } from '../stores/venues'
import { displayLocale } from './display-locale'
import { PRODUCT_SPEC_FIELDS, productSpecDisplayGroups } from './productSpecs'
import { getApiBaseUrl } from './runtime-config'
import { translateProductType } from './translate-helpers'

const settings = useSettingsStore()
const inventoryStore = useInventoryStore()
const apiBaseUrl = getApiBaseUrl()

const sizeOf = (product) => {
  const sides = [product?.width_cm, product?.depth_cm, product?.height_cm].map(Number)
  return sides.every((side) => side > 0) ? `${sides.join(' × ')} cm` : ''
}
const translate = (key) => i18n.global.t(key)
/** A value with a fixed set, such as a status, in the language of the app. One that has no text is shown as it is. */
const inWords = (texts, value) => {
  const key = texts + String(value ?? '').split('_').map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join('')
  return i18n.global.te(key) ? translate(key) : value ?? ''
}

/** The specifications of a product that are filled in, as `{ length_m: '10 m' }` */
function specTexts(product) {
  const texts = {}
  for (const { fields } of productSpecDisplayGroups(product?.specs, translate)) {
    for (const { key, value } of fields) texts[key] = [value, PRODUCT_SPEC_FIELDS[key].unit].filter((part) => part != null).join(' ')
  }
  return texts
}
const specLine = (product) => productSpecDisplayGroups(product?.specs, translate)
  .flatMap(({ fields }) => fields.map(({ label, value }) => `${label}: ${value}`))
  .join(', ')
const parts = (rows, name) => (rows ?? []).map((row) => `${row.quantity} × ${row[name] ?? ''}`).join(', ')
const kilos = (value) => Math.round(value * 100) / 100

const joinedWith = (between, values) => [...new Set(values.filter(Boolean))].join(between)
const joined = (values) => joinedWith(', ', values)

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
  product_width_cm: product?.width_cm ?? '',
  product_depth_cm: product?.depth_cm ?? '',
  product_height_cm: product?.height_cm ?? '',
  product_type: product ? translateProductType(product.product_type, translate) : '',
  product_barcode: product?.barcode ?? '',
  // Worked out when a label asks for it (getNestedValue)
  product_accessories: () => parts(product?.accessories, 'accessory_name'),
  product_components: () => parts(product?.components, 'component_name'),
  product_specs: () => specLine(product),
  product_spec: () => specTexts(product),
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
  const { products = [], zones = [], devices = [], stockLevels = [], maintenances = [] } = inventoryStore
  const byId = (rows) => new Map(rows.map((row) => [row.id, row]))
  const jobById = byId(useJobsStore().jobs)
  const projectById = byId(useProjectsStore().projects)
  const venueById = byId(useVenuesStore().venues)
  const companyById = byId(useCompaniesStore().companies)
  const personById = byId(usePersonsStore().persons)
  const productById = byId(products)
  const zoneById = byId(zones)
  const deviceById = byId(devices)
  const grouped = (rows, key) => {
    const groups = new Map()
    for (const row of rows) {
      if (row[key] == null) continue
      if (!groups.has(row[key])) groups.set(row[key], [])
      groups.get(row[key]).push(row)
    }
    return (id) => groups.get(id) ?? []
  }
  const devicesOnJob = grouped(devices, 'current_job_id')
  const maintenanceOf = grouped(maintenances, 'device_id')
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
  /** The outermost location, such as the building */
  const topOf = (zone) => {
    const seen = new Set()
    let top = zone
    while (zoneById.has(top?.parent_id) && !seen.has(top.id)) {
      seen.add(top.id)
      top = zoneById.get(top.parent_id)
    }
    return top?.name ?? ''
  }
  const jobFields = (job) => {
    const venue = venueById.get(job?.venue_id)
    const person = personById.get(job?.contact_person_id)
    const company = companyById.get(job?.company_id)
    const project = projectById.get(job?.project_id)?.name ?? ''
    return {
      code: job?.job_code ?? '',
      name: job?.description || project || job?.company_name || '',
      project,
      status: inWords('jobs.status', job?.status),
      customer: job?.company_name || company?.name || '',
      contact: person ? [person.first_name, person.last_name].filter(Boolean).join(' ') : venue?.contact_person ?? '',
      phone: person?.phone || company?.phone || venue?.phone || '',
      email: person?.email || company?.email || venue?.email || '',
      venue: job?.venue_name || venue?.name || '',
      address: venue?.address ?? '',
      city: venue?.city ?? '',
      country: venue?.country ?? '',
      place: job?.location_in_venue ?? '',
      start: job?.start_date ?? '',
      end: job?.end_date ?? '',
      dates: joinedWith(' – ', [job?.start_date, job?.end_date]),
      notes: job?.notes ?? '',
    }
  }
  const DONE = ['completed', 'cancelled']
  const maintenanceFields = (device) => {
    const all = maintenanceOf(device.id)
    const last = all.filter((each) => each.completed_date).sort((a, b) => b.completed_date.localeCompare(a.completed_date))[0]
    const next = all.filter((each) => each.scheduled_date && !DONE.includes(each.status)).sort((a, b) => a.scheduled_date.localeCompare(b.scheduled_date))[0]
    const type = (each) => inWords('inventory.maintenanceType', each?.maintenance_type)
    return { last: last?.completed_date ?? '', last_type: type(last), next: next?.scheduled_date ?? '', next_type: type(next) }
  }
  const enrichDevice = (device) => {
    const product = productById.get(device.product_id) || null
    const zone = zoneOf(device)
    return {
      ...device,
      product,
      zone,
      ...productFields(product),
      status: inWords('inventory.deviceStatus', device.status),
      condition: inWords('inventory.condition', device.condition),
      maintenance: () => maintenanceFields(device),
      maintenance_interval_days: product?.maintenance_interval_days ?? '',
      // The job may be one that isn't loaded. The device has its code.
      job: () => ({ ...jobFields(jobById.get(device.current_job_id)), code: device.current_job_code ?? '' }),
      owner_name: device.effective_owner?.name ?? '',
      case_name: productById.get(deviceById.get(device.case_device_id)?.product_id)?.name ?? '',
      location_name: zone?.name ?? '',
      location_code: zone?.code ?? '',
      zone_tree: zonePath(zone),
      location_top: topOf(zone),
      location_type: inWords('inventory.zoneType', zone?.zone_type),
    }
  }

  const contents = (row, entries, inside) => {
    let found
    const get = () => (found ??= entries())
    const sum = (value) => get().reduce((all, each) => all + each.quantity * (Number(each.product?.[value]) || 0), 0)
    return {
      ...row,
      get contents() { return byProduct(get()) },
      get content_devices() { return inside().map(enrichDevice).sort((a, b) => a.asset_tag.localeCompare(b.asset_tag, undefined, { numeric: true })) },
      get contents_text() { return byProduct(get()).map((each) => `${each.quantity} × ${each.product_name}`).join(', ') },
      get contents_names() { return byProduct(get()).map((each) => each.product_name).join(', ') },
      get contents_tags() { return byProduct(get()).map((each) => each.asset_tags).filter(Boolean).join(', ') },
      get contents_count() { return get().reduce((all, each) => all + each.quantity, 0) },
      get contents_products() { return byProduct(get()).length },
      get contents_weight() { return kilos(sum('weight_kg')) },
      get contents_value() { return kilos(sum('replace_cost')) },
      get total_weight() { return kilos(sum('weight_kg') + (Number(row.product_weight_kg) || 0)) },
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
    const row = { ...zone, zone_tree: zonePath(zone), parent_name: parent?.name ?? '', parent_code: parent?.code ?? '', location_top: topOf(zone), zone_type: inWords('inventory.zoneType', zone.zone_type) }
    return contents(row, () => [...inside().map(asEntry), ...counted()], inside)
  }
  const caseRow = (device) => {
    const inside = () => withAllBelow(device, devicesInCase).slice(1)
    return contents(enrichDevice(device), () => inside().map(asEntry), inside)
  }
  const jobRow = (job) => {
    const fields = jobFields(job)
    const inside = () => [...new Set(devicesOnJob(job.id).flatMap((device) => withAllBelow(device, devicesInCase)))]
    return contents({ id: job.id, name: fields.name, code: fields.code, job: fields }, () => inside().map(asEntry), inside)
  }
  // On a shelf, or in a case in the warehouse.
  const inStock = (product) => product.on_hand_quantity + (product.packed_quantity || 0)
  const productRow = (product) => ({
    ...product,
    ...productFields(product),
    product_type: translateProductType(product.product_type, translate),
    out: product.tracking_mode === 'bulk' ? product.out_quantity : product.on_site_devices,
    total: product.tracking_mode === 'bulk' ? inStock(product) + product.out_quantity : product.total_devices,
    size: sizeOf(product),
    owner_name: product.owner?.name ?? '',
    in_stock: product.tracking_mode === 'bulk' ? inStock(product) : product.in_store_devices,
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
    job: [...jobById.values()].map(jobRow),
  }
}

/** What a row is called in a list. */
export const nameOfLabelRow = (row) => (row.job && row.name ? `${row.code} ${row.name}` : row.asset_tag) || row.name || row.code || row.sku || `#${row.id}`

/** Loads what the labels show, beside the products, devices and locations. Without one of them its fields are empty. */
export async function loadLabelData() {
  await Promise.allSettled([
    inventoryStore.fetchStockLevels(),
    ...[useJobsStore, useProjectsStore, useVenuesStore, useCompaniesStore, usePersonsStore].map((useStore) => useStore().fetchAll()),
  ])
}

/** The rows as they are printed together: each knows which label it is, and of how many. */
export function numbered(rows) {
  // What a row works out itself goes along, and is still only worked out when it is asked for.
  return rows.map((row, index) => Object.create(row, { print: { value: { number: index + 1, count: rows.length } } }))
}

// About the label itself
const PRINT = {
  date: () => new Date().toLocaleDateString(displayLocale(), { dateStyle: 'short' }),
  time: () => new Date().toLocaleTimeString(displayLocale(), { timeStyle: 'short' }),
  user: () => useAuthStore().me?.full_name || useAuthStore().me?.username || '',
}

export function getNestedValue(obj, path) {
  if (obj == null) return ''
  let cur = obj
  for (const part of String(path).split('.')) {
    if (cur == null) return ''
    cur = typeof cur[part] === 'function' ? cur[part]() : cur[part]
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
  if (key.startsWith('print.') && PRINT[key.slice('print.'.length)]) return PRINT[key.slice('print.'.length)]()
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
  zone_type: 'location_type',
  effective_address: 'zone.effective_address',
  effective_city: 'zone.effective_city',
  effective_postal_code: 'zone.effective_postal_code',
  effective_country: 'zone.effective_country',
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

/** What is saved as the size of a design: such as `a4-3x8` for one that fits a sheet of labels, else such as `62x29`. */
export function presetOf({ widthMm, heightMm }) {
  const sheet = SHEETS.find(({ labelW, labelH }) => widthMm === labelW && heightMm === labelH)
  if (sheet) return sheet.key
  return `${Math.round(widthMm)}x${Math.round(heightMm)}`
}

/** The sheet of labels that a design goes on, or null. An older design has its saved size beside it. */
export function sheetFor(design, printPreset) {
  const preset = getPreset(isInMm(design) ? presetOf(design) : printPreset)
  return preset.mode === 'grid' ? preset : null
}

const KINDS = {
  barcode: 'labels.kindBarcode',
  qrcode: 'labels.kindQrCode',
  text: 'settings.customFields.valueType_text',
  logo: 'labels.logoName',
  picture: 'labels.editor.kindPicture',
  box: 'labels.editor.kindBox',
}
const PROBLEMS = {
  'bad-barcode': 'labels.editor.problemBadBarcode',
  'bad-qrcode': 'labels.editor.problemBadQrcode',
  'small-code': 'labels.editor.problemSmallCode',
  'close-code': 'labels.editor.problemCloseCode',
  'no-value': 'labels.editor.problemNoValue',
  hidden: 'labels.editor.problemHidden',
  'text-cut': 'labels.editor.problemTextCut',
  outside: 'labels.editor.problemOutside',
}
const MOST_NAMES = 3

/** What the user should know before labels are printed, one sentence for each problem, with the names of the first rows. */
export function labelWarnings(design, rows, target, nameOf, t) {
  const inMm = convertDesign(design)
  const kindOf = new Map(inMm.elements.flatMap((element) => [element, ...(element.elements ?? [])]).map(({ id, kind }) => [id, kind]))
  // Another printer reaches the edges, or says itself that it doesn't
  const margin = target === 'brother' ? undefined : { x: 0, y: 0 }
  return checkItems(inMm, numbered(rows), labelContent, margin).map(({ id, code, items }) => {
    const names = items.slice(0, MOST_NAMES).map((index) => nameOf(rows[index])).join(', ')
    const more = items.length > MOST_NAMES ? ` ${t('labels.andMore', { count: items.length - MOST_NAMES })}` : ''
    return `${t(KINDS[kindOf.get(id)] ?? 'labels.editor.kindLine')} ${t(PROBLEMS[code])} (${names}${more})`
  })
}

/**
 * Prints one label for each row, and tells the user how it went.
 * @param {object} job
 * @param {'brother'|'system'} job.target The connected Brother printer, or the print window of the browser
 * @param {object[]} job.rows
 * @param {object} job.design As `designOf` gives it
 * @param {string} [job.printPreset] The saved size, for an older design. One in mm says itself if it goes on a sheet.
 * @param {boolean} [job.cut]
 * @param {number} [job.copies] How many of each label
 * @param {number} [job.skip] How many labels are gone already on the first sheet
 * @param {(sent: number, count: number) => void} [job.onProgress] Only for the Brother printer, as is `signal`, which stops it
 * @param {AbortSignal} [job.signal]
 * @param {(message: object) => void} notify
 * @param {(key: string, values?: object) => string} t
 * @returns {Promise<boolean>} Whether it was printed
 */
export async function printLabels({ target, rows, design, printPreset, cut = true, copies = 1, skip = 0, onProgress, signal }, notify, t) {
  const job = { design, items: numbered(rows), content: labelContent, copies }
  try {
    if (target === 'brother') tellPrinted(await printDesign({ ...job, cut, onProgress, signal }), notify, t)
    else await printOnPaper({ ...job, sheet: sheetFor(design, printPreset) ?? undefined, skip, title: t('labels.printLabelsTitle') })
    return true
  } catch (error) {
    notify({ type: error?.code === 'stopped' ? 'info' : 'negative', timeout: 8000, message: labelErrorText(error, t) })
    return false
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
  'too-large': 'labels.tooLarge',
  'bad-barcode': 'labels.badBarcode',
  'bad-qrcode': 'labels.badQrcode',
  stopped: 'labels.stopped',
  'popup-blocked': 'labels.popupBlocked',
}

export function labelErrorText(error, t) {
  const key = ERROR_KEYS[error?.code]
  return key ? t(key, { ...error.details, loaded: error.details?.loaded?.name }) : `${t('labels.directPrintFailed')}: ${error?.message || error}`
}

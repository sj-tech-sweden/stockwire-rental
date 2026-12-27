// What this app gives to the shared label editor (EcLabelEditor in @sj-tech-sweden/ui): the fields that a label can
// show, the logos, the ready-made designs and the texts.
import { PRESETS, createDesign, labelRolls, readyDesigns } from '@sj-tech-sweden/label-printing'
import { numberLabels } from './field-labels'
import { productSpecDisplayGroups } from './productSpecs'

// Fields as [key, label, group]. Those of something that belongs to the item are in a group with its name.
const group = (name, fields) => Object.entries(fields).map(([key, label]) => [key, label, name])
const own = (fields) => group(undefined, fields)

const PRODUCT = group('inventory.product', {
  product_name: 'customers.name',
  product_sku: 'inventory.sku',
  product_manufacturer: 'inventory.manufacturer',
  product_brand: 'inventory.brand',
  product_category: 'inventory.category',
  product_description: 'jobs.description',
  product_size: 'labels.fieldSize',
  product_weight_kg: 'scan.weightKg',
  product_power_watts: 'scan.powerWatts',
  product_width_cm: 'inventory.zoneWidth',
  product_depth_cm: 'inventory.zoneDepth',
  product_height_cm: 'inventory.zoneHeight',
  product_type: 'inventory.type',
  product_accessories: 'inventory.accessories',
  product_components: 'inventory.components',
  product_barcode: 'inventory.barcode',
  product_daily_rate: 'inventory.dailyRate',
  product_replace_cost: 'inventory.replacementCost',
  product_specs: 'labels.fieldAllSpecs',
})
const LOCATION = group('inventory.location', {
  location_name: 'customers.name',
  zone_tree: 'labels.fieldLocationPath',
  location_code: 'inventory.code',
  location_top: 'labels.fieldLocationTop',
  location_type: 'inventory.zoneType',
  'zone.effective_address': 'customers.address',
  'zone.effective_postal_code': 'customers.postalCode',
  'zone.effective_city': 'settings.company.city',
  'zone.effective_country': 'customers.country',
})
const jobFields = (name) => group(name, {
  'job.name': 'customers.name',
  'job.code': 'jobs.jobCode',
  'job.project': 'jobs.project',
  'job.status': 'common.status',
  'job.customer': 'customers.isCustomer',
  'job.contact': 'jobs.contactPerson',
  'job.phone': 'customers.phone',
  'job.email': 'persons.email',
  'job.venue': 'labels.fieldVenue',
  'job.address': 'customers.address',
  'job.city': 'settings.company.city',
  'job.country': 'customers.country',
  'job.place': 'jobs.locationInVenue',
  'job.dates': 'labels.fieldDates',
  'job.start': 'jobs.startDate',
  'job.end': 'jobs.endDate',
  'job.notes': 'common.notes',
})
// The label itself, whatever it is for
const PRINT = group('labels.fieldThisLabel', {
  'print.date': 'labels.fieldToday',
  'print.time': 'activity.time',
  'print.user': 'labels.fieldPrintedBy',
  'print.number': 'labels.fieldLabelNumber',
  'print.count': 'labels.fieldLabelCount',
})
const DEVICE = [
  ...own({
    asset_tag: 'inventory.deviceDialog.assetTag',
    serial_number: 'inventory.deviceDialog.serialNumber',
    barcode: 'inventory.barcode',
    qr_code: 'inventory.qrCode',
    rfid: 'inventory.deviceDialog.rfid',
    condition: 'inventory.condition',
    status: 'common.status',
    owner_name: 'inventory.owner',
    parent_component_asset_tag: 'labels.fieldPartOf',
    pre_prep: 'inventory.deviceDialog.prePrep',
    notes: 'common.notes',
    id: 'labels.fieldId',
  }),
  ...PRODUCT,
  ...LOCATION,
  ...group('inventory.case', {
    case_name: 'customers.name',
    case_asset_tag: 'inventory.deviceDialog.assetTag',
  }),
  ...group('inventory.tabs.maintenance', {
    'maintenance.last': 'labels.fieldLastDone',
    'maintenance.last_type': 'labels.fieldLastType',
    'maintenance.next': 'labels.fieldNextDue',
    'maintenance.next_type': 'labels.fieldNextType',
    maintenance_interval_days: 'scan.maintenanceIntervalDays',
    usage_hours: 'inventory.deviceDialog.usageHours',
  }),
  ...group('inventory.infoDialogs.purchase', {
    purchase_date: 'inventory.deviceDialog.purchaseDate',
    purchase_price: 'inventory.deviceDialog.purchasePrice',
    purchased_from: 'inventory.deviceDialog.purchasedFrom',
    supplier_name: 'inventory.columnSupplier',
    warranty_end_date: 'inventory.deviceDialog.warrantyEnd',
    retire_date: 'inventory.deviceDialog.retireDate',
    finance_company: 'inventory.deviceDialog.financeCompany',
    finance_ref: 'inventory.deviceDialog.financeRef',
    finance_upto: 'inventory.deviceDialog.financeUpTo',
  }),
  ...jobFields('finance.job'),
]
const CONTENTS = group('labels.fieldContents', {
  contents_names: 'labels.fieldContentsNames',
  contents_text: 'labels.fieldContentsText',
  contents_tags: 'labels.fieldAssetTags',
  contents_count: 'labels.fieldContentsCount',
  contents_products: 'labels.fieldContentsProducts',
  contents_weight: 'labels.fieldContentsWeight',
  contents_value: 'labels.fieldContentsValue',
})
const TOTAL_WEIGHT = group('labels.fieldContents', { total_weight: 'labels.fieldTotalWeight' })
const FIELDS = {
  device: DEVICE,
  case: [...DEVICE, ...CONTENTS, ...TOTAL_WEIGHT],
  job: [...jobFields(undefined), ...CONTENTS],
  product: [
    ...own({
      name: 'customers.name',
      sku: 'inventory.sku',
      category: 'inventory.category',
      brand: 'inventory.brand',
      manufacturer: 'inventory.manufacturer',
      description: 'jobs.description',
      barcode: 'inventory.barcode',
      supplier_name: 'inventory.columnSupplier',
      owner_name: 'inventory.owner',
      weight_kg: 'scan.weightKg',
      size: 'labels.fieldSize',
      width_cm: 'inventory.zoneWidth',
      depth_cm: 'inventory.zoneDepth',
      height_cm: 'inventory.zoneHeight',
      power_consumption_watts: 'scan.powerWatts',
      product_type: 'inventory.type',
      product_accessories: 'inventory.accessories',
      product_components: 'inventory.components',
      product_specs: 'labels.fieldAllSpecs',
      maintenance_interval_days: 'scan.maintenanceIntervalDays',
      id: 'labels.fieldId',
    }),
    ...group('labels.fieldStock', {
      stored_in: 'labels.fieldStoredIn',
      in_stock: 'labels.fieldInStock',
      out: 'labels.fieldOut',
      total: 'labels.fieldTotal',
      min_stock_level: 'inventory.minStockLevel',
      min_order_qty: 'inventory.minOrderQty',
      asset_tags: 'labels.fieldAssetTags',
    }),
    ...group('labels.fieldPrices', {
      daily_rate: 'inventory.dailyRate',
      replace_cost: 'inventory.replacementCost',
    }),
  ],
  location: [
    ...own({
      name: 'customers.name',
      code: 'inventory.code',
      zone_tree: 'labels.fieldLocationPath',
      location_top: 'labels.fieldLocationTop',
      zone_type: 'inventory.zoneType',
      barcode: 'inventory.barcode',
      qr_code: 'inventory.qrCode',
      rfid: 'inventory.zoneRfid',
      effective_address: 'customers.address',
      effective_postal_code: 'customers.postalCode',
      effective_city: 'settings.company.city',
      effective_country: 'customers.country',
      effective_latitude: 'inventory.latitude',
      effective_longitude: 'inventory.longitude',
      id: 'labels.fieldId',
    }),
    ...group('inventory.parentLocation', {
      parent_name: 'customers.name',
      parent_code: 'inventory.code',
    }),
    ...CONTENTS,
  ],
}
// What a part of a label can be repeated for, in a location or a case. Everything below it counts too.
const REPEATS = [
  ['contents', 'labels.repeatProducts', 'labels.repeatProductsFields', [
    ...own({
      quantity: 'inventory.quantity',
      asset_tags: 'labels.fieldAssetTags',
      location_name: 'labels.fieldWhere',
    }),
    ...PRODUCT,
  ]],
  ['content_devices', 'labels.repeatDevices', 'labels.repeatDevicesFields', DEVICE],
]
const COMPANY = {
  company_name: 'customers.name',
  contact_phone: 'settings.company.phone',
  contact_email: 'persons.email',
  website: 'settings.company.website',
  address_line1: 'customers.address',
  address_line2: 'settings.company.addressLine2',
  postal_code: 'settings.company.postalCode',
  city: 'settings.company.city',
  country: 'customers.country',
  vat_number: 'settings.company.vatNumber',
  currency: 'finance.currency',
}
// What identifies an item, for a new barcode or QR code
const CODES = ['asset_tag', 'sku', 'code', 'job.code']

/** The specifications that at least one of the products has, in the groups that the product dialog shows them in */
function specFields(products, t) {
  const fields = new Map()
  for (const { specs } of products) {
    for (const { label: name, fields: inGroup } of productSpecDisplayGroups(specs, t)) {
      for (const { key, label } of inGroup) {
        if (!fields.has(key)) fields.set(key, { key: `product_spec.${key}`, label, group: `${t('inventory.specs')}, ${name}` })
      }
    }
  }
  return [...fields.values()]
}

/**
 * The fields of a type of item. `rows` are there for the custom fields, `products` for their specifications, and
 * `used` are the keys in a design: an older one may show something that is not in the list.
 */
export function labelFields(entity, rows, used, t, products = []) {
  const fields = [...named(FIELDS[entity], t), ...(['location', 'job'].includes(entity) ? [] : specFields(products, t))]
  const add = (key, label, inGroup) => {
    if (!fields.some((field) => field.key === key)) fields.push({ key, label, ...(inGroup && { group: inGroup }) })
  }
  for (const row of rows.slice(0, 120)) {
    for (const key of Object.keys(row.custom_fields || {})) add(`custom_fields.${key}`, key, t('inventory.customFields'))
  }
  for (const [key, label] of Object.entries(COMPANY)) add(`business.${key}`, t(label), t('jobs.company'))
  fields.push(...named(PRINT, t))
  for (const key of used) add(key, key)
  return fields
}
const named = (fields, t) => fields.map(([key, label, inGroup]) => ({
  key,
  label: t(label),
  ...(inGroup && { group: t(inGroup) }),
  code: CODES.includes(key),
}))

export const labelRepeats = (entity, t, products = []) => (['location', 'case', 'job'].includes(entity) ? REPEATS : []).map(([key, label, title, fields]) => ({
  key,
  label: t(label),
  fieldsTitle: t(title),
  fields: [...named(fields, t), ...specFields(products, t)],
}))

export const labelLogos = (t) => [
  { key: 'business.logo_url', label: t('labels.logoDefault') },
  { key: 'business.logo_light_wide_url', label: t('labels.logoLightWide') },
  { key: 'business.logo_light_small_url', label: t('labels.logoLightSmall') },
  { key: 'business.logo_dark_wide_url', label: t('labels.logoDarkWide') },
  { key: 'business.logo_dark_small_url', label: t('labels.logoDarkSmall') },
]

/** The sheets of labels that a design can be printed on. */
export const SHEETS = Object.values(PRESETS).filter(({ mode }) => mode === 'grid')

export const labelSizes = (t) => {
  const sheets = SHEETS.map(({ labelW, labelH, cols, rows }) => ({ widthMm: labelW, heightMm: labelH, name: t('labels.sheetName', { cols, rows }) }))
  return [...labelRolls(), ...sheets]
}

const text = (value, x, y, w, h, size, more) => ({ kind: 'text', text: value, x, y, w, h, size, ...more })
const qrcode = (value, x, y, side) => ({ kind: 'qrcode', text: value, x, y, w: side, h: side })
const list = (source, x, y, w, h, elements) => ({ kind: 'repeat', source, direction: 'down', line: true, x, y, w, h, elements })
const bold = { bold: true }

// The names of the ready-made designs that the shared package has
const READY = {
  standard: 'labels.readyStandard',
  barcode: 'labels.readyBarcode',
  qr: 'labels.readyQr',
  text: 'labels.readyText',
  owner: 'labels.readyOwner',
  small: 'labels.readySmall',
  large: 'labels.readyLarge',
  largeBarcode: 'labels.readyLargeBarcode',
  sign: 'labels.readySign',
  upright: 'labels.readyUpright',
  long: 'labels.readyLong',
  strip: 'labels.readyStrip',
  flag: 'labels.readyFlag',
  banner: 'labels.readyBanner',
  framed: 'labels.readyFramed',
}
const OWNER = { owner: '{business.company_name}', contact: '{business.contact_phone}', logo: 'business.logo_url' }
const DEVICE_TEXTS = { ...OWNER, title: '{product_name}', code: '{asset_tag}', details: '{zone_tree}', more: '{product_manufacturer} · {serial_number}' }
const TEXTS = {
  device: DEVICE_TEXTS,
  case: DEVICE_TEXTS,
  product: { ...OWNER, title: '{name}', code: '{sku}', details: '{manufacturer}', more: '{category}' },
  // A location doesn't leave the house, so it needs no owner.
  job: { ...OWNER, title: '{job.name}', code: '{job.code}', details: '{job.dates}', more: '{job.venue}' },
  location: { title: '{name}', code: '{code}', details: '{zone_tree}', logo: 'business.logo_url' },
}

/** What is in a location or a case, on a label as long as the list */
const contents = (title, under, code, quantity = true) => ({
  widthMm: 62,
  heightMm: 40,
  grow: 'height',
  elements: [
    text(title, 3, 3, 38, 9, 5, { ...bold, lines: 2 }),
    text(under, 3, 13, 38, 6, 3, { lines: 2 }),
    qrcode(code, 43, 3, 16),
    list('contents', 3, 22, 56, 6, quantity
      ? [text('{quantity}', 0, 1, 9, 4, 3.6, bold), text('{product_name}', 10, 1, 46, 4, 3.4)]
      : [text('{product_name}', 0, 1, 56, 4, 3.4)]),
  ],
})
const devicesInside = (title, under, code) => ({
  widthMm: 62,
  heightMm: 40,
  grow: 'height',
  elements: [
    text(title, 3, 3, 38, 9, 5, { ...bold, lines: 2 }),
    text(under, 3, 13, 38, 6, 3, { lines: 2 }),
    qrcode(code, 43, 3, 16),
    list('content_devices', 3, 22, 56, 9, [text('{asset_tag}', 0, 0.7, 56, 4, 3.6, bold), text('{product_name}', 0, 4.8, 56, 3.5, 3)]),
  ],
})
/** What it is and how large and heavy, for something that isn't known by its looks */
const facts = (t, { title, code, maker, prefix, power }) => ({
  widthMm: 62,
  heightMm: 40,
  elements: [
    text(title, 3, 3.5, 38, 9.5, 4.6, { ...bold, lines: 2 }),
    text(maker, 3, 13.5, 38, 4, 3.2),
    text(code, 3, 18, 38, 4.5, 4, bold),
    qrcode(code, 43, 3.5, 16),
    { kind: 'line', x: 3, y: 24, w: 56, h: 0.3 },
    text(`{${prefix}size}`, 3, 25.5, 56, 4.5, 3.6),
    text(`${t('scan.weightKg')}: {${prefix}weight_kg}`, 3, 31, 28, 4.5, 3.6),
    ...(power ? [text(`${t('scan.powerWatts')}: {${power}}`, 32, 31, 27, 4.5, 3.6)] : []),
  ],
})
/** The length in large, for cables. Folded around the cable it can be read from both sides. */
const cable = (code) => ({
  widthMm: 62,
  heightMm: 29,
  elements: [
    ...[0, 180].flatMap((rotate) => {
      const x = rotate ? 33 : 3
      return [
        text('{product_spec.length_m}', x, rotate ? 14 : 3.5, 26, 11.5, 11, { ...bold, align: 'center', rotate }),
        text(code, x, rotate ? 4 : 17, 26, 8, 4, { align: 'center', rotate, lines: 2 }),
      ]
    }),
    { kind: 'line', x: 31, y: 4, w: 0.2, h: 21 },
  ],
})
const service = (t) => ({
  widthMm: 62,
  heightMm: 29,
  elements: [
    text('{asset_tag}', 3, 3.5, 37, 5, 4.6, bold),
    text('{product_name}', 3, 9, 37, 4, 3),
    text(`${t('labels.fieldLastDone')}: {maintenance.last}`, 3, 14.5, 37, 4.5, 3.4),
    text(`${t('labels.fieldNextDue')}: {maintenance.next}`, 3, 19.5, 37, 5.5, 4, bold),
    qrcode('{asset_tag}', 42, 6, 17),
  ],
})
const serial = (t) => ({
  widthMm: 62,
  heightMm: 29,
  elements: [
    text('{product_manufacturer} {product_name}', 3, 3.5, 56, 5, 4, bold),
    text(`${t('inventory.deviceDialog.serialNumber')}: {serial_number}`, 3, 9, 56, 4, 3.2),
    { kind: 'barcode', text: '{asset_tag}', x: 3, y: 14, w: 56, h: 7 },
    text('{asset_tag}', 3, 21.5, 56, 4, 3.6, { align: 'center' }),
  ],
})
const home = {
  widthMm: 62,
  heightMm: 29,
  elements: [
    text('{location_code}', 3, 3.5, 37, 10, 9, bold),
    text('{zone_tree}', 3, 14, 37, 4, 3),
    text('{product_name}', 3, 18.5, 37, 3.5, 3),
    text('{asset_tag}', 3, 22, 37, 3.5, 3),
    qrcode('{asset_tag}', 42, 6, 17),
  ],
}
/** Where it is going, with how many there are when several are printed together */
const transport = (name, code, weight) => ({
  widthMm: 100,
  heightMm: 62,
  elements: [
    text('{job.name}', 4, 4, 66, 15, 8, { ...bold, lines: 2 }),
    text('{job.venue}', 4, 20, 66, 6, 5, bold),
    text('{job.address} {job.city}', 4, 26.5, 66, 5, 4),
    text('{job.place}', 4, 32, 66, 5, 4),
    text('{job.dates}', 4, 37.5, 66, 5, 4),
    qrcode(code, 73, 4, 23),
    text('{print.number} / {print.count}', 72, 30, 24, 9, 8, { ...bold, align: 'center' }),
    { kind: 'line', x: 4, y: 43.5, w: 92, h: 0.4 },
    ...(name ? [text(name, 4, 45, 60, 6, 5, bold), text(code, 4, 51.5, 60, 5.5, 4.6)] : [text(code, 4, 45, 60, 10, 9, bold)]),
    ...(weight ? [text(weight, 66, 45, 30, 6, 5, { ...bold, align: 'right' })] : []),
    text('{business.company_name}', 66, 51.5, 30, 5, 3.4, { align: 'right' }),
  ],
})
const address = {
  widthMm: 100,
  heightMm: 62,
  elements: [
    text('{business.company_name}', 4, 4, 60, 4, 3.4),
    text('{business.address_line1}, {business.postal_code} {business.city}', 4, 8.5, 60, 4, 3.2),
    { kind: 'logo', source: 'business.logo_url', x: 68, y: 4, w: 28, h: 12 },
    { kind: 'line', x: 4, y: 18, w: 92, h: 0.4 },
    text('{job.customer}', 4, 20, 92, 9, 8, bold),
    text('{job.contact}', 4, 30, 92, 6, 5.5),
    text('{job.venue}', 4, 37, 92, 6, 5.5),
    text('{job.address}', 4, 43.5, 92, 6, 5.5),
    text('{job.city}', 4, 50, 92, 7, 6, bold),
  ],
}
const caseSign = (t) => ({
  widthMm: 100,
  heightMm: 62,
  elements: [
    text('{product_name}', 4, 4, 64, 18, 9, { ...bold, lines: 2 }),
    text('{asset_tag}', 4, 23, 64, 8, 7),
    qrcode('{asset_tag}', 71, 4, 25),
    { kind: 'line', x: 4, y: 32.5, w: 92, h: 0.4 },
    text('{contents_text}', 4, 34, 92, 16, 4.4, { lines: 3 }),
    text(`${t('labels.fieldTotalWeight')}: {total_weight}`, 4, 51.5, 92, 6, 5, bold),
  ],
})
const DEVICE_OWN = (t, power) => [
  ['labels.readyService', service(t)],
  ['labels.readySerial', serial(t)],
  [power ? 'labels.readyFacts' : 'labels.readySize', facts(t, { title: '{product_name}', code: '{asset_tag}', maker: '{product_manufacturer}', prefix: 'product_', power })],
  ['labels.readyHome', home],
]
const OWN = {
  device: (t) => [...DEVICE_OWN(t, 'product_power_watts'), ['labels.readyCable', cable('{asset_tag}')]],
  job: () => [
    ['labels.readyTransport', transport('', '{job.code}')],
    ['labels.readyAddress', address],
    ['labels.readyContents', contents('{job.name}', '{job.venue} · {job.dates}', '{job.code}')],
    ['labels.readyDevicesInside', devicesInside('{job.name}', '{job.venue} · {job.dates}', '{job.code}')],
  ],
  product: (t) => [['labels.readyPrice', {
    widthMm: 62,
    heightMm: 29,
    elements: [
      text('{name}', 3, 3.5, 37, 10, 4.8, { ...bold, lines: 2 }),
      text('{sku}', 3, 14, 37, 4, 3.2),
      text(`${t('inventory.dailyRate')}: {daily_rate} {business.currency}`, 3, 19.5, 37, 6, 4.5, bold),
      qrcode('{sku}', 42, 6, 17),
    ],
  }],
  ['labels.readyShelf', {
    widthMm: 62,
    heightMm: 29,
    elements: [
      text('{name}', 3, 3.5, 56, 5.5, 4.6, bold),
      { kind: 'barcode', text: '{sku}', x: 3, y: 9.5, w: 56, h: 7.5 },
      text('{sku}', 3, 17.5, 28, 3.5, 3),
      text('{stored_in}', 32, 17.5, 27, 3.5, 3, { align: 'right' }),
      text(`${t('inventory.minStockLevel')}: {min_stock_level}`, 3, 21.5, 56, 4, 3.4, bold),
    ],
  }],
  ['labels.readyFacts', facts(t, { title: '{name}', code: '{sku}', maker: '{manufacturer}', prefix: '', power: 'power_consumption_watts' })],
  ['labels.readyCable', cable('{sku}')]],
  location: () => [
    ['labels.readyContents', contents('{name}', '{zone_tree}', '{code}')],
    ['labels.readyContentsNames', contents('{name}', '{zone_tree}', '{code}', false)],
    ['labels.readyDevicesInside', devicesInside('{name}', '{zone_tree}', '{code}')],
  ],
  case: (t) => [
    ['labels.readyCaseSign', caseSign(t)],
    ['labels.readyTransport', transport('{product_name}', '{asset_tag}', '{total_weight} kg')],
    ['labels.readyContents', contents('{product_name}', '{asset_tag}', '{asset_tag}')],
    ['labels.readyContentsNames', contents('{product_name}', '{asset_tag}', '{asset_tag}', false)],
    ['labels.readyDevicesInside', devicesInside('{product_name}', '{asset_tag}', '{asset_tag}')],
    ...DEVICE_OWN(t),
  ],
}

// Designs of the shared package that make no sense for a type of item
const NOT_FOR = { location: ['flag'], job: ['owner', 'flag'], case: ['flag'] }

/** The ready-made designs for a type of item. The first one is what a new label starts with. */
export function readyMadeLabels(entity, t, products = []) {
  const cables = products.some(({ specs }) => specs?.length_m)
  const [first, ...rest] = readyDesigns(TEXTS[entity]).filter(({ key }) => !NOT_FOR[entity]?.includes(key)).map(({ key, design }) => ({ label: t(READY[key]), design }))
  const make = Object.hasOwn(OWN, entity) ? OWN[entity] : null
  const designs = typeof make === 'function' ? make(t) : []
  const own = designs.filter(([label]) => cables || label !== 'labels.readyCable').map(([label, design]) => ({ label: t(label), design: createDesign(design) }))
  return [first, ...own, ...rest]
}

export const labelEditorTexts = (t) => {
  const own = (key, values) => t(`labels.editor.${key}`, values)
  return {
    undo: t('autosave.undo'),
    redo: t('autosave.redo'),
    readyMade: own('readyMade'),
    readyMadeHelp: own('readyMadeHelp'),
    close: t('app.actions.close'),
    add: t('app.actions.add'),
    kinds: {
      text: t('settings.customFields.valueType_text'),
      qrcode: t('labels.kindQrCode'),
      barcode: t('labels.kindBarcode'),
      logo: t('labels.logoName'),
      picture: own('kindPicture'),
      line: own('kindLine'),
      box: own('kindBox'),
      repeat: own('kindRepeat'),
    },
    addToRepeat: own('addToRepeat'),
    inRepeat: own('inRepeat'),
    oneForEach: own('oneForEach'),
    direction: own('direction'),
    toTheRight: own('toTheRight'),
    downwards: own('downwards'),
    spacing: own('spacing'),
    lineBetween: own('lineBetween'),
    previousLabel: own('previousLabel'),
    nextLabel: own('nextLabel'),
    severalLabels: (count) => own('severalLabels', { count }),
    fitContent: own('fitContent'),
    ownSize: own('ownSize'),
    tight: own('tight'),
    newText: t('settings.customFields.valueType_text'),
    searchFields: own('searchFields'),
    stage: own('stage'),
    zoomIn: t('app.actions.zoomIn'),
    zoomOut: t('app.actions.zoomOut'),
    zoomFit: own('zoomFit'),
    previousItem: own('previousItem'),
    nextItem: own('nextItem'),
    anyLength: own('anyLength'),
    label: own('label'),
    labelSize: own('labelSize'),
    atLeast: own('atLeast'),
    turnLabel: own('turnLabel'),
    help: own('help'),
    shows: own('shows'),
    insertField: own('insertField'),
    unknownField: own('unknownField'),
    size: own('textSize'),
    look: own('look'),
    bold: t('reports.styleBold'),
    left: t('reports.alignLeft'),
    center: t('reports.alignCenter'),
    right: t('reports.alignRight'),
    top: own('top'),
    middle: own('middle'),
    bottom: own('bottom'),
    fit: own('fit'),
    lines: own('lines'),
    whichLogo: own('whichLogo'),
    invert: own('invert'),
    fill: own('fill'),
    stroke: own('stroke'),
    radius: own('radius'),
    otherPicture: own('otherPicture'),
    photo: own('photo'),
    badPicture: own('badPicture'),
    several: own('several'),
    severalHelp: own('severalHelp'),
    lineUp: own('lineUp'),
    alignLeft: own('alignLeft'),
    alignCenter: own('alignCenter'),
    alignRight: own('alignRight'),
    alignTop: own('alignTop'),
    alignMiddle: own('alignMiddle'),
    alignBottom: own('alignBottom'),
    spreadAcross: own('spreadAcross'),
    spreadDown: own('spreadDown'),
    chosen: (count) => own('chosen', { count }),
    place: own('place'),
    fromLeft: own('fromLeft'),
    fromTop: own('fromTop'),
    width: t('inventory.warehouse3d.editor.width'),
    height: t('inventory.warehouse3d.editor.height'),
    turn: t('inventory.warehouse3d.plan.turn'),
    copy: t('app.actions.copy'),
    remove: t('app.actions.remove'),
    problems: {
      'bad-barcode': own('problemBadBarcode'),
      'bad-qrcode': own('problemBadQrcode'),
      'close-code': own('problemCloseCode'),
      'no-value': own('problemNoValue'),
      'small-code': own('problemSmallCode'),
      hidden: own('problemHidden'),
      'text-cut': own('problemTextCut'),
      outside: own('problemOutside'),
    },
    number: numberLabels(t),
  }
}

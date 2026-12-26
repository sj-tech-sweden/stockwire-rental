// What this app gives to the shared label editor (EcLabelEditor in @sj-tech-sweden/ui): the fields that a label can
// show, the logos, the ready-made designs and the texts.
import { PRESETS, createDesign, labelRolls } from '@sj-tech-sweden/label-printing'
import { numberLabels } from './field-labels'

const DEVICE = {
  product_name: 'inventory.product',
  asset_tag: 'inventory.deviceDialog.assetTag',
  serial_number: 'inventory.deviceDialog.serialNumber',
  location_name: 'inventory.location',
  zone_tree: 'labels.fieldLocationPath',
  product_sku: 'inventory.sku',
  product_category: 'inventory.category',
  product_brand: 'inventory.brand',
  product_description: 'projects.description',
  barcode: 'inventory.barcode',
  qr_code: 'inventory.qrCode',
  rfid: 'inventory.deviceDialog.rfid',
  condition: 'inventory.condition',
  status: 'common.status',
  purchase_date: 'inventory.deviceDialog.purchaseDate',
  warranty_end_date: 'inventory.deviceDialog.warrantyEnd',
  notes: 'common.notes',
  id: 'labels.fieldId',
}
const FIELDS = {
  device: DEVICE,
  case: DEVICE,
  product: {
    name: 'inventory.product',
    sku: 'inventory.sku',
    category: 'inventory.category',
    brand: 'inventory.brand',
    manufacturer: 'inventory.manufacturer',
    barcode: 'inventory.barcode',
    daily_rate: 'inventory.dailyRate',
    replace_cost: 'inventory.replacementCost',
    weight_kg: 'scan.weightKg',
    power_consumption_watts: 'scan.powerWatts',
    id: 'labels.fieldId',
  },
  location: {
    name: 'inventory.location',
    code: 'inventory.code',
    zone_type: 'inventory.zoneType',
    barcode: 'inventory.barcode',
    qr_code: 'inventory.qrCode',
    rfid: 'inventory.zoneRfid',
    effective_city: 'settings.company.city',
    id: 'labels.fieldId',
  },
}
const COMPANY = {
  company_name: 'customers.name',
  contact_phone: 'settings.company.phone',
  contact_email: 'persons.email',
  website: 'settings.company.website',
  address_line1: 'customers.address',
  postal_code: 'settings.company.postalCode',
  city: 'settings.company.city',
  vat_number: 'settings.company.vatNumber',
  currency: 'finance.currency',
}
// What identifies an item, for a new barcode or QR code
const CODES = ['asset_tag', 'sku', 'code']

/**
 * The fields of a type of item. `rows` are there for the custom fields, and `used` are the keys in a design:
 * an older one may show something that is not in the list.
 */
export function labelFields(entity, rows, used, t) {
  const fields = Object.entries(FIELDS[entity]).map(([key, label]) => ({ key, label: t(label), code: CODES.includes(key) }))
  const add = (key, label) => { if (!fields.some((field) => field.key === key)) fields.push({ key, label }) }
  for (const row of rows.slice(0, 120)) {
    for (const key of Object.keys(row.custom_fields || {})) add(`custom_fields.${key}`, key)
  }
  for (const [key, label] of Object.entries(COMPANY)) add(`business.${key}`, t('labels.companyField', { field: t(label) }))
  for (const key of used) add(key, key)
  return fields
}

export const labelLogos = (t) => [
  { key: 'business.logo_url', label: t('labels.logoDefault') },
  { key: 'business.logo_light_wide_url', label: t('labels.logoLightWide') },
  { key: 'business.logo_light_small_url', label: t('labels.logoLightSmall') },
  { key: 'business.logo_dark_wide_url', label: t('labels.logoDarkWide') },
  { key: 'business.logo_dark_small_url', label: t('labels.logoDarkSmall') },
]

export const labelSizes = (t) => {
  const { labelW: widthMm, labelH: heightMm } = PRESETS['a4-3x8']
  return [...labelRolls(), { widthMm, heightMm, name: t('labels.sheetName') }]
}

const text = (value, x, y, w, h, size, more) => ({ kind: 'text', text: value, x, y, w, h, size, ...more })
const barcode = (value, x, y, w, h) => ({ kind: 'barcode', text: value, x, y, w, h })
const qrcode = (value, x, y, side) => ({ kind: 'qrcode', text: value, x, y, w: side, h: side })
const bold = { bold: true }

const small = (elements) => ({ widthMm: 62, heightMm: 29, elements })
const large = (elements) => ({ widthMm: 100, heightMm: 62, elements })
const long = (name, code) => ({
  widthMm: 40,
  heightMm: 29,
  grow: 'width',
  elements: [
    qrcode(`{${code}}`, 2.5, 3.5, 22),
    text(`{${name}}`, 27, 4, 120, 10, 8, bold),
    text(`{${code}}`, 27, 16, 120, 8, 6),
  ],
})

const deviceDesigns = () => [
  ['labels.readyDevice', small([
    text('{product_name}', 3, 3.5, 36, 5.5, 4.5, bold),
    text('{asset_tag} · {location_name}', 3, 9.5, 36, 4, 3),
    barcode('{asset_tag}', 3, 14.5, 36, 11),
    qrcode('{asset_tag}', 41, 3.5, 18),
    text('{business.company_name}', 41, 22, 18, 3.5, 2.5, { align: 'center' }),
  ])],
  ['labels.readyDeviceDetailed', large([
    text('{product_name}', 5, 4, 62, 14, 7, { ...bold, lines: 2 }),
    text('{asset_tag}', 5, 19, 62, 7, 6),
    barcode('{asset_tag}', 5, 27, 62, 16),
    text('{product_brand} · {serial_number}', 5, 45, 62, 5, 4),
    text('{location_name}', 5, 51, 62, 5, 4),
    qrcode('{asset_tag}', 70, 5, 25),
    { kind: 'logo', source: 'business.logo_url', x: 70, y: 40, w: 25, h: 16 },
  ])],
  ['labels.readyLong', long('product_name', 'asset_tag')],
]
const DESIGNS = {
  device: deviceDesigns,
  case: deviceDesigns,
  product: (t) => [
    ['labels.readyProduct', small([
      text('{name}', 3, 3.5, 56, 6, 5, bold),
      text('{sku}', 3, 10, 56, 4, 3),
      barcode('{sku}', 3, 14.5, 56, 11),
    ])],
    ['labels.readyProductPrice', large([
      text('{name}', 5, 4, 90, 15, 7, { ...bold, lines: 2 }),
      text('{brand} · {category}', 5, 20, 90, 6, 4.5),
      barcode('{sku}', 5, 27, 60, 18),
      text('{sku}', 5, 46, 60, 5, 4),
      text(`${t('inventory.dailyRate')}: {daily_rate} {business.currency}`, 5, 52, 60, 6, 5, bold),
      qrcode('{sku}', 70, 29, 25),
    ])],
    ['labels.readyLong', long('name', 'sku')],
  ],
  location: () => [
    ['labels.readyLocation', small([
      text('{name}', 3, 3.5, 36, 13, 6, { ...bold, lines: 2 }),
      text('{code}', 3, 18, 36, 7, 5),
      qrcode('{code}', 41, 5.5, 18),
    ])],
    ['labels.readyLocationSign', large([
      text('{name}', 5, 5, 90, 24, 16, { ...bold, align: 'center', lines: 2 }),
      text('{code}', 5, 33, 58, 10, 9, bold),
      barcode('{code}', 5, 44, 58, 13),
      qrcode('{code}', 68, 31, 26),
    ])],
    ['labels.readyLong', long('name', 'code')],
  ],
}

/** The ready-made designs for a type of item. */
export const readyMadeLabels = (entity, t) =>
  DESIGNS[entity](t).map(([label, design]) => ({ label: t(label), design: createDesign(design) }))

// Nothing in this app is repeated on a label, so the texts for that are left out.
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
      line: own('kindLine'),
    },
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
    fit: own('fit'),
    lines: own('lines'),
    whichLogo: own('whichLogo'),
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
      'small-code': own('problemSmallCode'),
      'text-cut': own('problemTextCut'),
      outside: own('problemOutside'),
    },
    number: numberLabels(t),
  }
}

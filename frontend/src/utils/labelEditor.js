// What this app gives to the shared label editor (EcLabelEditor in @sj-tech-sweden/ui): the fields that a label can
// show, the logos, the ready-made designs and the texts.
import { PRESETS, createDesign, labelRolls, readyDesigns } from '@sj-tech-sweden/label-printing'
import { numberLabels } from './field-labels'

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
  product_daily_rate: 'inventory.dailyRate',
  product_replace_cost: 'inventory.replacementCost',
})
const LOCATION = group('inventory.location', {
  location_name: 'customers.name',
  zone_tree: 'labels.fieldLocationPath',
  location_code: 'inventory.code',
  'zone.zone_type': 'inventory.zoneType',
  'zone.effective_address': 'customers.address',
  'zone.effective_city': 'settings.company.city',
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
    purchase_date: 'inventory.deviceDialog.purchaseDate',
    warranty_end_date: 'inventory.deviceDialog.warrantyEnd',
    owner_name: 'inventory.owner',
    supplier_name: 'inventory.columnSupplier',
    notes: 'common.notes',
    id: 'labels.fieldId',
  }),
  ...PRODUCT,
  ...LOCATION,
  ...group('inventory.case', {
    case_name: 'customers.name',
    case_asset_tag: 'inventory.deviceDialog.assetTag',
  }),
]
const CONTENTS = group('labels.fieldContents', {
  contents_names: 'labels.fieldContentsNames',
  contents_text: 'labels.fieldContentsText',
  contents_tags: 'labels.fieldAssetTags',
  contents_count: 'labels.fieldContentsCount',
})
const FIELDS = {
  device: DEVICE,
  case: [...DEVICE, ...CONTENTS],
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
      power_consumption_watts: 'scan.powerWatts',
      id: 'labels.fieldId',
    }),
    ...group('labels.fieldStock', {
      stored_in: 'labels.fieldStoredIn',
      in_stock: 'labels.fieldInStock',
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
      zone_type: 'inventory.zoneType',
      barcode: 'inventory.barcode',
      qr_code: 'inventory.qrCode',
      rfid: 'inventory.zoneRfid',
      effective_address: 'customers.address',
      effective_city: 'settings.company.city',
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
  const fields = named(FIELDS[entity], t)
  const add = (key, label, inGroup) => {
    if (!fields.some((field) => field.key === key)) fields.push({ key, label, ...(inGroup && { group: inGroup }) })
  }
  for (const row of rows.slice(0, 120)) {
    for (const key of Object.keys(row.custom_fields || {})) add(`custom_fields.${key}`, key, t('inventory.customFields'))
  }
  for (const [key, label] of Object.entries(COMPANY)) add(`business.${key}`, t(label), t('jobs.company'))
  for (const key of used) add(key, key)
  return fields
}
const named = (fields, t) => fields.map(([key, label, inGroup]) => ({
  key,
  label: t(label),
  ...(inGroup && { group: t(inGroup) }),
  code: CODES.includes(key),
}))

export const labelRepeats = (entity, t) => (['location', 'case'].includes(entity) ? REPEATS : []).map(([key, label, title, fields]) => ({
  key,
  label: t(label),
  fieldsTitle: t(title),
  fields: named(fields, t),
}))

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
}
const OWNER = { owner: '{business.company_name}', contact: '{business.contact_phone}', logo: 'business.logo_url' }
const DEVICE_TEXTS = { ...OWNER, title: '{product_name}', code: '{asset_tag}', details: '{zone_tree}', more: '{product_manufacturer} · {serial_number}' }
const TEXTS = {
  device: DEVICE_TEXTS,
  case: DEVICE_TEXTS,
  product: { ...OWNER, title: '{name}', code: '{sku}', details: '{manufacturer}', more: '{category}' },
  // A location doesn't leave the house, so it needs no owner.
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
const OWN = {
  device: () => [],
  product: (t) => [['labels.readyPrice', {
    widthMm: 62,
    heightMm: 29,
    elements: [
      text('{name}', 3, 3.5, 37, 10, 4.8, { ...bold, lines: 2 }),
      text('{sku}', 3, 14, 37, 4, 3.2),
      text(`${t('inventory.dailyRate')}: {daily_rate} {business.currency}`, 3, 19.5, 37, 6, 4.5, bold),
      qrcode('{sku}', 42, 6, 17),
    ],
  }]],
  location: () => [
    ['labels.readyContents', contents('{name}', '{zone_tree}', '{code}')],
    ['labels.readyContentsNames', contents('{name}', '{zone_tree}', '{code}', false)],
    ['labels.readyDevicesInside', devicesInside('{name}', '{zone_tree}', '{code}')],
  ],
  case: () => [
    ['labels.readyContents', contents('{product_name}', '{asset_tag}', '{asset_tag}')],
    ['labels.readyContentsNames', contents('{product_name}', '{asset_tag}', '{asset_tag}', false)],
    ['labels.readyDevicesInside', devicesInside('{product_name}', '{asset_tag}', '{asset_tag}')],
  ],
}

/** The ready-made designs for a type of item. The first one is what a new label starts with. */
export function readyMadeLabels(entity, t) {
  const [first, ...rest] = readyDesigns(TEXTS[entity]).map(({ key, design }) => ({ label: t(READY[key]), design }))
  const own = OWN[entity](t).map(([label, design]) => ({ label: t(label), design: createDesign(design) }))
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
      line: own('kindLine'),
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

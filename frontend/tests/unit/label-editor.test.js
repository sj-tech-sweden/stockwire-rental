import { checkLabels, labelPages, unprintableMm } from '@sj-tech-sweden/label-printing'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'
import en from '../../src/i18n/locales/en.js'
import sv from '../../src/i18n/locales/sv.js'
import { labelEditorTexts, labelFields, labelRepeats, labelSizes, readyMadeLabels } from '../../src/utils/labelEditor'

setActivePinia(createPinia())
const { buildRowsByEntityType, designFor, labelContent, templatesFor } = await import('../../src/utils/labelPrint')
const { numbered } = await import('../../src/utils/labelPrint')
const { useInventoryStore } = await import('../../src/stores/inventory')
const { useJobsStore } = await import('../../src/stores/jobs')
const { useProjectsStore } = await import('../../src/stores/projects')
const { useVenuesStore } = await import('../../src/stores/venues')

const translate = (messages) => (path, values = {}) => {
  const text = path.split('.').reduce((from, key) => from?.[key], messages)
  if (typeof text !== 'string') throw new Error(`No text for ${path}`)
  return text.replace(/\{(\w+)\}/g, (all, key) => values[key] ?? all)
}
const languages = { en: translate(en), sv: translate(sv) }
const t = languages.en

// A canvas that measures text is not there: the package then makes a guess.
HTMLCanvasElement.prototype.getContext = () => null

Object.assign(useInventoryStore(), {
  products: [
    { id: 1, sku: 'MH-300', name: 'Moving light 300 W', brand: 'Robe', manufacturer: 'Robe lighting', category: 'lights', width_cm: '40', depth_cm: '30', height_cm: '60.5', weight_kg: '21.50', replace_cost: '1000.00', in_store_devices: 2, specs: { lt_dmx_channels: 24, lt_rgbwa: true }, accessories: [{ quantity: 2, accessory_name: 'Clamp' }] },
    { id: 2, sku: 'SPK-0012', name: 'Speaker 12 inch', brand: 'Meyer', category: 'audio', daily_rate: '150.00' },
    { id: 3, sku: 'CAB-10', name: 'Cable 10 m', tracking_mode: 'bulk', on_hand_quantity: 25, out_quantity: 5, weight_kg: '0.5', specs: { length_m: 10, connector_a: 'XLR 3-pin' } },
    { id: 4, sku: 'CASE-1', name: 'Flight case', product_type: 'case', weight_kg: 30 },
  ],
  zones: [{ id: 1, code: 'A', name: 'Hall A' }, { id: 2, code: 'B3', name: 'Shelf B3', parent_id: 1 }, { id: 3, code: 'X', name: 'Loop', parent_id: 4 }, { id: 4, code: 'Y', name: 'Loop 2', parent_id: 3 }, { id: 5, code: 'V', name: 'Van' }],
  devices: [
    { id: 11, product_id: 1, asset_tag: 'LGT-0010', serial_number: 'A81-2207', location_zone_id: 2 },
    { id: 12, product_id: 1, asset_tag: 'LGT-0009', serial_number: '', location_zone_id: 1, case_device_id: 14 },
    { id: 13, product_id: 2, asset_tag: 'SPK-1', location_zone_id: 2, effective_owner: { id: 5, name: 'Kim' } },
    { id: 14, product_id: 4, asset_tag: 'CASE-7', serial_number: 'C-1', current_job_id: 7, current_job_code: 'JOB-7', status: 'in_use', condition: 'good' },
    { id: 15, product_id: 4, asset_tag: 'CASE-8', location_zone_id: 5 },
    { id: 16, product_id: 1, asset_tag: 'LGT-0011', case_device_id: 15 }, // where the case is
  ],
  maintenances: [
    { device_id: 11, maintenance_type: 'pat_test', status: 'completed', completed_date: '2026-01-10' },
    { device_id: 11, maintenance_type: 'inspection', status: 'completed', completed_date: '2026-06-01' },
    { device_id: 11, maintenance_type: 'pat_test', status: 'scheduled', scheduled_date: '2027-01-10' },
    { device_id: 11, maintenance_type: 'repair', status: 'cancelled', scheduled_date: '2026-12-01' },
  ],
  stockLevels: [{ product_id: 3, zone_id: 2, on_hand: 20 }, { product_id: 3, zone_id: 1, on_hand: 5 }],
})
useProjectsStore().projects = [{ id: 3, name: 'Tour' }]
useVenuesStore().venues = [{ id: 4, name: 'City Hall', address: 'Main street 1', city: 'Malmö' }]
useJobsStore().jobs = [{ id: 7, job_code: 'JOB-7', description: 'Summer concert', company_name: 'Tour Company', project_id: 3, venue_id: 4, start_date: '2027-06-11', end_date: '2027-06-13', status: 'in_progress' }]
const built = buildRowsByEntityType()
const { products } = useInventoryStore()
const rows = Object.fromEntries(Object.entries(built).map(([entity, [first]]) => [entity, first]))

// Fields that only the server fills in, which the devices below don't have
const ofTheServer = ['barcode', 'qr_code', 'rfid', 'condition', 'status', 'purchase_date', 'purchase_price', 'purchased_from', 'warranty_end_date', 'retire_date', 'finance_company', 'finance_ref', 'finance_upto', 'usage_hours', 'pre_prep', 'parent_component_asset_tag', 'supplier_name', 'notes', 'case_asset_tag']

describe.each(Object.keys(rows))('labels for a %s', (entity) => {
  it('have ready-made designs that show something, are whole on the label and can be scanned', () => {
    for (const { label, design } of readyMadeLabels(entity, t, products)) {
      const pages = labelPages(design, rows[entity], labelContent)
      expect(pages[0].parts.length, label).toBeGreaterThan(1)
      expect(checkLabels(pages, unprintableMm(design)), label).toEqual([])
      expect(design.elements.filter((element) => ['barcode', 'qrcode'].includes(element.kind)).length, label).toBeLessThan(2)
    }
  })

  it.each(Object.keys(languages))('name every field that a ready-made design uses, without two of the same name (%s)', (language) => {
    const fields = labelFields(entity, [], [], languages[language], products)
    const fullName = ({ group, label }) => `${group}: ${label}`.toLowerCase()
    const names = fields.map(fullName)
    expect(names.filter((name, index) => names.indexOf(name) !== index)).toEqual([])
    const keys = fields.map((field) => field.key)
    const repeats = labelRepeats(entity, languages[language], products)
    for (const repeat of repeats) {
      const labels = repeat.fields.map(fullName)
      expect(new Set(labels).size).toBe(labels.length)
      expect(repeat.fields.map((field) => field.key.split('.')[0]).filter((key) => !ofTheServer.includes(key) && !(key in rows[entity][repeat.key][0]))).toEqual([])
    }
    const used = readyMadeLabels(entity, t, products).flatMap(({ design }) => design.elements.flatMap((element) => [...(element.text ?? '').matchAll(/\{([^}]+)\}/g)].map(([, key]) => key)))
    expect(used.filter((key) => !keys.includes(key))).toEqual([])
  })
})

describe('what a label can show', () => {
  const show = (entity, id, source) => labelContent.value({ kind: 'text', source }, built[entity].find((row) => row.id === id))

  it('of a device: its manufacturer, size, owner and the whole way to its location', () => {
    expect(show('device', 11, 'product_manufacturer')).toBe('Robe lighting')
    expect(show('device', 11, 'zone_tree')).toBe('Hall A / Shelf B3')
    expect(show('device', 11, 'location_code')).toBe('B3')
    expect(show('device', 11, 'product_size')).toBe('40 × 30 × 60.5 cm')
    expect(show('device', 12, 'case_name')).toBe('Flight case')
    expect(show('device', 13, 'owner_name')).toBe('Kim')
  })

  it('of a device: when it was and is to be checked, its specifications, and the job it is on', () => {
    expect(show('device', 11, 'maintenance.last')).toBe('2026-06-01')
    expect(show('device', 11, 'maintenance.last_type')).toBe('Inspection')
    expect(show('device', 11, 'maintenance.next')).toBe('2027-01-10')
    expect(show('device', 13, 'maintenance.next')).toBe('')
    expect(show('device', 11, 'product_spec.lt_dmx_channels')).toBe('24')
    expect(show('device', 11, 'product_spec.lt_rgbwa')).toBe('True')
    expect(show('device', 11, 'product_accessories')).toBe('2 × Clamp')
    expect(show('device', 14, 'status')).toBe('In Use')
    expect(show('device', 14, 'job.venue')).toBe('City Hall')
    expect(show('device', 11, 'job.name')).toBe('')
  })

  it('of a job: where it is, and what is out on it, also what is packed in a case', () => {
    expect(show('job', 7, 'job.name')).toBe('Summer concert')
    expect(show('job', 7, 'job.dates')).toBe('2027-06-11 – 2027-06-13')
    expect(show('job', 7, 'job.city')).toBe('Malmö')
    expect(show('job', 7, 'contents_text')).toBe('1 × Flight case, 1 × Moving light 300 W')
  })

  it('of a product: its length, and how many are out', () => {
    expect(show('product', 3, 'product_spec.length_m')).toBe('10 m')
    expect(show('product', 3, 'out')).toBe(5)
    expect(show('product', 3, 'total')).toBe(30)
    expect(readyMadeLabels('product', t, []).some(({ label }) => label.startsWith('Cable length'))).toBe(false)
  })

  it('of the label itself: which one it is, without working out what no label asks for', () => {
    const [first, second] = numbered([built.case[0], built.case[1]])
    expect(labelContent.value({ kind: 'text', source: 'print.number' }, second)).toBe(2)
    expect(labelContent.value({ kind: 'text', source: 'print.count' }, first)).toBe(2)
    expect(labelContent.value({ kind: 'text', source: 'print.date' }, first)).toMatch(/\d/)
    expect(labelContent.value({ kind: 'text', source: 'contents_weight' }, first)).toBe(21.5)
    expect(labelContent.value({ kind: 'text', source: 'total_weight' }, first)).toBe(51.5)
  })

  it('of a product: where it is, and how many there are', () => {
    expect(show('product', 1, 'stored_in')).toBe('Shelf B3, Hall A, Van')
    expect(show('product', 1, 'in_stock')).toBe(2)
    expect(show('product', 3, 'stored_in')).toBe('Shelf B3, Hall A')
    expect(show('product', 3, 'in_stock')).toBe(25)
  })

  it('of a location: what is in it and in the locations below, counted products too', () => {
    expect(show('location', 1, 'contents_text')).toBe('25 × Cable 10 m, 2 × Moving light 300 W, 1 × Speaker 12 inch')
    expect(show('location', 1, 'contents_names')).toBe('Cable 10 m, Moving light 300 W, Speaker 12 inch')
    expect(show('location', 1, 'contents_tags')).toBe('LGT-0009, LGT-0010, SPK-1')
    expect(show('location', 1, 'contents_count')).toBe(28)
    expect(show('location', 2, 'contents_text')).toBe('20 × Cable 10 m, 1 × Moving light 300 W, 1 × Speaker 12 inch')
    expect(show('location', 2, 'parent_name')).toBe('Hall A')
    const hall = built.location[0]
    expect(labelContent.items({ source: 'contents' }, hall)[1]).toMatchObject({ quantity: 2, asset_tags: 'LGT-0009, LGT-0010', location_name: 'Hall A, Shelf B3' })
    expect(labelContent.items({ source: 'content_devices' }, hall).map((device) => device.asset_tag)).toEqual(['LGT-0009', 'LGT-0010', 'SPK-1'])
    expect(show('location', 3, 'contents_count')).toBe(0) // these two are in each other
  })

  it('of a case: what is packed in it, and in a list an empty field stays empty', () => {
    const [flightCase] = built.case
    expect(show('case', 14, 'contents_text')).toBe('1 × Moving light 300 W')
    const [inside] = labelContent.items({ source: 'content_devices' }, flightCase)
    expect(labelContent.value({ kind: 'text', source: 'serial_number' }, inside, flightCase)).toBe('')
    expect(labelContent.value({ kind: 'text', source: 'contents_count' }, inside, flightCase)).toBe(1)
  })
})

it('custom fields and fields of an older design can be chosen too', () => {
  const fields = labelFields('device', [{ custom_fields: { Owner: 'Kim' } }], ['product.name', 'asset_tag'], t)
  expect(fields).toContainEqual({ key: 'custom_fields.Owner', label: 'Owner', group: 'Custom fields' })
  expect(fields).toContainEqual({ key: 'product.name', label: 'product.name' })
  expect(fields.filter((field) => field.key === 'asset_tag')).toHaveLength(1)
})

it('the texts exist in both languages', () => {
  for (const each of Object.values(languages)) {
    expect(labelEditorTexts(each).problems['small-code']).toBeTruthy()
    expect(labelSizes(each)).toContainEqual(expect.objectContaining({ widthMm: 63.5, heightMm: 33.9 }))
  }
})

describe('a case, which is a device and holds things as a location does', () => {
  const [flightCase] = built.case
  const location = {
    entity_type: 'location',
    design: { version: 2, widthMm: 62, heightMm: 40, grow: 'height', elements: [
      { kind: 'text', text: '{name} · {code} · {contents_names}', x: 3, y: 3, w: 56, h: 6 },
      { kind: 'repeat', source: 'contents', direction: 'down', x: 3, y: 12, w: 56, h: 6, elements: [{ kind: 'text', text: '{quantity} {product_name} in {code}', x: 0, y: 0, w: 50, h: 5 }] },
    ] },
  }

  it('can use the templates for cases, locations and devices', () => {
    const templates = ['device', 'location', 'product', 'case'].map((entity_type) => ({ entity_type }))
    expect(templatesFor(templates, 'case').map((each) => each.entity_type)).toEqual(['case', 'location', 'device'])
    expect(templatesFor(templates, 'location')).toHaveLength(1)
    expect(templatesFor(undefined, 'case')).toEqual([])
  })

  it('shows its own name, asset tag and contents on a label that was made for a location', () => {
    const design = designFor(location, 'case')
    expect(design.elements[0].text).toBe('{product_name} · {asset_tag} · {contents_names}')
    const shown = JSON.stringify(labelPages(design, flightCase, labelContent))
    expect(shown).toContain('Flight case · CASE-7 · Moving light 300 W')
    expect(shown).toContain('1 Moving light 300 W in CASE-7')
    const known = labelFields('case', [], [], t).map((field) => field.key)
    expect(known).toEqual(expect.arrayContaining(['product_name', 'asset_tag', 'location_name', 'location_code', 'location_type', 'zone.effective_address']))
    expect(designFor(location, 'location').elements[0].text).toBe('{name} · {code} · {contents_names}')
  })

  it('takes what is packed in it along to its location', () => {
    const show = (entity, id, source) => labelContent.value({ kind: 'text', source }, built[entity].find((row) => row.id === id))
    expect(show('location', 5, 'contents_tags')).toBe('CASE-8, LGT-0011')
    expect(show('device', 16, 'location_name')).toBe('Van')
  })
})

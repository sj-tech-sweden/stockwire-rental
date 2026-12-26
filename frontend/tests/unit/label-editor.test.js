import { checkLabels, labelPages, unprintableMm } from '@sj-tech-sweden/label-printing'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'
import en from '../../src/i18n/locales/en.js'
import sv from '../../src/i18n/locales/sv.js'
import { labelEditorTexts, labelFields, labelSizes, readyMadeLabels } from '../../src/utils/labelEditor'

setActivePinia(createPinia())
const { labelContent } = await import('../../src/utils/labelPrint')

const translate = (messages) => (path, values = {}) => {
  const text = path.split('.').reduce((from, key) => from?.[key], messages)
  if (typeof text !== 'string') throw new Error(`No text for ${path}`)
  return text.replace(/\{(\w+)\}/g, (all, key) => values[key] ?? all)
}
const languages = { en: translate(en), sv: translate(sv) }
const t = languages.en

// A canvas that measures text is not there: the package then makes a guess.
HTMLCanvasElement.prototype.getContext = () => null

const rows = {
  device: { id: 1, asset_tag: 'LGT-0042', serial_number: 'A81-2207', product_name: 'Moving light 300 W', product_brand: 'Robe', location_name: 'Shelf B3' },
  product: { id: 2, sku: 'SPK-0012', name: 'Speaker 12 inch', brand: 'Meyer', category: 'audio', daily_rate: '150.00' },
  location: { id: 3, code: 'B3', name: 'Shelf B3' },
}
rows.case = rows.device

describe.each(Object.keys(rows))('labels for a %s', (entity) => {
  it('have ready-made designs that show something, are whole on the label and can be scanned', () => {
    for (const { label, design } of readyMadeLabels(entity, t)) {
      const pages = labelPages(design, rows[entity], labelContent)
      expect(pages[0].parts.length, label).toBeGreaterThan(1)
      expect(checkLabels(pages, unprintableMm(design)), label).toEqual([])
    }
  })

  it.each(Object.keys(languages))('name every field that a ready-made design uses, without two of the same name (%s)', (language) => {
    const fields = labelFields(entity, [], [], languages[language])
    const names = fields.map((field) => field.label.toLowerCase())
    expect(names.filter((name, index) => names.indexOf(name) !== index)).toEqual([])
    const keys = fields.map((field) => field.key)
    const used = readyMadeLabels(entity, t).flatMap(({ design }) => design.elements.flatMap((element) => [...(element.text ?? '').matchAll(/\{([^}]+)\}/g)].map(([, key]) => key)))
    expect(used.filter((key) => !keys.includes(key))).toEqual([])
  })
})

it('custom fields and fields of an older design can be chosen too', () => {
  const fields = labelFields('device', [{ custom_fields: { Owner: 'Kim' } }], ['product.name', 'asset_tag'], t)
  expect(fields).toContainEqual({ key: 'custom_fields.Owner', label: 'Owner' })
  expect(fields).toContainEqual({ key: 'product.name', label: 'product.name' })
  expect(fields.filter((field) => field.key === 'asset_tag')).toHaveLength(1)
})

it('the texts exist in both languages', () => {
  for (const each of Object.values(languages)) {
    expect(labelEditorTexts(each).problems['small-code']).toBeTruthy()
    expect(labelSizes(each).at(-1)).toMatchObject({ widthMm: 63.5, heightMm: 33.9 })
  }
})

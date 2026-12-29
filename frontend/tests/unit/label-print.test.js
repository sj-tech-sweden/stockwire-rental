import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const printDesign = vi.fn()
const printOnPaper = vi.fn()
vi.mock('@sj-tech-sweden/label-printing', async (original) => ({ ...(await original()), printDesign, printOnPaper }))

setActivePinia(createPinia())
const { designOf, labelWarnings, presetOf, printLabels } = await import('../../src/utils/labelPrint')

const t = (key, values) => (values ? `${key} ${JSON.stringify(values)}` : key)
const job = {
  target: 'brother',
  rows: [{ name: 'Speaker', sku: 'SPK-1' }],
  design: designOf({ elements: [], canvas: { width: 1063, height: 449 }, print_preset: '38x90' }),
  printPreset: '38x90',
}
let messages
const print = (changes) => printLabels({ ...job, ...changes }, (message) => messages.push(message), t)

beforeEach(() => {
  messages = []
  printDesign.mockReset().mockResolvedValue({ count: 1, errors: [] })
  printOnPaper.mockReset().mockResolvedValue({ count: 1, errors: [] })
})

describe('printing labels', () => {
  it('gives the printer the size of the label, on the side that the design has', async () => {
    await print({ cut: false })
    const { design, items, cut } = printDesign.mock.calls[0][0]
    expect([design.widthMm, design.heightMm]).toEqual([90, 38])
    expect(items).toHaveLength(1)
    expect(items[0]).toMatchObject({ ...job.rows[0], print: { number: 1, count: 1 } })
    expect(cut).toBe(false)
    expect(messages).toEqual([{ type: 'positive', message: 'labels.directPrintSuccess {"count":1}' }])
  })

  it('fills a code without a value with what identifies the item, but leaves a text empty', async () => {
    await print()
    const { value } = printDesign.mock.calls[0][0].content
    expect(value({ kind: 'field', source: 'name' }, job.rows[0])).toBe('Speaker')
    expect(value({ kind: 'barcode', source: 'barcode' }, job.rows[0])).toBe('SPK-1')
    expect(value({ kind: 'qrcode', source: 'barcode' }, { ...job.rows[0], asset_tag: 'A-7' })).toBe('A-7')
    expect(value({ kind: 'field', source: 'barcode' }, job.rows[0])).toBe('')
    expect(value({ kind: 'qrcode', source: 'qr_code' }, { code: 'A-01' })).toBe('A-01')
    // a code that mixes fields stands for itself
    expect(value({ kind: 'qrcode', source: 'barcode', text: '{sku}/{barcode}' }, job.rows[0])).toBe('')
  })

  it('uses the print window for the system printer, with a grid only for a sheet of labels', async () => {
    await print({ target: 'system' })
    await print({ target: 'system', printPreset: 'a4-3x8' })
    expect(printDesign).not.toHaveBeenCalled()
    expect(printOnPaper.mock.calls.map(([{ sheet }]) => sheet?.key)).toEqual([undefined, 'a4-3x8'])
    expect(messages).toEqual([])
  })

  it('tells what the printer complains about, and why nothing was printed', async () => {
    printDesign.mockResolvedValueOnce({ count: 1, errors: [{ code: 'cover_open', message: 'Cover open' }] })
    await print()
    expect(messages[1]).toMatchObject({ type: 'warning', message: 'labels.printerStatusErrors: Cover open' })
    printDesign.mockRejectedValueOnce(Object.assign(new Error('x'), { code: 'bad-barcode', details: { value: 'å' } }))
    await print()
    expect(messages[2]).toMatchObject({ type: 'negative', message: 'labels.badBarcode {"value":"å"}' })
    printDesign.mockRejectedValueOnce(new Error('The device was lost'))
    await print()
    expect(messages[3].message).toBe('labels.directPrintFailed: The device was lost')
  })
})

describe('before and while labels are printed', () => {
  const design = { version: 2, widthMm: 62, heightMm: 29, grow: '', elements: [{ id: 'bar', kind: 'barcode', text: '{name}', x: 3, y: 5, w: 56, h: 15 }] }
  const nameOf = (row) => row.sku

  it('warns with the names of the rows that a problem is about', () => {
    const rows = ['1', '2', '3', '4', '5'].map((sku) => ({ sku, name: sku === '1' ? 'A' : 'å' }))
    expect(labelWarnings(design, rows, 'brother', nameOf, t)).toEqual(['labels.kindBarcode labels.editor.problemBadBarcode (2, 3, 4 labels.andMore {"count":1})'])
  })

  it('counts the edge only for a label printer', () => {
    const atTheEdge = { ...design, elements: [{ ...design.elements[0], x: 0, w: 62 }] }
    const rows = [{ sku: '1', name: 'A' }]
    expect(labelWarnings(atTheEdge, rows, 'brother', nameOf, t)).toEqual(['labels.kindBarcode labels.editor.problemOutside (1)'])
    expect(labelWarnings(atTheEdge, rows, 'system', nameOf, t)).toEqual([])
  })

  it('says whether it was printed, and passes on the copies', async () => {
    expect(await print({ copies: 3 })).toBe(true)
    expect(printDesign.mock.calls[0][0].copies).toBe(3)
    printDesign.mockRejectedValueOnce(Object.assign(new Error('x'), { code: 'stopped', details: { sent: 1, count: 3 } }))
    expect(await print()).toBe(false)
    expect(messages.at(-1)).toMatchObject({ type: 'info', message: 'labels.stopped {"sent":1,"count":3}' })
  })
})

describe('saved templates', () => {
  const old = {
    print_preset: '62x29',
    canvas: { width: 234, height: 110 },
    elements: [{ id: 'a', kind: 'field', source: 'name', text: null, x: 8, y: 8, w: 140, h: 30, fontSize: 12 }],
  }

  it('from before the design in mm keep their canvas, so that they print as they did', () => {
    const design = designOf(old)
    expect(design).toMatchObject({ canvas: old.canvas, widthMm: 62, heightMm: 29 })
    expect(design.version).toBeUndefined()
    expect(design.elements).toEqual([{ ...old.elements[0], text: '' }])
  })

  it('with a design in mm use that, without what the server fills in', async () => {
    const saved = { version: 2, widthMm: 63.5, heightMm: 33.9, grow: '', elements: [{ id: 'a', kind: 'text', x: 1, y: 2, w: 30, h: 5, rotate: 0, text: '{name}', bold: null, elements: null }] }
    const design = designOf({ ...old, design: saved })
    expect(design.elements[0]).toMatchObject({ text: '{name}', bold: false, fit: true })
    expect(design.elements[0]).not.toHaveProperty('elements')
    // It says by its size that it goes on a sheet.
    expect(presetOf(design)).toBe('a4-3x8')
    await print({ target: 'system', design })
    expect(printOnPaper.mock.calls[0][0].sheet.key).toBe('a4-3x8')
  })
})

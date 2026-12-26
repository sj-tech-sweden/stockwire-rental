import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const printDesign = vi.fn()
const printOnPaper = vi.fn()
vi.mock('@sj-tech-sweden/label-printing', async (original) => ({ ...(await original()), printDesign, printOnPaper }))

setActivePinia(createPinia())
const { printLabels } = await import('../../src/utils/labelPrint')

const t = (key, values) => (values ? `${key} ${JSON.stringify(values)}` : key)
const job = {
  target: 'brother',
  rows: [{ name: 'Speaker', sku: 'SPK-1' }],
  elements: [],
  canvas: { width: 1063, height: 449 },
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
    expect(items).toEqual(job.rows)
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

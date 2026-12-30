import { describe, expect, it } from 'vitest'
import { createI18n } from 'vue-i18n'
import en from '../../src/i18n/locales/en.js'
import sv from '../../src/i18n/locales/sv.js'
import {
  applyStockChangeLocally,
  findBulkProductByCode,
  ownerOptions,
  ownersInLevels,
  ownersOfProduct,
  ownersText,
  needsBulkQuantity,
  trackingModeForType,
} from '../../src/utils/bulk-stock'
import { translateScanMessage } from '../../src/utils/scan-messages'

const zones = [{ id: 1, name: 'Shelf A' }, { id: 2, name: 'Shelf B' }]

describe('bulk stock helpers', () => {
  it('keeps consumables counted by quantity and cases one device per unit', () => {
    expect(trackingModeForType('consumable', 'serialized')).toBe('bulk')
    expect(trackingModeForType('case', 'bulk')).toBe('serialized')
    expect(trackingModeForType('equipment', 'bulk', true)).toBe('serialized')
    expect(trackingModeForType('equipment', 'bulk')).toBe('bulk')
    expect(trackingModeForType('accessory', undefined)).toBe('serialized')
  })

  it('recognises a scan or a packing result that asks for a quantity', () => {
    expect(needsBulkQuantity({ message_code: 'bulk_quantity_required' })).toBe(true)
    expect(needsBulkQuantity({ result: 'needs_quantity' })).toBe(true)
    expect(needsBulkQuantity({ result: 'packed' })).toBe(false)
    expect(needsBulkQuantity(null)).toBe(false)
  })

  it('finds a bulk product by barcode or SKU, never a serialized one', () => {
    const products = [
      { id: 1, sku: 'XLR-10', barcode: '7300', tracking_mode: 'bulk' },
      { id: 2, sku: 'MIXER', barcode: '7301', tracking_mode: 'serialized' },
    ]
    expect(findBulkProductByCode(products, '7300')?.id).toBe(1)
    expect(findBulkProductByCode(products, ' XLR-10 ')?.id).toBe(1)
    expect(findBulkProductByCode(products, '7301')).toBeNull()
    expect(findBulkProductByCode(products, '')).toBeNull()
  })

  it('applies an offline receive, count and move the way the server will', () => {
    let stock = { product_id: 9, on_hand: 0, out: 0, levels: [] }
    stock = applyStockChangeLocally(stock, 'receive', { zone_id: 1, quantity: 10 }, { zones })
    expect(stock.on_hand).toBe(10)
    stock = applyStockChangeLocally(stock, 'move', { from_zone_id: 1, to_zone_id: 2, quantity: 4 }, { zones })
    expect(stock.levels).toEqual([
      { zone_id: 1, zone_name: 'Shelf A', zone_code: null, on_hand: 6, owner: null },
      { zone_id: 2, zone_name: 'Shelf B', zone_code: null, on_hand: 4, owner: null },
    ])
    stock = applyStockChangeLocally(stock, 'count', { zone_id: 2, counted: 0 }, { zones })
    expect(stock.levels.map(level => level.zone_id)).toEqual([1])
    expect(stock.on_hand).toBe(6)
    // A move can't take more than the shelf holds.
    stock = applyStockChangeLocally(stock, 'move', { from_zone_id: 1, to_zone_id: 2, quantity: 50 }, { zones })
    expect(stock.on_hand).toBe(6)
  })

  it('keeps one owner per location in offline changes', () => {
    const context = { zones, crew: [{ id: 7, name: 'Ann' }, { id: 8, name: 'Bo' }], productOwner: 7 }
    const change = (kind, payload) => { stock = applyStockChangeLocally(stock, kind, payload, context) }
    const owners = () => Object.fromEntries(stock.levels.map(level => [level.zone_id, [level.owner?.owner_name, level.on_hand]]))
    let stock = { product_id: 9, on_hand: 10, out: 0, levels: [{ zone_id: 1, zone_name: 'Shelf A', on_hand: 10, owner: null }] }
    // The product owner's own units aren't named.
    change('receive', { zone_id: 1, quantity: 2, owner_crew_id: 7 })
    expect(owners()).toEqual({ 1: [undefined, 12] })
    change('receive', { zone_id: 2, quantity: 5, owner_crew_id: 8 })
    expect(owners()).toEqual({ 1: ['Ann', 12], 2: ['Bo', 5] })
    // Units join the owner in the location, and bring theirs to an empty one.
    change('receive', { zone_id: 2, quantity: 1 })
    change('move', { from_zone_id: 2, to_zone_id: 3, quantity: 4 })
    expect(owners()).toEqual({ 1: ['Ann', 12], 2: ['Bo', 2], 3: ['Bo', 4] })
    // 0 is the product's own owner.
    change('change-owner', { zone_id: 3, owner_crew_id: 0 })
    change('count', { zone_id: 2, counted: 3 })
    expect(owners()).toEqual({ 1: ['Ann', 12], 2: ['Bo', 3], 3: ['Ann', 4] })
    expect(stock.on_hand).toBe(19)
    expect(ownersInLevels(stock.levels).map(row => row.quantity)).toEqual([16, 3])
  })

  it('lists who can own units found somewhere new', () => {
    const product = { owner_crew_id: 7, owner: { id: 7, name: 'Ann' }, stock_owners: [{ id: 8, name: 'Bo' }] }
    expect(ownersOfProduct({ ...product, stock_owners: [] })).toEqual([])
    expect(ownersOfProduct(null)).toEqual([])
    expect(ownerOptions(key => key, ownersOfProduct(product))).toEqual([{ label: 'Ann', value: 0 }, { label: 'Bo', value: 8 }])
  })

  it('names units that nobody owns', () => {
    const t = createI18n({ legacy: false, locale: 'sv', messages: { sv } }).global.t
    expect(ownersText(t, [{ owner_crew_id: 7, owner_name: 'Ann', quantity: 4 }, { owner_crew_id: null, owner_name: null, quantity: 2 }]))
      .toBe('Ann: 4 · Ingen ägare: 2')
    expect(ownersText(t, [])).toBe('')
  })

  it('shows a bulk scan result in Swedish', () => {
    const t = createI18n({ legacy: false, locale: 'sv', fallbackLocale: 'en', messages: { en, sv } }).global.t
    const text = translateScanMessage(t, {
      message: '3 × Gaffer scanned out to job J-1',
      message_code: 'bulk_scanned_out',
      message_params: { quantity: 3, product: 'Gaffer', job: 'J-1' },
    })
    expect(text).toBe('3 × Gaffer utskannade till jobb J-1')
  })
})

describe('offline replay of a bulk scan without a quantity', () => {
  it('is refused so it is set aside and the user is told', async () => {
    const { throwIfBulkQuantityMissing } = await import('../../src/boot/orbit-sync.js')
    const scan = { url: '/api/v1/inventory/scan/process' }
    expect(() => throwIfBulkQuantityMissing(scan, { data: { success: true, message_code: 'bulk_scanned_out' } })).not.toThrow()
    expect(() => throwIfBulkQuantityMissing({ url: '/api/v1/inventory/zones' }, { data: { message_code: 'bulk_quantity_required' } })).not.toThrow()
    let error = null
    try {
      throwIfBulkQuantityMissing(scan, { data: { success: false, message: 'How many Tape?', message_code: 'bulk_quantity_required' } })
    } catch (caught) {
      error = caught
    }
    expect(error?.response?.status).toBe(409)
    expect(error.response.data.message_code).toBe('bulk_quantity_required')
  })
})

import { describe, expect, it } from 'vitest'

import { purchasePriceNote, transactionNote } from '../../src/utils/converted-amount'

const t = (key, values) => `${key} ${values.amount.replace(/\s/g, ' ')} ${values.rate ?? '-'}`

describe('converted amounts', () => {
  it('names the original amount and the rate', () => {
    expect(transactionNote(t, { currency: 'SEK', original_amount: '100.00', original_currency: 'EUR', exchange_rate: '11.2345000000' }))
      .toBe('finance.convertedFrom 100,00 EUR 11,2345')
  })

  it('says that a purchase price waits for a rate', () => {
    expect(purchasePriceNote(t, { purchase_price_original: '5', purchase_price_original_currency: 'NOK', purchase_price_rate: null }))
      .toBe('finance.waitingForRate 5,00 NOK -')
  })

  it('is empty when nothing was converted or the amounts are hidden', () => {
    expect(transactionNote(t, { currency: 'SEK', original_amount: null })).toBe('')
    expect(purchasePriceNote(t, { purchase_price_original: null, purchase_price_original_currency: 'EUR' })).toBe('')
    expect(purchasePriceNote(t, null)).toBe('')
  })
})

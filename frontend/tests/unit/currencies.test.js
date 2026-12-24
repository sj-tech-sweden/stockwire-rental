import { describe, expect, it } from 'vitest'

import {
  currencyOptionFor,
  normalizeCurrencyCode,
} from '../../src/constants/currencies'

describe('currency helpers', () => {
  it('normalizes currency codes and applies fallback', () => {
    expect(normalizeCurrencyCode('sek')).toBe('SEK')
    expect(normalizeCurrencyCode(' eur ')).toBe('EUR')
    expect(normalizeCurrencyCode('')).toBe('SEK')
    expect(normalizeCurrencyCode('abcd', 'USD')).toBe('USD')
  })

  it('returns known option labels and creates fallback option for unknown valid code', () => {
    expect(currencyOptionFor('sek')).toEqual({ value: 'SEK', label: 'SEK - Swedish Krona' })
    expect(currencyOptionFor('xbt')).toEqual({ value: 'XBT', label: 'XBT' })
  })
})

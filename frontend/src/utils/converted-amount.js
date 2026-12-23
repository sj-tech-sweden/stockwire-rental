function money(value, currency) {
  return new Intl.NumberFormat('sv-SE', { style: 'currency', currency, currencyDisplay: 'code', maximumFractionDigits: 2 }).format(Number(value))
}

/**
 * "Converted from 100,00 EUR at the rate 11", or an empty string when nothing was converted.
 * The server sends the original amount to users who may see money only.
 */
export function convertedNote(t, { amount, currency, rate }) {
  if (amount == null || !currency) return ''
  try {
    if (rate == null) return t('finance.waitingForRate', { amount: money(amount, currency), currency })
    return t('finance.convertedFrom', {
      amount: money(amount, currency),
      rate: new Intl.NumberFormat('sv-SE', { maximumSignificantDigits: 6 }).format(Number(rate)),
    })
  } catch {
    return '' // not a currency code
  }
}

export function transactionNote(t, row) {
  if (row?.original_amount == null) return ''
  return convertedNote(t, { amount: row.original_amount, currency: row.original_currency, rate: row.exchange_rate })
}

export function purchasePriceNote(t, device) {
  return convertedNote(t, {
    amount: device?.purchase_price_original,
    currency: device?.purchase_price_original_currency,
    rate: device?.purchase_price_rate,
  })
}

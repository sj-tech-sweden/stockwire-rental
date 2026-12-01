// Pure helpers for case suggestion display. All quantities shown here are
// recommendations; the billed requirement is never changed by these helpers.

export function totalCovered(suggestion) {
  return (suggestion?.coverage || []).reduce((sum, item) => sum + Number(item.covered || 0), 0)
}

export function totalNeeded(suggestion) {
  return (suggestion?.coverage || []).reduce((sum, item) => sum + Number(item.needed || 0), 0)
}

export function totalExcess(suggestion) {
  return (suggestion?.coverage || []).reduce((sum, item) => sum + Number(item.excess || 0), 0)
}

export function suggestionLabel(suggestion, t) {
  if (!suggestion) return ''
  const caseName = suggestion.case_product_name || t?.('inventory.case') || 'Case'
  return `${caseName} · ${totalCovered(suggestion)}/${totalNeeded(suggestion)}`
}

export function coverageSummary(suggestion) {
  return (suggestion?.coverage || []).map((item) => ({
    productId: item.product_id,
    productName: item.product_name,
    needed: item.needed,
    caseUnits: item.case_units,
    covered: item.covered,
    excess: item.excess,
  }))
}

export function carriedExcess(requirement) {
  return Math.max(Number(requirement?.quantity_picked || 0) - Number(requirement?.quantity_required || 0), 0)
}

export function bestSuggestionForProduct(suggestions, productId) {
  return (suggestions || [])
    .filter((suggestion) => (suggestion.coverage || []).some((item) => item.product_id === productId))
    .sort((a, b) => {
      const aCoverage = (a.coverage || []).find((item) => item.product_id === productId)
      const bCoverage = (b.coverage || []).find((item) => item.product_id === productId)
      return Number(bCoverage?.covered || 0) - Number(aCoverage?.covered || 0)
        || Number(aCoverage?.excess || 0) - Number(bCoverage?.excess || 0)
    })[0] || null
}

// Turns the findings of a warehouse scene into what the data check panel lists: groups with a
// title, a severity and rows that each point at the location or product to fix.
import { summarizeFindings } from './warehouse-scene'

// Findings the scene keeps for drawing but that only repeat another group in the panel.
const HIDDEN = new Set(['dimensions_assumed'])
export const MAX_ROWS = 50

function rowsFor(group) {
  const rows = []
  for (const finding of group.findings) {
    if (group.code === 'devices_no_location') {
      for (const product of finding.products || []) {
        rows.push({ key: `p${product.productId}`, label: product.name || `#${product.productId}`, count: product.count, productId: product.productId })
      }
    } else if (group.code === 'product_no_dimensions') {
      rows.push({ key: `p${finding.productId}`, label: finding.name || `#${finding.productId}`, count: finding.count, productId: finding.productId, isCase: finding.isCase })
    } else if (group.code === 'model_not_loaded') {
      rows.push({ key: `p${finding.productId}`, label: finding.name || `#${finding.productId}`, productId: finding.productId })
    } else if (group.code === 'case_no_dimensions') {
      rows.push({ key: `p${finding.productId}-${finding.deviceId}`, label: finding.name || `#${finding.productId}`, productId: finding.productId })
    } else if (group.code === 'zone_overlap' || group.code === 'zone_through_floor' || group.code === 'zone_address_alike') {
      rows.push({ key: `z${finding.zoneId}-${finding.otherZoneId}`, label: finding.name, other: finding.otherName, zoneId: finding.zoneId })
    } else {
      rows.push({ key: `z${finding.zoneId}-${rows.length}`, label: finding.name || `#${finding.zoneId}`, count: finding.count, zoneId: finding.zoneId })
    }
  }
  // Products with the most devices first, so the fixes that matter most are on top.
  if (group.code === 'devices_no_location' || group.code === 'product_no_dimensions') rows.sort((a, b) => (b.count || 0) - (a.count || 0))
  return rows
}

export function checkGroups(findings) {
  return summarizeFindings(findings || [])
    .filter(group => !HIDDEN.has(group.code))
    .map((group) => {
      const rows = rowsFor(group)
      return {
        code: group.code,
        severity: group.severity,
        // Counted in rows, not findings: devices_no_location is one finding with many products.
        count: rows.length,
        total: group.code === 'devices_no_location' ? group.findings.reduce((s, f) => s + f.count, 0) : rows.length,
        rows: rows.slice(0, MAX_ROWS),
        more: Math.max(rows.length - MAX_ROWS, 0),
      }
    })
}

// How many bar steps (0 to 1) each size bucket gets, for the little distribution chart.
export function distributionBars(longestSides) {
  const entries = Object.entries(longestSides || {})
  const max = Math.max(...entries.map(([, n]) => n), 1)
  return entries.map(([bucket, count]) => ({ bucket, count, ratio: count / max }))
}

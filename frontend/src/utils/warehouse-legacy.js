import { toYmd } from './warehouse-dashboard'

function statusOf(value) {
  return String(value?.status || '').toLowerCase()
}

export function inventoryCounts({ devices = [], products = [], checkedOutDevices = [] }) {
  return {
    products: products.length,
    devices: devices.length,
    checkedOut: checkedOutDevices.length,
    available: devices.filter(item => statusOf(item) === 'available').length,
    inUse: devices.filter(item => statusOf(item) === 'in_use').length,
    maintenance: devices.filter(item => statusOf(item) === 'maintenance').length,
  }
}

export function jobCounts(jobs = []) {
  const count = value => jobs.filter(item => statusOf(item) === value).length
  return {
    draft: count('draft'),
    confirmed: count('confirmed'),
    inProgress: count('in_progress'),
    completed: count('completed'),
    active: jobs.filter(item => ['confirmed', 'in_progress'].includes(statusOf(item))).length,
  }
}

export function lowAvailabilityProducts({ devices = [], products = [], today = new Date() }) {
  const todayYmd = toYmd(today)
  const byProduct = new Map()

  for (const device of devices) {
    const productId = device.product_id
    if (!productId) continue
    if (!byProduct.has(productId)) {
      byProduct.set(productId, { operationalTotal: 0, available: 0 })
    }
    const counters = byProduct.get(productId)
    const condition = String(device.condition || '').toLowerCase()
    const retired = Boolean(device.retire_date) && String(device.retire_date).slice(0, 10) <= todayYmd

    if (retired || condition === 'damaged' || statusOf(device) === 'maintenance') continue
    counters.operationalTotal += 1
    if (statusOf(device) === 'available') counters.available += 1
  }

  return products
    .map(product => {
      const counters = byProduct.get(product.id) || { operationalTotal: 0, available: 0 }
      const threshold = Math.max(1, Math.floor(Number(counters.operationalTotal || 0) * 0.2))
      return {
        id: product.id,
        sku: product.sku,
        name: product.name,
        available: Number(counters.available || 0),
        operationalTotal: Number(counters.operationalTotal || 0),
        threshold,
      }
    })
    .filter(item => item.operationalTotal > 0 && item.available <= item.threshold)
    .sort((a, b) => (a.available - b.available) || (a.operationalTotal - b.operationalTotal) || String(a.sku || '').localeCompare(String(b.sku || '')))
    .slice(0, 8)
}

export function ledHighlights(statuses = []) {
  return statuses.flatMap(s => {
    const highlights = s.highlighted_zones || s.highlighted_bins || s.highlighted || []
    return highlights.map(h => ({
      controllerId: s.controller_id,
      label: h.bin_label || h.zone_code || h.label || String(h.id || ''),
      color: h.color || s.color || '#3F873F',
    }))
  }).slice(0, 6)
}

export function onlineControllerCount(statuses = []) {
  return statuses.filter(s => s.status === 'online').length
}

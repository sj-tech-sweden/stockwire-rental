// Where a product's devices are, grouped by place, for the scan pick list.

// Devices that can be picked for a job. When scanning out, only these say
// where to go; a device that is out, in maintenance or already packed into
// another case is not something to fetch.
export const PICKABLE_STATUSES = new Set(['available', 'reserved'])

// A device's place: its location, or the case it is packed in (with the
// case's location, which is where to find it). Null when it has neither.
export function deviceLocationEntry(device, { devicesById, pathFor, caseLabel }) {
  if (device.case_device_id) {
    const caseDevice = devicesById.get(device.case_device_id)
    const assetTag = device.case_asset_tag || caseDevice?.asset_tag || `#${device.case_device_id}`
    const casePath = caseDevice ? pathFor(caseDevice.location_zone_id) : ''
    const label = caseLabel(assetTag)
    return { key: `case:${device.case_device_id}`, label: casePath ? `${label} · ${casePath}` : label }
  }
  const path = pathFor(device.location_zone_id)
  return path ? { key: `zone:${device.location_zone_id}`, label: path } : null
}

// Map of product id -> [{ key, label, count }], sorted by label.
export function groupProductLocations(devices, { pickOnly, pathFor, caseLabel }) {
  const devicesById = new Map((devices || []).map(device => [device.id, device]))
  const pathCache = new Map()
  const cachedPath = (zoneId) => {
    if (!zoneId) return ''
    if (!pathCache.has(zoneId)) pathCache.set(zoneId, pathFor(zoneId))
    return pathCache.get(zoneId)
  }
  const byProduct = new Map()
  for (const device of devices || []) {
    if (pickOnly && !PICKABLE_STATUSES.has(String(device.status || ''))) continue
    const entry = deviceLocationEntry(device, { devicesById, pathFor: cachedPath, caseLabel })
    if (!entry) continue
    if (!byProduct.has(device.product_id)) byProduct.set(device.product_id, new Map())
    const places = byProduct.get(device.product_id)
    const place = places.get(entry.key) || { ...entry, count: 0 }
    place.count += 1
    places.set(entry.key, place)
  }
  const result = new Map()
  for (const [productId, places] of byProduct) {
    result.set(productId, [...places.values()].sort((a, b) => a.label.localeCompare(b.label)))
  }
  return result
}

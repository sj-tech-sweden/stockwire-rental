// Where a product's devices or counted units are, grouped by place, for the scan pick list.

// Devices that can be picked for a job. When scanning out, only these say
// where to go; a device that is out, in maintenance or already packed into
// another case is not something to fetch.
export const PICKABLE_STATUSES = new Set(['available', 'reserved'])

// A device's place: its location, or the case it is packed in (with the
// case's location, which is where to find it). Null when it has neither.
// `path` is where to walk to (the case's location for a packed device), used
// for warehouse-order sorting; `label` is what is shown.
export function deviceLocationEntry(device, { devicesById, pathFor, caseLabel }) {
  if (device.case_device_id) {
    const caseDevice = devicesById.get(device.case_device_id)
    const assetTag = device.case_asset_tag || caseDevice?.asset_tag || `#${device.case_device_id}`
    const casePath = caseDevice ? pathFor(caseDevice.location_zone_id) : ''
    const label = caseLabel(assetTag)
    return { key: `case:${device.case_device_id}`, label: casePath ? `${label} · ${casePath}` : label, path: casePath }
  }
  const path = pathFor(device.location_zone_id)
  return path ? { key: `zone:${device.location_zone_id}`, label: path, path } : null
}

// Places sort by where they are, so a device packed in a case on shelf B sits
// next to shelf B, not first under "Case: …". Places without a location last.
function comparePlaces(a, b) {
  if (Boolean(a.path) !== Boolean(b.path)) return a.path ? -1 : 1
  return a.path.localeCompare(b.path) || a.label.localeCompare(b.label)
}

// When scanning out, a device counts only if it can be picked and, if it is
// packed in a case, that case is in store too (an available device inside a
// case that is out on a job is not on the shelf).
function isPickable(device, devicesById) {
  if (!PICKABLE_STATUSES.has(String(device.status || ''))) return false
  if (!device.case_device_id) return true
  const caseDevice = devicesById.get(device.case_device_id)
  return !caseDevice || PICKABLE_STATUSES.has(String(caseDevice.status || ''))
}

// Map of product id -> [{ key, label, path, count }], in warehouse order. `stockLevels` are the units
// on the shelf of products counted by quantity.
export function groupProductLocations(devices, { pickOnly, pathFor, caseLabel, stockLevels = [] }) {
  const devicesById = new Map((devices || []).map(device => [device.id, device]))
  const pathCache = new Map()
  const cachedPath = (zoneId) => {
    if (!zoneId) return ''
    if (!pathCache.has(zoneId)) pathCache.set(zoneId, pathFor(zoneId))
    return pathCache.get(zoneId)
  }
  const byProduct = new Map()
  for (const device of devices || []) {
    if (pickOnly && !isPickable(device, devicesById)) continue
    const entry = deviceLocationEntry(device, { devicesById, pathFor: cachedPath, caseLabel })
    if (!entry) continue
    if (!byProduct.has(device.product_id)) byProduct.set(device.product_id, new Map())
    const places = byProduct.get(device.product_id)
    const place = places.get(entry.key) || { ...entry, count: 0 }
    place.count += 1
    places.set(entry.key, place)
  }
  for (const level of stockLevels) {
    const path = cachedPath(level.zone_id)
    if (!path || !(level.on_hand > 0)) continue
    if (!byProduct.has(level.product_id)) byProduct.set(level.product_id, new Map())
    byProduct.get(level.product_id).set(`zone:${level.zone_id}`, { key: `zone:${level.zone_id}`, label: path, path, count: level.on_hand })
  }
  const result = new Map()
  for (const [productId, places] of byProduct) {
    result.set(productId, [...places.values()].sort(comparePlaces))
  }
  return result
}

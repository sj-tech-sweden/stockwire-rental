import { zonePaths } from './inventory-helpers'
import { effectiveZoneId, stockKey } from './warehouse-scene'

// A job's pick list as places on the map, in the order to walk. A device packed in a case is where
// its case is, the same rule the map draws by.
export function pickPlaces(pickList, devices, zones) {
  const devicesById = new Map((devices || []).map(device => [device.id, device]))
  const paths = zonePaths(zones || [])
  const places = new Map()
  for (const item of (pickList?.groups || []).flatMap(group => group.items)) {
    const device = devicesById.get(item.device_id)
    const zoneId = (device ? effectiveZoneId(device, devicesById) : item.zone_id) ?? null
    if (!places.has(zoneId)) places.set(zoneId, { zoneId, path: paths.get(zoneId) || item.zone_path || '', deviceIds: [], stockKeys: [], lines: new Map() })
    const place = places.get(zoneId)
    if (item.device_id != null) place.deviceIds.push(item.device_id)
    else place.stockKeys.push(stockKey(item.product_id, zoneId))
    const key = `${item.product_id}:${item.owner_name || ''}`
    if (!place.lines.has(key)) place.lines.set(key, { key, name: item.product_name, owner: item.owner_name || '', quantity: 0, tags: [] })
    const line = place.lines.get(key)
    line.quantity += item.quantity
    if (item.asset_tag) line.tags.push(item.asset_tag)
  }
  // What has no location comes last, as in the pick list.
  return [...places.values()].map(place => ({ ...place, lines: [...place.lines.values()] }))
    .sort((a, b) => (a.zoneId == null) - (b.zoneId == null))
}

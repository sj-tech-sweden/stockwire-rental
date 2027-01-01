// Which devices a location holds, for the list beside the 3D view. A device in a case counts as
// being where its case is, the same rule the 3D view draws by.
import { carrierOf, effectiveZoneId, isPlaced, stockKey } from './warehouse-scene'

export function zoneAndDescendants(zones, zoneId) {
  const ids = new Set([zoneId])
  let grew = true
  while (grew) {
    grew = false
    for (const zone of zones) {
      if (zone.parent_id != null && ids.has(zone.parent_id) && !ids.has(zone.id)) {
        ids.add(zone.id)
        grew = true
      }
    }
  }
  return ids
}

export function deviceLabel(device) {
  return String(device.asset_tag || '').trim() || String(device.serial_number || '').trim() || `#${device.id}`
}

export function devicesIn(zones, devices, products, zoneId) {
  if (zoneId == null) return []
  const ids = zoneAndDescendants(zones, zoneId)
  const byId = new Map(devices.map(d => [d.id, d]))
  const productById = new Map(products.map(p => [p.id, p]))
  return devices
    .filter(d => isPlaced(d) && ids.has(effectiveZoneId(d, byId)))
    .map(d => ({
      id: d.id,
      label: deviceLabel(d),
      product: productById.get(d.product_id)?.name || '',
      isCase: productById.get(d.product_id)?.product_type === 'case',
      caseLabel: carrierOf(d, byId) ? deviceLabel(byId.get(d.case_device_id)) : '',
      inCaseId: carrierOf(d, byId)?.id ?? null,
      zoneId: effectiveZoneId(d, byId),
    }))
    .sort((a, b) => a.product.localeCompare(b.product) || a.label.localeCompare(b.label))
}

// The devices of a product that are in a location now, with that location: not those out on a job.
export function placedDevicesOf(productId, devices) {
  const byId = new Map((devices || []).map(d => [d.id, d]))
  return (devices || []).filter(d => d.product_id === productId && isPlaced(d))
    .map(d => ({ id: d.id, zoneId: effectiveZoneId(d, byId) })).filter(row => row.zoneId != null)
}

// Piles of units counted by quantity in the shape of devices, so they are placed by the same editor.
export function pilesOf(stockLevels, products) {
  const productById = new Map(products.map(p => [p.id, p]))
  return stockLevels.map(level => ({
    ...level, id: stockKey(level.product_id, level.zone_id), location_zone_id: level.zone_id, asset_tag: productById.get(level.product_id)?.name || '',
  }))
}

// The products counted by quantity that a location holds: a row per product and location.
export function stockRowsIn(zones, stockLevels, products, zoneId) {
  if (zoneId == null) return []
  const ids = zoneAndDescendants(zones, zoneId)
  const productById = new Map(products.map(p => [p.id, p]))
  return stockLevels
    .filter(level => level.on_hand > 0 && ids.has(level.zone_id) && productById.has(level.product_id))
    .map(level => ({
      key: stockKey(level.product_id, level.zone_id), productId: level.product_id, product: productById.get(level.product_id).name || '', count: level.on_hand,
      zoneId: level.zone_id, zone: relativeZoneName(zones, level.zone_id, zoneId),
    }))
    .sort((a, b) => a.product.localeCompare(b.product) || a.zone.localeCompare(b.zone))
}

// How many things there are in each location and in what is inside it: devices in stock and units
// counted by quantity.
export function countsByZone(zones, devices, stockLevels) {
  const byId = new Map(devices.map(d => [d.id, d]))
  const counts = {}
  const zoneById = new Map(zones.map(zone => [zone.id, zone]))
  const add = (zoneId, n) => {
    let zone = zoneById.get(zoneId)
    for (let i = 0; zone && i < 20; i += 1) {
      counts[zone.id] = (counts[zone.id] || 0) + n
      zone = zoneById.get(zone.parent_id)
    }
  }
  for (const device of devices) if (isPlaced(device)) add(effectiveZoneId(device, byId), 1)
  for (const level of stockLevels) add(level.zone_id, level.on_hand)
  return counts
}

// Name of a location relative to the one being looked at: '' for the location itself, otherwise
// the sub-locations below it ("Rack 1 / Shelf 2"), or the full path when it is not below it.
export function relativeZoneName(zones, zoneId, baseId) {
  const parts = zonePath(zones, zoneId)
  const at = parts.findIndex(part => part.id === baseId)
  if (at >= 0) return parts.slice(at + 1).map(part => part.name).join(' / ')
  return parts.map(part => part.name).join(' / ')
}

// The device rows grouped by the location they are in, the selected location first, so a list of a
// whole warehouse shows which sub-location each device stands in.
export function groupByZone(zones, rows, baseId) {
  const groups = new Map()
  for (const row of rows) {
    if (!groups.has(row.zoneId)) groups.set(row.zoneId, { zoneId: row.zoneId, name: relativeZoneName(zones, row.zoneId, baseId), here: row.zoneId === baseId, rows: [] })
    groups.get(row.zoneId).rows.push(row)
  }
  return [...groups.values()].sort((a, b) => Number(b.here) - Number(a.here) || a.name.localeCompare(b.name))
}

export function zonePath(zones, zoneId) {
  const byId = new Map(zones.map(z => [z.id, z]))
  const parts = []
  let current = byId.get(zoneId)
  for (let i = 0; current && i < 20; i += 1) {
    parts.unshift({ id: current.id, name: current.name || current.code || `#${current.id}` })
    current = byId.get(current.parent_id)
  }
  return parts
}

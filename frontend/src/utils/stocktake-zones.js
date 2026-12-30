// Which locations a person counts when they stand at one place in a stocktake, and which of them
// a scanned device or product belongs to. Pure, so it can be tested without a count open.
import { isRentalProduct } from './inventory-overview'

// The location and every location under it, the location first.
export function subtreeIds(zones, zoneId) {
  if (zoneId == null) return []
  const children = new Map()
  for (const zone of zones || []) {
    if (zone.parent_id == null) continue
    if (!children.has(zone.parent_id)) children.set(zone.parent_id, [])
    children.get(zone.parent_id).push(zone.id)
  }
  const seen = []
  const stack = [zoneId]
  while (stack.length) {
    const current = stack.pop()
    if (seen.includes(current)) continue // a loop in the tree must not hang the screen
    seen.push(current)
    stack.push(...(children.get(current) || []).slice().reverse())
  }
  return seen
}

export function hasSubZones(zones, zoneId) {
  return subtreeIds(zones, zoneId).length > 1
}

// The locations shown while counting at `zoneId`: just it, or it and everything under it.
export function activeZoneIds(zones, zoneId, includeSub) {
  if (zoneId == null) return []
  return includeSub ? subtreeIds(zones, zoneId) : [zoneId]
}

// Where a seen device is counted: in its own location when that is one of the ones being counted
// (it was found where the system had it), otherwise where the person is standing.
export function countZoneForDevice(device, activeIds, selectedZoneId) {
  return device?.zone_id != null && activeIds.includes(device.zone_id) ? device.zone_id : selectedZoneId
}

// Where a scanned bulk product is counted: the only counted location the system has it in,
// otherwise where the person is standing.
export function countZoneForProduct(expectedStock, productId, activeIds, selectedZoneId) {
  const here = (expectedStock || []).filter(row => row.product_id === productId && activeIds.includes(row.zone_id))
  // A location has one row for each owner.
  return new Set(here.map(row => row.zone_id)).size === 1 ? here[0].zone_id : selectedZoneId
}

// Products a count can be started for or added to: everything except rentals (products from
// Eventory or a partner), which are not ours to count.
export function countableProducts(products) {
  return (products || []).filter(product => !isRentalProduct(product))
}

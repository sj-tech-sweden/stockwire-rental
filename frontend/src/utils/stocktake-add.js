// The devices of a product that can be counted into the location being counted, for the
// "found something else here" dialog.

const AT_HOME = new Set(['available', 'reserved', 'maintenance', 'quarantine'])

export function deviceLabelOf(device) {
  return String(device?.asset_tag || '').trim() || String(device?.serial_number || '').trim() || `#${device?.id}`
}

// Devices of the product that are on a shelf (not out on a job, in transit, lost or written off),
// the ones the system does not have here first, so the ones to move are on top.
export function devicesToAdd(devices, productId, zoneId, countedHereIds = []) {
  const byId = new Map((devices || []).map(device => [device.id, device]))
  if (productId == null) return []
  const counted = new Set(countedHereIds)
  return (devices || [])
    .filter(device => device.product_id === productId && AT_HOME.has(device.status || 'available') && !device.current_job_id)
    .map(device => ({
      id: device.id,
      label: deviceLabelOf(device),
      zoneId: device.location_zone_id ?? null,
      caseLabel: device.case_device_id && byId.has(device.case_device_id) ? deviceLabelOf(byId.get(device.case_device_id)) : null,
      atHere: zoneId != null && device.location_zone_id === zoneId,
      countedHere: counted.has(device.id),
    }))
    .sort((a, b) => Number(a.countedHere) - Number(b.countedHere) || Number(a.atHere) - Number(b.atHere) || a.label.localeCompare(b.label))
}

// Narrow a product's devices by where the system has them: anywhere, nowhere (no location,
// e.g. packed in a case or never put away) or somewhere else than the location being counted.
export function filterDevicesByPlace(rows, place) {
  if (place === 'none') return rows.filter(row => !row.zoneId)
  if (place === 'elsewhere') return rows.filter(row => row.zoneId && !row.atHere)
  return rows
}

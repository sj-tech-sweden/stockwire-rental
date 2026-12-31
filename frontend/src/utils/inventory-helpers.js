/**
 * Shared utilities for inventory info dialogs.
 */

/**
 * Build a zone path string by walking up the parent chain.
 * @param {number|null} zoneId
 * @param {Array} zones - All zones from the store
 * @returns {string}
 */
export function buildZonePath(zoneId, zones) {
  if (!zoneId) return ''
  const zone = zones.find(z => z.id === zoneId)
  if (!zone) return ''
  const parts = []
  let current = zone
  while (current) {
    parts.unshift(current.name || '')
    current = zones.find(z => z.id === current.parent_id)
  }
  return parts.join(' / ')
}

/**
 * The full path of every zone, in the order of the location tree. Names such as "2" are often used
 * on many racks, so show the path wherever a person must know which location is meant.
 * @param {Array} zones - All zones from the store
 * @returns {Map<number, string>}
 */
export function zonePaths(zones) {
  const all = zones || []
  const ids = new Set(all.map(zone => zone.id))
  const below = new Map()
  for (const zone of all) {
    const parent = ids.has(zone.parent_id) ? zone.parent_id : null
    if (!below.has(parent)) below.set(parent, [])
    below.get(parent).push(zone)
  }
  const paths = new Map()
  const walk = (parent, prefix) => {
    for (const zone of below.get(parent) || []) {
      const path = `${prefix}${zone.name || zone.code || `#${zone.id}`}`
      paths.set(zone.id, path)
      walk(zone.id, `${path} / `)
    }
  }
  walk(null, '')
  return paths
}

/**
 * Options for a location in SearchSelect: the full path, with the code below it.
 * @param {Array} zones - All zones from the store
 * @param {Array} [offered] - The zones to choose from, when not all of them
 * @returns {Array<{label: string, caption: string, value: number}>}
 */
export function zoneSelectOptions(zones, offered = zones) {
  const byId = new Map((offered || []).map(zone => [zone.id, zone]))
  return [...zonePaths(zones)]
    .filter(([id]) => byId.has(id))
    .map(([id, path]) => ({ label: path, caption: byId.get(id).code || '', value: id }))
}

/**
 * The same options for a plain q-select, which shows no caption: the code is in the label.
 * It shows a long path on more lines, so it fits a narrow place better than SearchSelect.
 */
export function zoneSelectOptionsWithCode(zones, offered = zones) {
  return zoneSelectOptions(zones, offered)
    .map(({ label, caption, value }) => ({ label: caption ? `${label} (${caption})` : label, value }))
}

/**
 * Get the effective location zone ID for a device.
 * Falls back to the case device's location if the device itself has none.
 * @param {Object} device
 * @param {Array} devices - All devices from the store
 * @returns {number|null}
 */
export function getEffectiveZoneId(device, devices) {
  if (device.location_zone_id) return device.location_zone_id
  if (device.case_device_id) {
    const caseDevice = devices.find(d => d.id === device.case_device_id)
    if (caseDevice?.location_zone_id) return caseDevice.location_zone_id
  }
  return null
}

/**
 * Format a number as currency.
 * @param {number|null|undefined} value
 * @param {string} currency - ISO currency code (default: SEK)
 * @returns {string}
 */
export function formatMoney(value, currency = 'SEK') {
  const amount = Number(value || 0)
  if (!Number.isFinite(amount)) return '0.00'
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
    }).format(amount)
  } catch {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency: 'SEK',
      maximumFractionDigits: 2,
    }).format(amount)
  }
}

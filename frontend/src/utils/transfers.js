// Small helpers shared by the transfer screens.

import { ownerValue } from './bulk-stock'

export const TRANSFER_STATUS_TONES = {
  draft: 'neutral',
  packing: 'warning',
  in_transit: 'info',
  received: 'success',
  cancelled: 'danger',
}

export const statusTone = status => TRANSFER_STATUS_TONES[status] || 'neutral'

export function totals(transfer) {
  const lines = transfer?.lines || []
  return {
    quantity: lines.reduce((sum, line) => sum + (line.quantity || 0), 0),
    packed: lines.reduce((sum, line) => sum + (line.packed_quantity || 0), 0),
    received: lines.reduce((sum, line) => sum + (line.received_quantity || 0), 0),
    lost: lines.reduce((sum, line) => sum + (line.lost_quantity || 0), 0),
  }
}

// Zones at one site: a zone carries its site on the top level only, and the API sends the
// resolved `effective_site_id` (null means the default site).
export function zonesAtSite(zones, siteId, defaultSiteId) {
  return (zones || []).filter((zone) => {
    if (zone.is_active === false) return false
    const zoneSite = zone.effective_site_id ?? defaultSiteId
    return zoneSite === siteId
  })
}

// Whose units of a product are still on their way: [{ owner_crew_id, owner_name, quantity }].
export function ownersOnTheWay(transfer, productId) {
  const owners = new Map()
  for (const item of transfer?.items || []) {
    const open = item.quantity - (item.received_quantity || 0) - (item.lost_quantity || 0)
    if (item.product_id !== productId || item.device_id || open <= 0) continue
    const row = owners.get(ownerValue(item)) || { owner_crew_id: item.owner_crew_id ?? null, owner_name: item.owner_name, quantity: 0 }
    row.quantity += open
    owners.set(ownerValue(item), row)
  }
  return [...owners.values()]
}

// --- Picking what to move -----------------------------------------------------------

// A device can be packed when it is in stock, not out on a job and at a location.
export const PACKABLE_STATUSES = ['available', 'reserved']

const zoneSite = (zone, defaultSiteId) => zone.effective_site_id ?? defaultSiteId

// Devices that can be packed at a site (the sending site of a transfer).
export function packableDevices(devices, zones, siteId, defaultSiteId) {
  const byId = new Map((zones || []).map(zone => [zone.id, zone]))
  return (devices || []).filter((device) => {
    if (!PACKABLE_STATUSES.includes(device.status) || device.current_job_id != null) return false
    const zone = byId.get(device.location_zone_id)
    return !!zone && zoneSite(zone, defaultSiteId) === siteId
  })
}

// The site a device is at: its location's site, the default site when it has no location.
export function siteOfDevice(device, zones, defaultSiteId) {
  const zone = (zones || []).find(item => item.id === device.location_zone_id)
  return zone ? zoneSite(zone, defaultSiteId) : defaultSiteId
}

// Every word of the query must appear somewhere in the text.
export function matchesQuery(text, query) {
  const words = String(query || '').toLowerCase().split(/\s+/).filter(Boolean)
  const haystack = String(text || '').toLowerCase()
  return words.every(word => haystack.includes(word))
}

export const deviceText = (device, product) => [
  device.asset_tag, device.serial_number, device.barcode, product?.sku, product?.name, product?.brand,
].filter(Boolean).join(' ')

export const productText = product => [product.sku, product.name, product.brand, product.manufacturer, product.barcode]
  .filter(Boolean).join(' ')

// The device a scanned or typed code names (asset tag, serial, barcode, QR or RFID).
export function deviceForCode(devices, code) {
  const needle = String(code || '').trim().toLowerCase()
  if (!needle) return null
  return (devices || []).find(device => [device.asset_tag, device.serial_number, device.barcode, device.qr_code, device.rfid]
    .some(value => value && String(value).toLowerCase() === needle)) || null
}

// Equipment you own: sub-rentals cannot be transferred.
export const isTransferable = product => product.product_type !== 'rental' && !product.is_rental_product

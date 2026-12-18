// Small helpers shared by the transfer screens.

export const TRANSFER_STATUS_COLORS = {
  draft: 'grey',
  packing: 'orange',
  in_transit: 'purple',
  received: 'positive',
  cancelled: 'negative',
}

export const statusColor = status => TRANSFER_STATUS_COLORS[status] || 'grey'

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

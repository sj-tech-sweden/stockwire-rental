// Deep links into the Maintenance page, used by the device info dialog on pages
// that have no maintenance dialogs of their own (Inventory, Defects).

export function maintenanceLocation(action, payload = {}) {
  const query = {}
  if (action === 'create') {
    query.create = payload.mode === 'task' ? 'task' : 'schedule'
    if (payload.deviceId) query.device = String(payload.deviceId)
  } else if (action === 'edit' && payload.id) {
    query.edit = String(payload.id)
  } else if (action === 'complete' && payload.id) {
    query.complete = String(payload.id)
  }
  return { path: '/maintenance', query }
}

export function parseMaintenanceQuery(query = {}) {
  if (query.create) {
    return {
      action: 'create',
      mode: query.create === 'task' ? 'task' : 'schedule',
      deviceId: Number(query.device || 0) || null,
    }
  }
  if (query.edit && Number(query.edit)) return { action: 'edit', id: Number(query.edit) }
  if (query.complete && Number(query.complete)) return { action: 'complete', id: Number(query.complete) }
  return null
}

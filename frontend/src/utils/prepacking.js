// Helpers for what is prepacked for a job (GET /warehouse/packing/jobs/{id}/prepacked) and for what is
// loaded in which vehicle (GET …/loads), also for scans and changes that wait to be sent.

// A flat list of lines becomes the tree that utils/job-cases.js reads: { cases, loose }.
export function prepackedTree(view) {
  const lines = view?.lines || []
  const cases = lines
    .filter(line => line.is_case)
    .map(line => ({ ...line, case_device_id: line.device_id, parent_case_device_id: line.case_device_id, lines: [] }))
  const byId = new Map(cases.map(item => [item.case_device_id, item]))
  const loose = []
  for (const line of lines) {
    // The case can be gone already, for example loaded without a thing that is broken.
    const target = byId.get(line.case_device_id)
    ;(target?.lines || loose).push(line)
  }
  return { cases, loose }
}

// A line and, for a case, everything in it, also in cases inside it.
export function withContents(lines, ids) {
  const taken = new Set(ids)
  let size = -1
  while (size !== taken.size) {
    size = taken.size
    const cases = new Set(lines.filter(line => line.is_case && taken.has(line.id)).map(line => line.device_id))
    for (const line of lines) {
      if (line.case_device_id != null && cases.has(line.case_device_id)) taken.add(line.id)
    }
  }
  return taken
}

export function withoutItems(view, ids) {
  if (!view) return view
  const gone = withContents(view.lines || [], ids)
  return {
    ...view,
    lines: (view.lines || []).filter(line => !gone.has(line.id)),
    taken: (view.taken || []).filter(line => !gone.has(line.id)),
  }
}

// What a scan that waits to be sent will prepack. Nothing is known yet but its code.
export function addQueuedPrepack(view, { scan_code: code, into_case: intoCase, open_case: openCase, quantity }, id = -Date.now()) {
  const base = view || { lines: [], taken: [] }
  const lines = [...(base.lines || [])]
  let target = intoCase && intoCase !== code ? lines.find(line => line.is_case && line.asset_tag === intoCase) : null
  if (intoCase && intoCase !== code && !target) {
    target = queuedLine(id - 1, intoCase, true)
    lines.push(target)
  }
  const index = lines.findIndex(line => line.device_id && line.asset_tag === code)
  const caseFields = { case_device_id: target?.device_id ?? null, case_tag: target?.asset_tag ?? null, case_name: target?.product_name ?? null }
  if (index >= 0) {
    if (target) lines[index] = { ...lines[index], ...caseFields }
  } else {
    lines.push({ ...queuedLine(id, code, Boolean(openCase)), quantity: quantity || 1, ...caseFields })
  }
  return { ...base, lines }
}

function queuedLine(id, code, isCase) {
  return {
    id, device_id: isCase ? `queued:${code}` : null, asset_tag: code, product_id: null, product_name: '', quantity: 1,
    is_case: isCase, case_device_id: null, needed: true, queued: true,
  }
}

// What a scan at the venue that waits to be sent will load.
export function addQueuedHomeLoad(view, { scan_code: code, vehicle_id: vehicleId = null, into_case: intoCase }) {
  if (!view) return view
  const tag = intoCase || code
  return recount({
    ...view,
    entries: view.entries.map(entry => (
      entry.asset_tag === tag ? { ...entry, home: [{ vehicle_id: vehicleId, quantity: entry.quantity }] } : entry
    )),
  })
}

// The answer to a change of vehicle (VehicleChangeRequest in the backend) that waits to be sent.
export function changeVehicleInView(view, payload) {
  if (!view) return view
  return recount({
    ...view,
    entries: view.entries.map(entry => {
      const same = payload.device_id ? entry.device_id === payload.device_id : !entry.device_id && entry.product_id === payload.product_id
      if (!same) return entry
      const next = payload.unload ? [] : [{ vehicle_id: payload.vehicle_id ?? null, quantity: entry.quantity }]
      return { ...entry, [payload.direction]: next }
    }),
  })
}

const loadedUnits = parts => (parts || []).reduce((sum, part) => sum + part.quantity, 0)

function recount(view) {
  return {
    ...view,
    left_at_venue: view.entries.reduce((sum, entry) => sum + Math.max(entry.quantity - loadedUnits(entry.home), 0), 0),
    anything_loaded_home: view.entries.some(entry => entry.home.length),
  }
}

// What is in which vehicle, one group per vehicle in the order of `vehicleIds`. The group of what was
// loaded without a vehicle, or is not loaded at all, comes last.
export function groupByVehicle(view, direction, vehicleIds = []) {
  const groups = new Map(vehicleIds.map(id => [id, []]))
  const rest = []
  for (const entry of view?.entries || []) {
    for (const part of entry[direction]) {
      if (!groups.has(part.vehicle_id)) groups.set(part.vehicle_id, [])
      groups.get(part.vehicle_id).push({ ...entry, quantity: part.quantity })
    }
    const left = entry.quantity - loadedUnits(entry[direction])
    if (left > 0) rest.push({ ...entry, quantity: left })
  }
  const without = groups.get(null) || []
  groups.delete(null)
  return {
    vehicles: [...groups].map(([vehicleId, entries]) => ({ vehicleId, entries })).filter(group => group.entries.length),
    without,
    rest,
  }
}

// What is still to do in the unpack list of a case, by where it goes: [{ place, lines }].
export function groupByPlace(lines) {
  const groups = new Map()
  for (const line of lines || []) {
    const place = line.place || ''
    if (!groups.has(place)) groups.set(place, [])
    groups.get(place).push(line)
  }
  return [...groups].map(([place, items]) => ({ place, lines: items }))
}

// What is in which case on a job: helpers for the answer of GET /warehouse/packing/jobs/{id}/cases,
// { cases: [{ case_device_id, asset_tag, product_name, parent_case_device_id, state, lines }], loose }.

export function caseLabel(item) {
  if (!item) return ''
  return [item.product_name, item.asset_tag].filter(Boolean).join(' · ')
}

// The cases in the order to show them, each right after the one it is in, with how deep it is.
export function caseTree(view) {
  const cases = view?.cases || []
  const ids = new Set(cases.map(item => item.case_device_id))
  const rows = []
  const add = (parentId, depth) => {
    for (const item of cases) {
      const parent = ids.has(item.parent_case_device_id) ? item.parent_case_device_id : null
      if (parent !== parentId || rows.some(row => row.case_device_id === item.case_device_id)) continue
      rows.push({ ...item, depth })
      add(item.case_device_id, depth + 1)
    }
  }
  add(null, 0)
  return rows
}

// "4 × Microphone, 15 × Cable", in the order of the lines.
export function summarizeLines(lines) {
  const counts = new Map()
  for (const line of lines || []) {
    // A scan that waits to be sent has no product name yet.
    const name = line.product_name || line.asset_tag
    counts.set(name, (counts.get(name) || 0) + Number(line.quantity || 1))
  }
  return [...counts].map(([name, count]) => `${count} × ${name}`).join(', ')
}

export function countUnits(lines) {
  return (lines || []).reduce((sum, line) => sum + Number(line.quantity || 1), 0)
}

function copyView(view) {
  return {
    ...view,
    cases: (view?.cases || []).map(item => ({ ...item, lines: [...item.lines] })),
    loose: [...(view?.loose || [])],
  }
}

function linesOf(view, caseId) {
  return view.cases.find(item => item.case_device_id === caseId)?.lines || view.loose
}

function addLine(lines, line) {
  const same = !line.device_id && line.product_id
    ? lines.findIndex(item => !item.device_id && item.product_id === line.product_id)
    : -1
  if (same < 0) lines.push(line)
  else lines[same] = { ...lines[same], quantity: lines[same].quantity + line.quantity }
}

// Whether a case is the given one, or is somewhere inside it.
export function isInside(view, caseId, outerId) {
  const byId = new Map((view?.cases || []).map(item => [item.case_device_id, item]))
  const seen = new Set()
  while (caseId != null && !seen.has(caseId)) {
    if (caseId === outerId) return true
    seen.add(caseId)
    caseId = byId.get(caseId)?.parent_case_device_id
  }
  return false
}

// The view after a move (the payload of POST …/cases/move), for a move that is saved offline.
export function moveInView(view, payload) {
  const next = copyView(view)
  const target = payload.to_case_id ?? null
  if (payload.device_id) {
    for (const lines of [next.loose, ...next.cases.map(item => item.lines)]) {
      const index = lines.findIndex(line => line.device_id === payload.device_id)
      if (index < 0) continue
      const [line] = lines.splice(index, 1)
      linesOf(next, target).push(line)
      break
    }
    const moved = next.cases.find(item => item.case_device_id === payload.device_id)
    if (moved) moved.parent_case_device_id = target
    return next
  }
  const from = linesOf(next, payload.from_case_id ?? null)
  const index = from.findIndex(line => !line.device_id && line.product_id === payload.product_id)
  if (index < 0) return next
  const line = from[index]
  const quantity = Math.min(payload.quantity || line.quantity, line.quantity)
  if (quantity === line.quantity) from.splice(index, 1)
  else from[index] = { ...line, quantity: line.quantity - quantity }
  addLine(linesOf(next, target), { ...line, quantity })
  return next
}

// The view with a scan that waits to be sent. The server knows better once it has it.
export function addQueuedScan(view, { scan_code: code, into_case: intoCase, open_case: openCase, quantity }) {
  const next = copyView(view)
  const all = [next.loose, ...next.cases.map(item => item.lines)]
  const inCase = tag => next.cases.find(item => item.asset_tag === tag)
  const queuedCase = tag => ({
    case_device_id: `queued:${tag}`, asset_tag: tag, product_name: '', parent_case_device_id: null, state: 'queued', lines: [],
  })
  if (intoCase && !inCase(intoCase)) next.cases.push(queuedCase(intoCase))
  const target = (intoCase && intoCase !== code && inCase(intoCase)) || null
  let line = null
  for (const lines of all) {
    const index = lines.findIndex(item => item.device_id && item.asset_tag === code)
    if (index < 0) continue
    // Already packed: a scan with a case open moves it, any other scan changes nothing.
    if (!target) return next
    line = lines.splice(index, 1)[0]
  }
  line ??= { device_id: null, product_id: null, asset_tag: code, product_name: '', quantity: quantity || 1, is_case: Boolean(openCase), state: 'queued' }
  ;(target?.lines || next.loose).push(line)
  if (openCase && !inCase(code)) next.cases.push(queuedCase(code))
  const scanned = inCase(code)
  if (scanned && target) scanned.parent_case_device_id = target.case_device_id
  return next
}

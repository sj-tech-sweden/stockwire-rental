// The reference image (a scanned or drawn floor plan) that is traced over in the layout editor.
// A plan is { file_id, x, y, width, rotation, opacity, locked }: (x, y) is the unrotated top-left
// corner in plan cm, width is how wide the image is in real life, and it turns about its own
// centre like a location does. The depth follows from the picture's aspect ratio.

export const DEFAULT_OPACITY = 0.6
const MIN_WIDTH = 10
const MAX_WIDTH = 1_000_000

const rad = degrees => ((degrees || 0) * Math.PI) / 180

export function planDepth(plan, aspect) {
  return aspect > 0 ? plan.width / aspect : plan.width
}

export function planCentre(plan, aspect) {
  return { x: plan.x + plan.width / 2, y: plan.y + planDepth(plan, aspect) / 2 }
}

function turn(dx, dy, degrees) {
  const c = Math.cos(rad(degrees))
  const s = Math.sin(rad(degrees))
  return { x: dx * c - dy * s, y: dx * s + dy * c }
}

// A new plan for a freshly uploaded picture: as wide as `width` cm, centred on `centre`.
export function newFloorPlan(fileId, aspect, { centre = { x: 0, y: 0 }, width = 3000 } = {}) {
  const depth = aspect > 0 ? width / aspect : width
  return { file_id: fileId, x: Math.round(centre.x - width / 2), y: Math.round(centre.y - depth / 2), width, rotation: 0, opacity: DEFAULT_OPACITY, locked: false }
}

// Keep the numbers the server accepts: a width above zero, opacity 5–100 %, a turn within ±360.
export function sanitizeFloorPlan(plan) {
  const num = (value, fallback) => (Number.isFinite(Number(value)) ? Number(value) : fallback)
  return {
    ...plan,
    x: num(plan.x, 0),
    y: num(plan.y, 0),
    width: Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, num(plan.width, 1000))),
    rotation: Math.max(-360, Math.min(360, num(plan.rotation, 0))),
    opacity: Math.min(1, Math.max(0.05, num(plan.opacity, DEFAULT_OPACITY))),
    locked: Boolean(plan.locked),
  }
}

// Calibrate the scale: two points on the picture that are really `realCm` apart. The picture
// is scaled about the first point, so that point stays where it is.
export function calibrate(plan, aspect, a, b, realCm) {
  const shown = Math.hypot(b.x - a.x, b.y - a.y)
  if (!(shown > 0) || !(realCm > 0)) return plan
  const factor = realCm / shown
  const centre = planCentre(plan, aspect)
  const local = turn(a.x - centre.x, a.y - centre.y, -plan.rotation) // a, in the picture's own axes
  const width = plan.width * factor
  const depth = width / (aspect > 0 ? aspect : 1)
  const shift = turn(local.x * factor, local.y * factor, plan.rotation)
  const newCentre = { x: a.x - shift.x, y: a.y - shift.y }
  return sanitizeFloorPlan({ ...plan, width, x: newCentre.x - width / 2, y: newCentre.y - depth / 2 })
}

// Where the plan puts its centre, for a tidy "move to here" (the picture keeps its size).
export function moveCentreTo(plan, aspect, point) {
  return { ...plan, x: point.x - plan.width / 2, y: point.y - planDepth(plan, aspect) / 2 }
}

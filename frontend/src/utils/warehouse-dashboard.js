import { displayLocale } from './display-locale'

export const WIDGET_IDS = [
  'packing_today',
  'this_week',
  'case_alerts',
  'returns_due',
  'shortages',
  'live_activity',
  'system_health',
  'inventory_counts',
  'jobs_overview',
  'low_availability',
  'led_snapshot',
  'crew_availability',
  'offline_queue',
  'utilisation',
  'idle_stock',
  'shrinkage',
]

// Widgets that read the warehouse reports summary (stores/warehouseReports.js).
export const REPORT_WIDGET_IDS = ['utilisation', 'idle_stock', 'shrinkage']

export const DEFAULT_LAYOUT = [
  { id: 'packing_today', visible: true, span: 'full' },
  { id: 'this_week', visible: true, span: 'wide' },
  { id: 'case_alerts', visible: true, span: 'compact' },
  { id: 'returns_due', visible: true, span: 'compact' },
  { id: 'shortages', visible: true, span: 'compact' },
  { id: 'live_activity', visible: true, span: 'wide' },
  { id: 'system_health', visible: true, span: 'compact' },
  { id: 'inventory_counts', visible: true, span: 'wide' },
  { id: 'jobs_overview', visible: true, span: 'compact' },
  { id: 'low_availability', visible: true, span: 'wide' },
  { id: 'led_snapshot', visible: true, span: 'compact' },
  { id: 'crew_availability', visible: true, span: 'compact' },
  { id: 'offline_queue', visible: true, span: 'compact' },
  // Warehouse reports start hidden: they read the whole movements ledger.
  { id: 'utilisation', visible: false, span: 'compact' },
  { id: 'idle_stock', visible: false, span: 'compact' },
  { id: 'shrinkage', visible: false, span: 'compact' },
]

// Widgets a preset can show. Offline queue is per browser, so it is never part of a preset.
export const PRESET_WIDGET_IDS = [
  'packing_today',
  'this_week',
  'case_alerts',
  'returns_due',
  'shortages',
  'live_activity',
  'system_health',
  'inventory_counts',
  'jobs_overview',
  'low_availability',
  'led_snapshot',
  'crew_availability',
]

export const SPAN_CLASSES = {
  compact: 'col-12 col-md-4',
  wide: 'col-12 col-md-8',
  full: 'col-12',
}

export const SPAN_OPTIONS = ['compact', 'wide', 'full']

export const DASHBOARD_STATUS_OPTIONS = ['draft', 'confirmed', 'in_progress', 'completed', 'cancelled']

export function toYmd(date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export function visibleLayout(layout) {
  return (layout || []).filter(item => item.visible)
}

export function moveLayoutItem(layout, index, delta) {
  const target = index + delta
  if (target < 0 || target >= layout.length) return layout
  const next = [...layout]
  const [item] = next.splice(index, 1)
  next.splice(target, 0, item)
  return next
}

export function newFilterId() {
  return `f_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
}

export function progressRatio(packed, needed) {
  const total = Number(needed || 0)
  if (total <= 0) return 0
  return Math.min(Number(packed || 0) / total, 1)
}

export function formatDay(value) {
  if (!value) return '-'
  const parsed = new Date(`${String(value).slice(0, 10)}T00:00:00`)
  if (Number.isNaN(parsed.getTime())) return String(value)
  return parsed.toLocaleDateString(displayLocale(), { weekday: 'short', day: 'numeric', month: 'short' })
}

// Presets list only the widgets they show. Applying one to a dashboard gives every
// widget in `allIds` a position: listed widgets keep the preset's order and span, the
// rest stay in place but hidden.
export function layoutFromPreset(presetLayout, allIds) {
  const listed = (presetLayout || []).filter(item => allIds.includes(item.id))
  const listedIds = new Set(listed.map(item => item.id))
  const hidden = allIds
    .filter(id => !listedIds.has(id))
    .map(id => ({ id, visible: false, span: 'compact' }))
  return [
    ...listed.map(item => ({ id: item.id, visible: true, span: item.span || 'compact' })),
    ...hidden,
  ]
}

export function presetFromLayout(layout) {
  return (layout || [])
    .filter(item => item.visible)
    .map(item => ({ id: item.id, visible: true, span: item.span || 'compact' }))
}

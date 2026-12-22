// The parts of the app an admin can turn off (Settings > Modules). Turning one off hides it;
// the data stays. Keep the keys in step with backend/app/domain/settings/routes/modules.py.
export const MODULES = [
  { key: 'purchasing', icon: 'receipt_long', paths: ['/purchase-orders', '/receive', '/vendor-catalog'] },
  { key: 'stocktake', icon: 'fact_check', paths: ['/stocktake'] },
  { key: 'labels', icon: 'print', paths: ['/labels'] },
  { key: 'leds', icon: 'lightbulb', paths: [] },
  { key: 'projects', icon: 'folder', paths: ['/projects'] },
  { key: 'crew', icon: 'groups', paths: ['/crew'] },
  { key: 'routes', icon: 'alt_route', paths: ['/route-planner'] },
  { key: 'finance', icon: 'payments', paths: ['/finance'] },
  { key: 'displays', icon: 'tv', paths: ['/displays'] },
]

const WIDGET_MODULES = { crew_availability: 'crew', led_snapshot: 'leds' }

// The module a page belongs to, or null for pages that are always there.
export function moduleForPath(path) {
  const clean = String(path || '').split(/[?#]/)[0]
  return MODULES.find(module => module.paths.some(base => clean === base || clean.startsWith(`${base}/`)))?.key ?? null
}

export function moduleForWidget(id) {
  return WIDGET_MODULES[id] ?? null
}

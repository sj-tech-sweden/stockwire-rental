// The parts of the app an admin can turn off (Settings > Modules). Turning one off hides it;
// the data stays. Keep the keys in step with backend/app/domain/settings/routes/modules.py.
// Inventory, jobs and scanning are the core that the other parts link to, so they are always on.
export const MODULES = [
  { key: 'purchasing', icon: 'receipt_long', paths: ['/purchase-orders', '/receive', '/vendor-catalog'] },
  { key: 'transfers', icon: 'swap_horiz', paths: ['/transfers'] },
  { key: 'stocktake', icon: 'fact_check', paths: ['/stocktake'] },
  { key: 'labels', icon: 'print', paths: ['/labels'] },
  { key: 'leds', icon: 'lightbulb', paths: [] },
  { key: 'maintenance', icon: 'build_circle', paths: ['/maintenance'] },
  { key: 'followUps', icon: 'assignment_late', paths: ['/returns/follow-ups'] },
  { key: 'projects', icon: 'folder', paths: ['/projects'] },
  { key: 'crew', icon: 'groups', paths: ['/crew'] },
  { key: 'routes', icon: 'alt_route', paths: ['/route-planner'] },
  { key: 'finance', icon: 'payments', paths: ['/finance'] },
  { key: 'displays', icon: 'tv', paths: ['/displays'] },
  { key: 'companies', icon: 'business', paths: ['/companies'] },
  { key: 'persons', icon: 'person', paths: ['/persons'] },
  { key: 'venues', icon: 'place', paths: ['/venues'] },
  { key: 'reports', icon: 'summarize', paths: ['/reports'] },
  { key: 'activity', icon: 'history', paths: ['/activity'] },
  { key: 'assistant', icon: 'smart_toy', paths: [] },
]

const WIDGET_MODULES = {
  crew_availability: 'crew',
  led_snapshot: 'leds',
  live_activity: 'activity',
  utilisation: 'reports',
  idle_stock: 'reports',
  shrinkage: 'reports',
}

// The module a page belongs to, or null for pages that are always there.
export function moduleForPath(path) {
  const clean = String(path || '').split(/[?#]/)[0]
  return MODULES.find(module => module.paths.some(base => clean === base || clean.startsWith(`${base}/`)))?.key ?? null
}

export function moduleForWidget(id) {
  return WIDGET_MODULES[id] ?? null
}

// `rules` is the answer of GET /settings/modules/rules: the modules that are off for everyone, and
// the own settings of roles and users. The most specific one counts: user, then role, then everyone.
export function isModuleOn(rules, key, { role, userId } = {}) {
  return rules.users?.[userId]?.[key] ?? rules.roles?.[role]?.[key] ?? !rules.disabled.includes(key)
}

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Each store is a recording fake: any method called on it is a vi.fn.
const h = vi.hoisted(() => {
  const stores = new Map()
  const fakeStore = (name) => {
    if (!stores.has(name)) {
      const state = { displays: [], lastParams: {}, definitionsEntityType: null, canManageSettings: false }
      stores.set(name, new Proxy(state, {
        get(target, prop) {
          if (!(prop in target)) target[prop] = vi.fn(async () => undefined)
          return target[prop]
        },
      }))
    }
    return stores.get(name)
  }
  return { stores, fakeStore, handler: { current: null } }
})
const fakeStore = h.fakeStore

vi.mock('../../src/services/realtime/client', () => ({
  startRealtime: vi.fn(),
  subscribeRoom: vi.fn(),
  subscribeRealtime: (fn) => { h.handler.current = fn },
}))
vi.mock('../../src/boot/orbit-sync', () => ({ flushQueue: vi.fn() }))
vi.mock('../../src/utils/runtime-config', () => ({ getApiBaseUrl: () => 'http://test' }))
vi.mock('../../src/stores/activity', () => ({ useActivityStore: () => fakeStore('activity') }))
vi.mock('../../src/stores/companies', () => ({ useCompaniesStore: () => fakeStore('companies') }))
vi.mock('../../src/stores/crew', () => ({ useCrewStore: () => fakeStore('crew') }))
vi.mock('../../src/stores/inventory', () => ({ useInventoryStore: () => fakeStore('inventory') }))
vi.mock('../../src/stores/jobs', () => ({ useJobsStore: () => fakeStore('jobs') }))
vi.mock('../../src/stores/purchasing', () => ({ usePurchasingStore: () => fakeStore('purchasing') }))
vi.mock('../../src/stores/routePlanner', () => ({ useRoutePlannerStore: () => fakeStore('routePlanner') }))
vi.mock('../../src/stores/venues', () => ({ useVenuesStore: () => fakeStore('venues') }))
vi.mock('../../src/stores/warehouse', () => ({ useWarehouseStore: () => fakeStore('warehouse') }))
vi.mock('../../src/stores/warehouseLeds', () => ({ useWarehouseLedsStore: () => fakeStore('warehouseLeds') }))
vi.mock('../../src/stores/notifications', () => ({ useNotificationsStore: () => fakeStore('notifications') }))
vi.mock('../../src/stores/finance', () => ({ useFinanceStore: () => fakeStore('finance') }))
vi.mock('../../src/stores/users', () => ({ useUsersStore: () => fakeStore('users') }))
vi.mock('../../src/stores/auth', () => ({ useAuthStore: () => fakeStore('auth') }))
vi.mock('../../src/stores/reports', () => ({ useReportsStore: () => fakeStore('reports') }))
vi.mock('../../src/stores/quotes', () => ({ useQuotesStore: () => fakeStore('quotes') }))
vi.mock('../../src/stores/calendarFeeds', () => ({ useCalendarFeedsStore: () => fakeStore('calendarFeeds') }))
vi.mock('../../src/stores/settings', () => ({ useSettingsStore: () => fakeStore('settings') }))
vi.mock('../../src/stores/autoSave', () => ({ useAutoSaveStore: () => fakeStore('autoSave') }))
vi.mock('../../src/stores/caseSuggestions', () => ({ useCaseSuggestionsStore: () => fakeStore('caseSuggestions') }))
vi.mock('../../src/stores/storage', () => ({ useStorageStore: () => fakeStore('storage') }))
vi.mock('../../src/stores/persons', () => ({ usePersonsStore: () => fakeStore('persons') }))
vi.mock('../../src/stores/projects', () => ({ useProjectsStore: () => fakeStore('projects') }))
vi.mock('../../src/stores/displays', () => ({ useDisplaysStore: () => fakeStore('displays') }))
vi.mock('../../src/stores/customFields', () => ({ useCustomFieldsStore: () => fakeStore('customFields') }))

import boot from '../../src/boot/realtime-sync'

const store = (name) => h.fakeStore(name)
async function emit(topic, payload = {}) {
  h.handler.current({ topic, payload })
  await vi.advanceTimersByTimeAsync(400)
}

describe('realtime subscribers (#956)', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    h.stores.clear()
    boot({ store: {} })
  })
  afterEach(() => vi.useRealTimers())

  it('refreshes persons with the params the page last used', async () => {
    store('persons').lastParams = { q: 'ada' }
    await emit('persons.updated', { entity: 'person', action: 'update', id: 1 })
    expect(store('persons').fetchAll).toHaveBeenCalledWith({ q: 'ada' })
  })

  it('refreshes projects and custom field definitions', async () => {
    store('customFields').definitionsEntityType = 'product'
    await emit('projects.updated')
    await emit('custom_fields.updated', { entity: 'definition', action: 'create', id: 3 })
    expect(store('projects').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('customFields').fetchDefinitions).toHaveBeenCalledWith('product')
  })

  it('refreshes the admin displays list only once it has been loaded', async () => {
    await emit('displays.updated', { entity: 'preset', action: 'create', id: 1 })
    expect(store('displays').fetchDisplays).not.toHaveBeenCalled()
    store('displays').displays = [{ id: 1 }]
    await emit('displays.updated', { entity: 'display', action: 'update', id: 1 })
    expect(store('displays').fetchDisplays).toHaveBeenCalledTimes(1)
  })

  it('reloads only the settings area that changed', async () => {
    await emit('settings.updated', { entity: 'location_types', action: 'update' })
    const settings = store('settings')
    expect(settings.fetchLocationTypes).toHaveBeenCalledTimes(1)
    expect(settings.fetchProductDefaults).not.toHaveBeenCalled()
    expect(settings.fetchIntegrations).not.toHaveBeenCalled()
  })

  it('fetches integrations once when several integration events arrive together', async () => {
    store('auth').canManageSettings = true
    h.handler.current({ topic: 'settings.updated', payload: { entity: 'partner' } })
    h.handler.current({ topic: 'settings.updated', payload: { entity: 'integrations' } })
    await emit('settings.updated', { entity: 'twenty' })
    expect(store('settings').fetchIntegrations).toHaveBeenCalledTimes(1)
    expect(store('settings').fetchTwentyConfig).toHaveBeenCalledTimes(1)
  })

  it('skips admin-only settings for other roles', async () => {
    await emit('settings.updated', { entity: 'smtp' })
    await emit('settings.updated', { entity: 'twenty' })
    expect(store('settings').fetchSmtpSettings).not.toHaveBeenCalled()
    expect(store('settings').fetchTwentyConfig).not.toHaveBeenCalled()
  })

  it('ignores settings events it has no refresher for', async () => {
    await emit('settings.updated', { entity: 'integration', action: 'eventory_sync_status' })
    expect(store('settings').fetchIntegrations).not.toHaveBeenCalled()
  })

  it('refreshes only the scanned devices and job on a scan, not everything', async () => {
    store('warehouse').dashboard = null
    await emit('inventory.scan', { action: 'job_out', success: true, device_id: 4, job_id: 9 })
    await emit('jobs.updated', { entity: 'job_requirement', action: 'scan_out', id: 9 })

    expect(store('inventory').refreshDevicesAndProducts).toHaveBeenCalledWith([4])
    expect(store('inventory').refreshCheckedOutDevices).toHaveBeenCalled()
    expect(store('inventory').fetchAll).not.toHaveBeenCalled()
    expect(store('jobs').fetchRequirementsForJob).toHaveBeenCalledWith(9)
    expect(store('jobs').fetchAll).not.toHaveBeenCalled()
    expect(store('caseSuggestions').refreshAll).not.toHaveBeenCalled()
    // The dashboard is not open on this screen.
    expect(store('warehouse').fetchDashboard).not.toHaveBeenCalled()
  })

  it('refreshes all case suggestions when a case or a move is scanned', async () => {
    await emit('inventory.scan', { action: 'job_out', success: true, device_id: 4, device_ids: [4, 5], job_id: 9 })
    expect(store('inventory').refreshDevicesAndProducts).toHaveBeenCalledWith([4, 5])
    expect(store('caseSuggestions').refreshAll).toHaveBeenCalledTimes(1)
    await emit('inventory.scan', { action: 'move', success: true, device_id: 6 })
    expect(store('caseSuggestions').refreshAll).toHaveBeenCalledTimes(2)
  })

  it('ignores lookups and failed scans', async () => {
    await emit('inventory.scan', { action: 'lookup', success: true, device_id: 4 })
    await emit('inventory.scan', { action: 'job_out', success: false, device_id: 4 })

    expect(store('inventory').refreshDevicesAndProducts).not.toHaveBeenCalled()
    expect(store('inventory').fetchAll).not.toHaveBeenCalled()
  })

  it('still reloads fully for other inventory and job changes', async () => {
    store('warehouse').dashboard = { packing_today: [] }
    await emit('inventory.updated', { entity: 'product', action: 'update', id: 1 })
    await emit('jobs.updated', { entity: 'job', action: 'update', id: 2 })
    expect(store('inventory').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('jobs').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('warehouse').fetchDashboard).toHaveBeenCalled()
    expect(store('warehouse').fetchPreferences).not.toHaveBeenCalled()
  })

  it('reloads inventory and jobs after reconnecting, since events were missed', async () => {
    await emit('realtime.connected', { reconnected: true })
    expect(store('inventory').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('jobs').fetchAll).toHaveBeenCalledTimes(1)
  })
})

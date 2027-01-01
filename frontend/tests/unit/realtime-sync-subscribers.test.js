import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Each store is a recording fake: any method called on it is a vi.fn.
const h = vi.hoisted(() => {
  const stores = new Map()
  const fakeStore = (name) => {
    if (!stores.has(name)) {
      const state = { displays: [], lastParams: {}, canManageSettings: false }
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
vi.mock('../../src/stores/productModels', () => ({ useProductModelsStore: () => fakeStore('productModels') }))
vi.mock('../../src/stores/sites', () => ({ useSitesStore: () => fakeStore('sites') }))
vi.mock('../../src/stores/modules', () => ({ useModulesStore: () => fakeStore('modules') }))
vi.mock('../../src/stores/firstStart', () => ({ useFirstStartStore: () => fakeStore('firstStart') }))
vi.mock('../../src/stores/transfers', () => ({ useTransfersStore: () => fakeStore('transfers') }))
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
vi.mock('../../src/stores/stocktake', () => ({ useStocktakeStore: () => fakeStore('stocktake') }))
vi.mock('../../src/stores/warehouseReports', () => ({ useWarehouseReportsStore: () => fakeStore('warehouseReports') }))
vi.mock('../../src/stores/projects', () => ({ useProjectsStore: () => fakeStore('projects') }))
vi.mock('../../src/stores/backups', () => ({ useBackupsStore: () => fakeStore('backups') }))
vi.mock('../../src/services/restore', () => ({ checkRestore: vi.fn() }))
vi.mock('../../src/stores/displays', () => ({ useDisplaysStore: () => fakeStore('displays') }))
vi.mock('../../src/stores/customFields', () => ({ useCustomFieldsStore: () => fakeStore('customFields') }))
vi.mock('../../src/stores/packing', () => ({ usePackingStore: () => fakeStore('packing') }))
vi.mock('../../src/stores/prepacking', () => ({ usePrepackingStore: () => fakeStore('prepacking') }))

import boot from '../../src/boot/realtime-sync'
import { checkRestore } from '../../src/services/restore'

const store = (name) => h.fakeStore(name)
async function emit(topic, payload = {}) {
  h.handler.current({ topic, payload })
  await vi.advanceTimersByTimeAsync(400)
}

describe('backups', () => {
  it('reloads the list, and closes the app during a restore', async () => {
    vi.useFakeTimers()
    h.stores.clear()
    boot({ store: {} })
    await emit('backups.updated', { entity: 'backup', action: 'create' })
    expect(store('backups').refreshLoaded).toHaveBeenCalledOnce()
    expect(checkRestore).not.toHaveBeenCalled()
    await emit('backups.updated', { entity: 'restore', action: 'started' })
    expect(checkRestore).toHaveBeenCalledOnce()
    vi.useRealTimers()
  })
})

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

  it('reloads the warehouse reports once after a burst of stock events', async () => {
    await emit('inventory.scan', { action: 'scan_out', device_ids: [1] })
    await emit('jobs.updated', { entity: 'job', action: 'update', id: 2 })
    expect(store('warehouseReports').refreshLoaded).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(5000)
    expect(store('warehouseReports').refreshLoaded).toHaveBeenCalledTimes(1)
  })

  it('refreshes projects and custom field definitions', async () => {
    await emit('projects.updated')
    await emit('custom_fields.updated', { entity: 'definition', action: 'create', id: 3 })
    expect(store('projects').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('customFields').fetchDefinitions).toHaveBeenCalled()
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

  it('hides or shows a module on every open screen when an admin switches it', async () => {
    await emit('settings.updated', { entity: 'modules', action: 'update' })
    expect(store('modules').fetch).toHaveBeenCalledTimes(1)
  })

  it('looks up the modules again when a user is changed, since another role can show others', async () => {
    await emit('auth.updated', { entity: 'user', action: 'update', id: 1 })
    expect(store('modules').fetch).toHaveBeenCalledTimes(1)
  })

  it('shows the progress of the first start guide and the invitations to admins only', async () => {
    store('auth').isAdmin = false
    await emit('settings.updated', { entity: 'first_start' })
    await emit('auth.updated', { entity: 'invitation' })
    expect(store('firstStart').fetch).not.toHaveBeenCalled()
    expect(store('auth').fetchInvitations).not.toHaveBeenCalled()

    store('auth').isAdmin = true
    store('auth').canManageSettings = true
    await emit('settings.updated', { entity: 'first_start' })
    await emit('auth.updated', { entity: 'invitation' })
    expect(store('firstStart').fetch).toHaveBeenCalledTimes(1)
    expect(store('auth').fetchInvitations).toHaveBeenCalledTimes(1)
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

  it('still reloads fully for bulk changes and events without an id', async () => {
    store('warehouse').dashboard = { packing_today: [] }
    await emit('inventory.updated', { entity: 'product', action: 'bulk_update', count: 12 })
    await emit('jobs.updated', { action: 'updated' })
    expect(store('inventory').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('jobs').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('warehouse').fetchDashboard).toHaveBeenCalled()
    expect(store('warehouse').fetchPreferences).not.toHaveBeenCalled()
  })

  it('refreshes only the device or product that changed', async () => {
    await emit('inventory.updated', { entity: 'product', action: 'update', id: 1 })
    await emit('inventory.updated', { entity: 'device', action: 'delete', id: 4 })
    await emit('inventory.updated', { entity: 'device_component', action: 'update', device_id: 6 })
    expect(store('inventory').refreshProductsByIds).toHaveBeenCalledWith([1])
    expect(store('inventory').refreshDevicesAndProducts).toHaveBeenCalledWith([4])
    expect(store('inventory').refreshDevicesAndProducts).toHaveBeenCalledWith([6])
    expect(store('inventory').fetchAll).not.toHaveBeenCalled()
    expect(store('caseSuggestions').refreshAll).toHaveBeenCalled()
  })

  it('refreshes only the list a defect, maintenance, zone or category change touches', async () => {
    await emit('inventory.updated', { entity: 'defect_report', action: 'create', id: 3, device_id: 7 })
    expect(store('inventory').fetchDefectReports).toHaveBeenCalledTimes(1)
    expect(store('inventory').refreshDevicesAndProducts).toHaveBeenCalledWith([7])
    await emit('inventory.updated', { entity: 'defect_comment', action: 'create', id: 9 })
    await emit('inventory.updated', { entity: 'maintenance_comment', action: 'create', id: 2 })
    await emit('inventory.updated', { entity: 'zone', action: 'update', id: 5 })
    await emit('inventory.updated', { entity: 'category', action: 'update', id: 8 })
    expect(store('inventory').fetchDefectReports).toHaveBeenCalledTimes(2)
    expect(store('inventory').refreshMaintenanceLists).toHaveBeenCalledTimes(1)
    expect(store('inventory').fetchZones).toHaveBeenCalledTimes(1)
    expect(store('inventory').fetchCategories).toHaveBeenCalledTimes(1)
    expect(store('inventory').fetchAll).not.toHaveBeenCalled()
    // Comments, zones and categories don't change what is free to pack.
    expect(store('caseSuggestions').refreshAll).toHaveBeenCalledTimes(1)
  })

  it('reloads only the list of 3D models when one is chosen, and only if it was loaded', async () => {
    store('productModels').loaded = false
    await emit('inventory.updated', { entity: 'product_model', action: 'set', scope: 'product', ref: '1' })
    expect(store('productModels').fetchAll).not.toHaveBeenCalled()
    store('productModels').loaded = true
    await emit('inventory.updated', { entity: 'product_model', action: 'delete', scope: 'product', ref: '1' })
    expect(store('productModels').fetchAll).toHaveBeenCalledTimes(1)
    // New suggested categories come with a model.
    await emit('inventory.updated', { entity: 'category', action: 'prefill', id: null })
    expect(store('productModels').fetchAll).toHaveBeenCalledTimes(2)
    expect(store('inventory').fetchAll).not.toHaveBeenCalled()
  })

  it('refreshes the sites and the zones when a site changes, without a full reload', async () => {
    await emit('inventory.updated', { entity: 'site', action: 'update', id: 2 })
    expect(store('sites').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('inventory').fetchZones).toHaveBeenCalledTimes(1)
    expect(store('inventory').fetchAll).not.toHaveBeenCalled()
  })

  it('refreshes the transfers and reloads the stock a transfer moved', async () => {
    await emit('inventory.updated', { entity: 'transfer', action: 'pack', id: 3 })
    expect(store('transfers').refreshAll).toHaveBeenCalledTimes(1)
    expect(store('inventory').fetchAll).toHaveBeenCalledTimes(1)
  })

  it('still reloads everything when a zone is deleted, since devices may lose their location', async () => {
    await emit('inventory.updated', { entity: 'zone', action: 'bulk_delete', count: 2 })
    expect(store('inventory').fetchAll).toHaveBeenCalledTimes(1)
  })

  it('refreshes only the job, or the one job\'s requirements, that changed', async () => {
    await emit('jobs.updated', { entity: 'job', action: 'update', id: 2 })
    await emit('jobs.updated', { entity: 'requirement', action: 'create', id: 11, job_id: 5 })
    await emit('jobs.updated', { entity: 'subrental_request', action: 'sync', job_id: 6 })
    expect(store('jobs').refreshJob).toHaveBeenCalledWith(2)
    expect(store('jobs').fetchRequirementsForJob).toHaveBeenCalledWith(5)
    expect(store('jobs').fetchRequirementsForJob).toHaveBeenCalledWith(6)
    expect(store('jobs').fetchAll).not.toHaveBeenCalled()
  })

  it('reloads the activity log only where it is open, with the same filter', async () => {
    await emit('inventory.updated', { entity: 'device', action: 'update', id: 1 })
    expect(store('activity').refreshLoaded).toHaveBeenCalled()
    expect(store('activity').fetchLogs).not.toHaveBeenCalled()
  })

  it('reloads inventory and jobs after reconnecting, since events were missed', async () => {
    await emit('realtime.connected', { reconnected: true })
    expect(store('inventory').fetchAll).toHaveBeenCalledTimes(1)
    expect(store('jobs').fetchAll).toHaveBeenCalledTimes(1)
  })
})

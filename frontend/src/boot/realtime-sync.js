import { useActivityStore } from '../stores/activity'
import { useCompaniesStore } from '../stores/companies'
import { useCrewStore } from '../stores/crew'
import { useInventoryStore } from '../stores/inventory'
import { useProductModelsStore } from '../stores/productModels'
import { useSitesStore } from '../stores/sites'
import { useModulesStore } from '../stores/modules'
import { useFirstStartStore } from '../stores/firstStart'
import { useTransfersStore } from '../stores/transfers'
import { useJobsStore } from '../stores/jobs'
import { usePurchasingStore } from '../stores/purchasing'
import { useRoutePlannerStore } from '../stores/routePlanner'
import { useVenuesStore } from '../stores/venues'
import { useWarehouseStore } from '../stores/warehouse'
import { useWarehouseLedsStore } from '../stores/warehouseLeds'
import { useNotificationsStore } from '../stores/notifications'
import { useFinanceStore } from '../stores/finance'
import { useUsersStore } from '../stores/users'
import { useAuthStore } from '../stores/auth'
import { useReportsStore } from '../stores/reports'
import { useQuotesStore } from '../stores/quotes'
import { useCalendarFeedsStore } from '../stores/calendarFeeds'
import { useSettingsStore } from '../stores/settings'
import { useAutoSaveStore } from '../stores/autoSave'
import { useCaseSuggestionsStore } from '../stores/caseSuggestions'
import { useStorageStore } from '../stores/storage'
import { usePersonsStore } from '../stores/persons'
import { useBackupsStore } from '../stores/backups'
import { useProjectsStore } from '../stores/projects'
import { useDisplaysStore } from '../stores/displays'
import { useCustomFieldsStore } from '../stores/customFields'
import { useStocktakeStore } from '../stores/stocktake'
import { useWarehouseReportsStore } from '../stores/warehouseReports'
import { usePackingStore } from '../stores/packing'
import { usePrepackingStore } from '../stores/prepacking'
import { startRealtime, subscribeRealtime, subscribeRoom } from '../services/realtime/client'
import { flushQueue } from './orbit-sync'
import { setBackendReachable } from '../services/offline/orbitSync'
import { checkRestore } from '../services/restore'
import { getApiBaseUrl } from '../utils/runtime-config'

function debounce(fn, waitMs = 350) {
  let timer = null
  return (...args) => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = null
      fn(...args)
    }, waitMs)
  }
}

export default ({ store }) => {
  const apiBase = getApiBaseUrl()

  // Room-scoped packing and display events reach clients that join the warehouse room.
  subscribeRoom('warehouse')
  startRealtime({
    apiBase,
    tokenProvider: () => localStorage.getItem('sw_token') || localStorage.getItem('sw_display_token') || '',
  })

  const inventoryStore = useInventoryStore(store)
  const productModelsStore = useProductModelsStore(store)
  const sitesStore = useSitesStore(store)
  const modulesStore = useModulesStore(store)
  const firstStartStore = useFirstStartStore(store)
  const transfersStore = useTransfersStore(store)
  const jobsStore = useJobsStore(store)
  const companiesStore = useCompaniesStore(store)
  const venuesStore = useVenuesStore(store)
  const crewStore = useCrewStore(store)
  const purchasingStore = usePurchasingStore(store)
  const routePlannerStore = useRoutePlannerStore(store)
  const warehouseLedsStore = useWarehouseLedsStore(store)
  const packingStore = usePackingStore(store)
  const prepackingStore = usePrepackingStore(store)
  window.addEventListener('online', () => {
    void packingStore.reconnectPickLists()
  })
  // Any device's scan out or in changes what is still to pack, so re-read the lists.
  const refreshPickLists = debounce(() => {
    void packingStore.refreshPickList()
  })
  // What is in which case, for the jobs that a page shows. Scans come fast, so not for each one.
  const pendingCaseJobs = new Set()
  const refreshCases = debounce(async () => {
    const ids = [...pendingCaseJobs]
    pendingCaseJobs.clear()
    await Promise.all(ids.flatMap(id => [packingStore.refreshFollowedCases(id), prepackingStore.refreshFollowed({ jobId: id })]))
    await prepackingStore.refreshToUnpack()
    await Promise.allSettled(ids.map(id => routePlannerStore.refreshProgress(id)))
  })
  // A device that breaks, or a route or vehicle that changes, says nothing about which job it touches.
  const refreshPrepacked = debounce(() => {
    void prepackingStore.refreshFollowed({ kind: 'prepacked' })
    void prepackingStore.refreshToUnpack()
  })
  const refreshTransport = debounce(() => {
    void prepackingStore.refreshFollowed({ kind: 'transport' })
  })
  const notificationsStore = useNotificationsStore(store)
  const financeStore = useFinanceStore(store)
  const usersStore = useUsersStore(store)
  const authStore = useAuthStore(store)
  const reportsStore = useReportsStore(store)
  const quotesStore = useQuotesStore(store)
  const calendarFeedsStore = useCalendarFeedsStore(store)
  const settingsStore = useSettingsStore(store)
  const storageStore = useStorageStore(store)
  const activityStore = useActivityStore(store)
  const warehouseStore = useWarehouseStore(store)
  const autoSaveStore = useAutoSaveStore(store)
  const caseSuggestionsStore = useCaseSuggestionsStore(store)
  const personsStore = usePersonsStore(store)
  const projectsStore = useProjectsStore(store)
  const backupsStore = useBackupsStore(store)
  const displaysStore = useDisplaysStore(store)
  const customFieldsStore = useCustomFieldsStore(store)
  const stocktakeStore = useStocktakeStore(store)
  const warehouseReportsStore = useWarehouseReportsStore(store)

  const refreshCaseSuggestions = debounce(async () => {
    await caseSuggestionsStore.refreshAll()
  })

  // A scan only affects the scanned job's case suggestions; reloading every
  // job viewed this session on each scan cost two requests per job.
  const pendingSuggestionJobs = new Set()
  const refreshScannedJobSuggestions = debounce(async () => {
    const ids = [...pendingSuggestionJobs].filter(id => caseSuggestionsStore.suggestionsByJob[id])
    pendingSuggestionJobs.clear()
    await Promise.allSettled(ids.map(id => caseSuggestionsStore.fetchSuggestions(id)))
  })

  const refreshCrew = debounce(async () => {
    // Crew has no single fetchAll(); re-fetch every collection that the
    // `crew.updated` event may have changed, then bump the revision so
    // dependent views (quote builder, job crew panels) refresh too.
    await Promise.allSettled([
      crewStore.fetchRoles(),
      crewStore.fetchMembers(),
      crewStore.fetchSkills(),
      crewStore.fetchCertifications(),
    ])
    crewStore.crewRevision++
  })

  // Stocktakes: refresh the list if it was loaded, and each count open on
  // this client (other phones counting the same zone tick off here too).
  const pendingStocktakes = new Set()
  const refreshStocktakes = debounce(async () => {
    const ids = [...pendingStocktakes].filter(id => stocktakeStore.views?.[id])
    pendingStocktakes.clear()
    const tasks = ids.map(id => stocktakeStore.fetchSession(id))
    if (stocktakeStore.source && stocktakeStore.source !== 'none') {
      tasks.push(stocktakeStore.fetchSessions(), stocktakeStore.fetchOverview())
    }
    await Promise.allSettled(tasks)
  })

  const refreshPurchasing = debounce(async () => {
    await Promise.allSettled([purchasingStore.fetchPurchaseOrders()])
  })

  const refreshRoutePlanner = debounce(async () => {
    await Promise.allSettled([
      routePlannerStore.fetchVehicles(),
      routePlannerStore.fetchRoutes(),
    ])
  })

  const refreshWarehouseLeds = debounce(async () => {
    await Promise.allSettled([
      warehouseLedsStore.fetchControllers(),
      warehouseLedsStore.fetchMappings(),
    ])
  })

  // The Warehouse Dashboard reads jobs, stock and case data, so it refreshes on
  // those topics as well as on its own "warehouse.updated" preference changes.
  const refreshWarehouse = debounce(async () => {
    await warehouseStore.refresh()
  })

  // Stock and job changes only matter to the dashboard once it has been
  // opened, and they never change its preferences.
  const refreshWarehouseDashboard = debounce(async () => {
    if (!warehouseStore.dashboard) return
    await Promise.allSettled([warehouseStore.fetchDashboard()])
  })

  // Warehouse reports read the whole movements ledger, so they reload only once
  // opened on this client, and at most every few seconds while scans come in.
  const refreshWarehouseReports = debounce(async () => {
    await warehouseReportsStore.refreshLoaded()
  }, 5000)

  const refreshNotifications = debounce(async () => {
    await Promise.allSettled([
      notificationsStore.fetchPreferences(),
      notificationsStore.fetchTemplates(),
      notificationsStore.fetchMyPreferences(),
    ])
  })

  const refreshFinance = debounce(async () => {
    await Promise.allSettled([
      financeStore.fetchTransactions(),
      financeStore.fetchSummary(),
      financeStore.fetchJobInsights(),
    ])
  })

  // User-management mutations are emitted under the "auth.updated" topic.
  // Both the auth store and the users store hold user/role/api-key lists used
  // by different parts of the UI, so refresh both.
  const refreshAuth = debounce(async () => {
    await Promise.allSettled([
      authStore.fetchUsers(),
      authStore.fetchApiKeys(),
      ...(authStore.isAdmin ? [authStore.fetchInvitations()] : []),
      usersStore.fetchUsers(),
      usersStore.listRoles(),
      usersStore.listApiKeys(),
      // Another role can show other modules.
      modulesStore.fetch(),
    ])
  })

  // Calendar feeds: keep both the canonical feed store and the settings store's
  // mirrored calendarFeeds ref (consumed by JobsPage/SettingsPage) in sync.
  const refreshCalendarFeeds = debounce(async () => {
    await Promise.allSettled([
      calendarFeedsStore.fetchFeeds(),
      settingsStore.fetchCalendarFeeds(),
    ])
  })

  // Storage file uploads/deletes are broadcast under "storage.updated". Rather
  // than fetching every file globally, we just invalidate the storage store;
  // each mounted EntityAttachmentsPanel watches the revision and reloads its own
  // entity.
  const refreshStorage = debounce(async () => {
    storageStore.invalidate()
  })

  const refreshPersons = debounce(async () => {
    await Promise.allSettled([personsStore.fetchAll(personsStore.lastParams)])
  })

  const refreshProjects = debounce(async () => {
    await Promise.allSettled([projectsStore.fetchAll()])
  })

  // Only the admin displays list; paired /display screens return early below.
  const refreshDisplays = debounce(async () => {
    if (!displaysStore.displays.length) return
    await Promise.allSettled([displaysStore.fetchDisplays()])
  })

  const refreshCustomFields = debounce(async () => {
    await Promise.allSettled([customFieldsStore.fetchDefinitions()])
  })

  // settings.updated carries the changed area in payload.entity; reload just
  // that part. Admin-only areas are skipped for other roles (their GET is 403).
  const fetchIntegrations = () => settingsStore.fetchIntegrations()
  // The finance totals are converted to the company's currency with the saved exchange rates.
  const refreshFinanceTotals = () => authStore.canSeeFinances
    ? Promise.allSettled([financeStore.fetchSummary(), financeStore.fetchJobInsights()])
    : null
  const SETTINGS_REFRESHERS = {
    location_types: [() => settingsStore.fetchLocationTypes()],
    category_prefill: [() => settingsStore.fetchCategoryPrefillPaths()],
    product_defaults: [() => settingsStore.fetchProductDefaults()],
    company_profile: [() => settingsStore.fetchCompanyProfile(), refreshFinanceTotals],
    fx_rates: [refreshFinanceTotals],
    // The rules are only loaded where an admin has opened Settings > Modules.
    modules: [() => modulesStore.fetch(), () => (modulesStore.rules && authStore.isAdmin ? modulesStore.fetchRules() : null)],
    first_start: [() => firstStartStore.fetch()],
    label_template: [() => settingsStore.fetchLabelTemplates()],
    integrations: [fetchIntegrations],
    partner: [fetchIntegrations],
    twenty: [() => settingsStore.fetchTwentyConfig(), fetchIntegrations],
    auth_sso: [() => settingsStore.fetchAuthSsoSettings()],
    smtp: [() => settingsStore.fetchSmtpSettings()],
  }
  const ADMIN_ONLY_SETTINGS = new Set(['twenty', 'auth_sso', 'smtp', 'first_start'])
  const pendingSettings = new Set()
  const flushSettings = debounce(async () => {
    const entities = [...pendingSettings]
    pendingSettings.clear()
    const calls = entities
      .filter(entity => !ADMIN_ONLY_SETTINGS.has(entity) || authStore.canManageSettings)
      .flatMap(entity => SETTINGS_REFRESHERS[entity] || [])
    await Promise.allSettled([...new Set(calls)].map(call => call()))
  })
  const refreshSettings = (entity) => {
    if (!entity || !SETTINGS_REFRESHERS[entity]) return
    pendingSettings.add(entity)
    flushSettings()
  }

  const refreshInventory = debounce(async () => {
    await Promise.allSettled([
      inventoryStore.fetchAll(),
      inventoryStore.fetchAuditLogs(80),
      // Defect reports and comments emit inventory.updated too (#954).
      inventoryStore.fetchDefectReports(),
    ])
  })

  const refreshJobs = debounce(async () => {
    await Promise.allSettled([jobsStore.fetchAll()])
  })

  // Scans are by far the most frequent events. Instead of reloading every
  // product, device, job and requirement on every open screen, refresh only
  // the scanned devices and the scanned job's requirements.
  const SCAN_DEVICE_ACTIONS = new Set(['job_out', 'job_in', 'job_prepack', 'move', 'assign_component'])
  const pendingScanDevices = new Set()
  const refreshScannedDevices = debounce(async () => {
    const ids = [...pendingScanDevices]
    pendingScanDevices.clear()
    await Promise.allSettled([
      ids.length ? inventoryStore.refreshDevicesAndProducts(ids) : null,
      inventoryStore.fetchNewAuditLogs(80),
      // A scan page showing a job's checked-out devices keeps that list current.
      inventoryStore.refreshCheckedOutDevices(),
    ])
  })
  const pendingRequirementJobs = new Set()
  const refreshScannedJobs = debounce(async () => {
    const ids = [...pendingRequirementJobs]
    pendingRequirementJobs.clear()
    await Promise.allSettled(ids.map(id => jobsStore.fetchRequirementsForJob(id)))
  })

  // Other single-record changes: refresh just those records. Events without
  // an id (bulk edits, imports) still reload everything.
  const pendingDevices = new Set()
  const pendingProducts = new Set()
  const pendingLists = new Set()
  const LIST_REFRESHERS = {
    zones: () => inventoryStore.fetchZones(),
    sites: () => sitesStore.fetchAll(),
    categories: () => inventoryStore.fetchCategories(),
    // Only once something on this client drew or edited a model.
    models: () => (productModelsStore.loaded ? productModelsStore.fetchAll() : null),
    maintenance: () => inventoryStore.refreshMaintenanceLists(),
    defects: () => inventoryStore.fetchDefectReports(),
  }
  const refreshChangedInventory = debounce(async () => {
    const deviceIds = [...pendingDevices]
    const productIds = [...pendingProducts]
    const lists = [...pendingLists]
    pendingDevices.clear()
    pendingProducts.clear()
    pendingLists.clear()
    await Promise.allSettled([
      deviceIds.length ? inventoryStore.refreshDevicesAndProducts(deviceIds) : null,
      productIds.length ? inventoryStore.refreshProductsByIds(productIds) : null,
      ...lists.map(name => LIST_REFRESHERS[name]()),
      inventoryStore.fetchNewAuditLogs(80),
    ])
  })

  const SINGLE_RECORD_ACTIONS = new Set(['create', 'update', 'delete', 'sync', 'complete', 'move', 'layout_update', 'upsert'])

  // Returns false when the event has to fall back to a full reload.
  // `availability` is true when the change can affect what is free to pack,
  // which is what case suggestions depend on.
  function planInventoryRefresh(payload) {
    const entity = payload?.entity
    const action = payload?.action
    const id = Number(payload?.id || 0)
    const single = SINGLE_RECORD_ACTIONS.has(action)
    const deviceId = Number(payload?.device_id || 0)
    const productId = Number(payload?.product_id || 0)
    if (entity === 'device' && single && id) return { devices: [id], availability: true }
    if (entity === 'device_component' && deviceId) return { devices: [deviceId], availability: true }
    if (entity === 'product' && single && id) return { products: [id], availability: true }
    // Bulk (counted) stock changed: refresh that product's on-hand and out counts.
    if (entity === 'stock_level' && id) return { products: [id], availability: true }
    if ((entity === 'product_component' || entity === 'product_accessory') && productId) return { products: [productId], availability: true }
    if (entity === 'defect_report' && single) return { lists: ['defects'], devices: deviceId ? [deviceId] : [], availability: Boolean(deviceId) }
    if (entity === 'defect_comment') return { lists: ['defects'] }
    if (entity === 'maintenance' && single && deviceId) return { lists: ['maintenance'], devices: [deviceId], availability: true }
    if (entity === 'maintenance' && /schedule/.test(String(action || ''))) return { lists: ['maintenance'] }
    if (entity === 'maintenance_comment') return { lists: ['maintenance'] }
    if (entity === 'zone' && !/delete/.test(String(action || ''))) return { lists: ['zones'] }
    // A site changes who the zones belong to. A transfer moves stock between sites and has
    // no branch of its own yet: it falls back to the full reload below.
    if (entity === 'site') return { lists: ['sites', 'zones'], availability: true }
    if (entity === 'product_model') return { lists: ['models'] }
    // New suggested categories come with a 3D model.
    if (entity === 'category' && action === 'prefill') return { lists: ['categories', 'models'] }
    if (entity === 'category' && single) return { lists: ['categories'] }
    return false
  }

  function onInventoryEvent(topic, payload) {
    if (topic === 'inventory.scan') {
      // A failed scan or a lookup changes nothing.
      if (!payload?.success || payload?.action === 'lookup') return
      // At the venue nothing leaves or comes back.
      if (payload.action === 'job_load_home') return
      const ids = [...(payload.device_ids || []), payload.device_id].map(Number).filter(id => id > 0)
      // A bulk-product scan has no devices; its stock_level event refreshes the product.
      if (!ids.length && SCAN_DEVICE_ACTIONS.has(payload.action) && payload.product_id) return
      if (SCAN_DEVICE_ACTIONS.has(payload.action) && ids.length) {
        ids.forEach(id => pendingScanDevices.add(id))
        refreshScannedDevices()
        // A case going out or in, or a device moving into a case, changes
        // which cases other jobs can be offered; a single device only
        // changes the scanned job's suggestions.
        if (ids.length > 1 || payload.action === 'move' || payload.action === 'assign_component') {
          refreshCaseSuggestions()
        } else if (payload.job_id) {
          pendingSuggestionJobs.add(Number(payload.job_id))
          refreshScannedJobSuggestions()
        }
        refreshWarehouseDashboard()
        return
      }
    }
    // A transfer changes its own list and, through the stock it moves, devices and bulk levels:
    // refresh the list here and let the full reload below bring the stock up to date.
    if (topic === 'inventory.updated' && payload?.entity === 'transfer') void transfersStore.refreshAll().catch(() => {})
    const plan = topic === 'inventory.updated' ? planInventoryRefresh(payload) : false
    if (plan) {
      ;(plan.devices || []).forEach(id => pendingDevices.add(id))
      ;(plan.products || []).forEach(id => pendingProducts.add(id))
      ;(plan.lists || []).forEach(name => pendingLists.add(name))
      refreshChangedInventory()
      if (plan.availability) {
        refreshCaseSuggestions()
        refreshWarehouseDashboard()
      }
      return
    }
    refreshInventory()
    refreshCaseSuggestions()
    refreshWarehouseDashboard()
  }

  const pendingJobs = new Set()
  const refreshChangedJobs = debounce(async () => {
    const ids = [...pendingJobs]
    pendingJobs.clear()
    await Promise.allSettled(ids.map(id => jobsStore.refreshJob(id)))
  })

  const refreshBackups = debounce(() => backupsStore.refreshLoaded())

  function onBackupsEvent(payload) {
    // A restore closes the app for everyone, and afterwards everyone has to sign in again.
    if (payload?.entity === 'restore') void checkRestore()
    refreshBackups()
  }

  function onJobsEvent(payload) {
    // Scans only change one job's picked counts.
    if (payload?.entity === 'job_requirement' && ['scan_out', 'scan_in'].includes(payload?.action) && payload?.id) {
      pendingRequirementJobs.add(Number(payload.id))
      refreshScannedJobs()
      refreshWarehouseDashboard()
      return
    }
    const entity = payload?.entity
    const jobId = Number(payload?.job_id || 0)
    // What is in which case or vehicle. The job itself only changes when something goes out or comes back.
    if ((entity === 'job_case' || entity === 'job_vehicle') && payload?.id) {
      if (['load', 'unload'].includes(payload?.action)) {
        pendingRequirementJobs.add(Number(payload.id))
        refreshScannedJobs()
      }
      refreshWarehouseDashboard()
      return
    }
    // A job's own fields changed, or it was created or deleted.
    if (entity === 'job' && ['create', 'update', 'delete'].includes(payload?.action) && payload?.id) {
      pendingJobs.add(Number(payload.id))
      refreshChangedJobs()
      refreshCaseSuggestions()
      refreshWarehouseDashboard()
      return
    }
    // A requirement (or the subrentals behind it) changed on one job.
    if ((entity === 'requirement' || entity === 'subrental_request') && jobId) {
      pendingRequirementJobs.add(jobId)
      refreshScannedJobs()
      refreshCaseSuggestions()
      refreshWarehouseDashboard()
      return
    }
    refreshJobs()
    refreshCaseSuggestions()
    refreshWarehouseDashboard()
  }

  const refreshActivity = debounce(async () => {
    // Only screens that have the activity log open reload it.
    await Promise.allSettled([activityStore.refreshLoaded()])
  })

  const refreshQuotes = debounce(async () => {
    await Promise.allSettled([quotesStore.fetchSettings()])
  })

  const refreshCompanies = debounce(async () => {
    await Promise.allSettled([companiesStore.fetchAll()])
  })

  const refreshVenues = debounce(async () => {
    await Promise.allSettled([venuesStore.fetchAll()])
  })

  const refreshReports = debounce(async () => {
    await Promise.allSettled([
      reportsStore.fetchLetterheads(),
      reportsStore.fetchTemplates(),
      reportsStore.fetchReportLogs(),
    ])
  })

  subscribeRealtime((event) => {
    const topic = String(event?.topic || '')
    if (!topic) return
    // Paired displays run without a user session; they manage their own data.
    if (window.location.pathname.startsWith('/display')) return

    if (topic.startsWith('inventory.')) onInventoryEvent(topic, event?.payload)
    if (topic.startsWith('inventory.')) refreshPickLists()
    if (topic === 'inventory.updated') refreshPrepacked()
    if (topic.startsWith('jobs.')) onJobsEvent(event?.payload)
    if (topic.startsWith('warehouse.') || topic.startsWith('packing.')) refreshWarehouse()
    const caseJobId = Number(topic === 'packing.updated' ? event?.payload?.job_id : event?.payload?.id)
    if (caseJobId && (topic === 'packing.updated' || topic.startsWith('jobs.'))) {
      pendingCaseJobs.add(caseJobId)
      refreshCases()
    }
    if (topic === 'packing.updated') packingStore.onPackingUpdated(event?.payload)
    // After a reconnect, replay queued offline scans and re-read what may have
    // changed while the socket was down (events sent then were missed; the
    // server drops sockets that are too slow to keep up).
    // A live socket proves the server is reachable: lift a stale "offline"
    // verdict and send what was saved meanwhile, on the first connect too.
    if (topic === 'realtime.connected') {
      setBackendReachable(true)
      void flushQueue()
      void productModelsStore.onConnected(Boolean(event?.payload?.reconnected))
      // Scans flushed now emit packing.updated, which refreshes the lists again.
      void packingStore.reconnectPickLists()
      void prepackingStore.refreshFollowed()
      void prepackingStore.refreshToUnpack()
    }
    if (topic === 'realtime.connected' && event?.payload?.reconnected) {
      refreshInventory()
      refreshJobs()
      refreshCaseSuggestions()
      refreshWarehouse()
      refreshSettings('modules')
    }
    if (topic.startsWith('companies.')) refreshCompanies()
    if (topic.startsWith('venues.')) refreshVenues()
    if (topic.startsWith('crew.')) refreshCrew()
    if (topic.startsWith('purchasing.')) refreshPurchasing()
    if (topic.startsWith('route_planner.')) { refreshRoutePlanner(); refreshTransport() }
    if (topic.startsWith('warehouse_leds.')) refreshWarehouseLeds()
    if (topic.startsWith('notifications.')) refreshNotifications()
    if (topic.startsWith('finance.')) refreshFinance()
    if (topic.startsWith('auth.')) refreshAuth()
    if (topic.startsWith('reports.')) refreshReports()
    if (topic.startsWith('quotes.')) refreshQuotes()
    if (topic.startsWith('calendar_feeds.')) refreshCalendarFeeds()
    if (topic.startsWith('storage.')) refreshStorage()
    if (topic.startsWith('history.')) autoSaveStore.applyRemoteRevision(event?.payload)
    if (topic.startsWith('cases.')) { refreshCaseSuggestions(); refreshWarehouse() }
    if (topic.startsWith('backups.')) onBackupsEvent(event?.payload)
    if (topic.startsWith('settings.')) refreshSettings(event?.payload?.entity)
    if (topic.startsWith('persons.')) refreshPersons()
    if (topic.startsWith('projects.')) refreshProjects()
    if (topic.startsWith('displays.')) refreshDisplays()
    if (topic.startsWith('custom_fields.')) refreshCustomFields()
    if (
      topic.startsWith('inventory.')
      || topic.startsWith('jobs.')
      || topic.startsWith('stocktakes.')
    ) {
      refreshWarehouseReports()
    }
    if (topic.startsWith('stocktakes.')) {
      const stocktakeId = Number(event?.payload?.id || 0)
      if (stocktakeId) pendingStocktakes.add(stocktakeId)
      refreshStocktakes()
    }
    if (
      topic.startsWith('activity.')
      || topic.startsWith('inventory.')
      || topic.startsWith('jobs.')
      || topic.startsWith('companies.')
      || topic.startsWith('venues.')
    ) {
      refreshActivity()
    }
  })
}

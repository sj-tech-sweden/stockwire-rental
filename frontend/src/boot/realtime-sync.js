import { useActivityStore } from '../stores/activity'
import { useCompaniesStore } from '../stores/companies'
import { useCrewStore } from '../stores/crew'
import { useInventoryStore } from '../stores/inventory'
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
import { useProjectsStore } from '../stores/projects'
import { useDisplaysStore } from '../stores/displays'
import { useCustomFieldsStore } from '../stores/customFields'
import { startRealtime, subscribeRealtime, subscribeRoom } from '../services/realtime/client'
import { flushQueue } from './orbit-sync'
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
  const jobsStore = useJobsStore(store)
  const companiesStore = useCompaniesStore(store)
  const venuesStore = useVenuesStore(store)
  const crewStore = useCrewStore(store)
  const purchasingStore = usePurchasingStore(store)
  const routePlannerStore = useRoutePlannerStore(store)
  const warehouseLedsStore = useWarehouseLedsStore(store)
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
  const displaysStore = useDisplaysStore(store)
  const customFieldsStore = useCustomFieldsStore(store)

  const refreshCaseSuggestions = debounce(async () => {
    await caseSuggestionsStore.refreshAll()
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
      usersStore.fetchUsers(),
      usersStore.listRoles(),
      usersStore.listApiKeys(),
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
    await Promise.allSettled([customFieldsStore.fetchDefinitions(customFieldsStore.definitionsEntityType)])
  })

  // settings.updated carries the changed area in payload.entity; reload just
  // that part. Admin-only areas are skipped for other roles (their GET is 403).
  const fetchIntegrations = () => settingsStore.fetchIntegrations()
  const SETTINGS_REFRESHERS = {
    location_types: [() => settingsStore.fetchLocationTypes()],
    category_prefill: [() => settingsStore.fetchCategoryPrefillPaths()],
    product_defaults: [() => settingsStore.fetchProductDefaults()],
    company_profile: [() => settingsStore.fetchCompanyProfile()],
    label_template: [() => settingsStore.fetchLabelTemplates()],
    integrations: [fetchIntegrations],
    partner: [fetchIntegrations],
    twenty: [() => settingsStore.fetchTwentyConfig(), fetchIntegrations],
    auth_sso: [() => settingsStore.fetchAuthSsoSettings()],
    smtp: [() => settingsStore.fetchSmtpSettings()],
  }
  const ADMIN_ONLY_SETTINGS = new Set(['twenty', 'auth_sso', 'smtp'])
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

  const refreshActivity = debounce(async () => {
    await Promise.allSettled([activityStore.fetchLogs(120)])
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

    if (topic.startsWith('inventory.')) { refreshInventory(); refreshCaseSuggestions(); refreshWarehouse() }
    if (topic.startsWith('jobs.')) { refreshJobs(); refreshCaseSuggestions(); refreshWarehouse() }
    if (topic.startsWith('warehouse.') || topic.startsWith('packing.')) refreshWarehouse()
    // After a reconnect, replay queued offline scans and re-read the dashboard snapshot.
    if (topic === 'realtime.connected' && event?.payload?.reconnected) {
      void flushQueue()
      refreshWarehouse()
    }
    if (topic.startsWith('companies.')) refreshCompanies()
    if (topic.startsWith('venues.')) refreshVenues()
    if (topic.startsWith('crew.')) refreshCrew()
    if (topic.startsWith('purchasing.')) refreshPurchasing()
    if (topic.startsWith('route_planner.')) refreshRoutePlanner()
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
    if (topic.startsWith('settings.')) refreshSettings(event?.payload?.entity)
    if (topic.startsWith('persons.')) refreshPersons()
    if (topic.startsWith('projects.')) refreshProjects()
    if (topic.startsWith('displays.')) refreshDisplays()
    if (topic.startsWith('custom_fields.')) refreshCustomFields()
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

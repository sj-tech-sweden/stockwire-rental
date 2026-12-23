<template>
  <q-page class="q-pa-md ec-page">
    <div class="row items-center q-mb-md q-col-gutter-sm">
      <div class="col-12 col-md">
        <div class="ec-page-title">{{ t('warehouse.title') }}</div>
        <div class="text-caption text-grey-7">{{ t('warehouse.subtitle', { date: todayLabel }) }}</div>
      </div>
      <div class="col-auto row items-center q-gutter-sm">
        <q-badge
          :color="onlineStatus ? 'positive' : 'warning'"
          :label="onlineStatus ? t('warehouse.online') : t('warehouse.offlineCached')"
        />
        <q-badge v-if="pendingCount > 0" color="info" :label="t('warehouse.pendingSync', { count: pendingCount })" />
        <q-btn flat color="primary" icon="dashboard_customize" :label="t('warehouse.presets.button')" @click="openPresets" />
        <q-btn flat color="primary" icon="tune" :label="t('warehouse.customize')" @click="layoutOpen = true" />
        <q-btn color="primary" icon="refresh" :label="t('warehouse.refresh')" unelevated :loading="store.loading" @click="refreshAll" />
      </div>
    </div>

    <FirstStartCard />

    <q-card class="ec-card q-pa-sm q-mb-md">
      <div class="row q-col-gutter-sm items-center">
        <div class="col-12 col-md-4">
          <q-input
            :model-value="search"
            dense
            outlined
            clearable
            :label="t('warehouse.filters.search')"
            :placeholder="t('warehouse.filters.searchHint')"
            @update:model-value="onSearchInput"
          />
        </div>
        <div class="col-12 col-md-3">
          <q-select
            :model-value="statuses"
            :options="statusOptions"
            :label="t('warehouse.filters.statuses')"
            multiple
            dense
            outlined
            emit-value
            map-options
            clearable
            :hint="t('warehouse.filters.statusesHint')"
            @update:model-value="onStatusesInput"
          />
        </div>
        <div class="col-12 col-md-3">
          <q-select
            :model-value="activeFilterId"
            :options="filterOptions"
            :label="t('warehouse.filters.saved')"
            dense
            outlined
            emit-value
            map-options
            clearable
            @update:model-value="selectSavedFilter"
          />
        </div>
        <div class="col-12 col-md-2 row q-gutter-xs no-wrap">
          <q-btn flat dense color="primary" icon="bookmark_add" :label="t('warehouse.filters.save')" @click="openSaveFilter" />
          <q-btn
            v-if="activeFilterId"
            flat
            dense
            color="negative"
            icon="delete"
            :aria-label="t('warehouse.filters.delete')"
            @click="deleteActiveFilter"
          />
        </div>
      </div>
    </q-card>

    <div class="row q-col-gutter-md">
      <div v-for="item in visibleWidgets" :key="item.id" :class="SPAN_CLASSES[item.span] || SPAN_CLASSES.compact">
        <component :is="WIDGETS[item.id]" v-bind="widgetProps(item.id)" />
      </div>
    </div>

    <q-inner-loading :showing="store.loading && !store.dashboard" />

    <WarehouseLayoutDialog
      v-model="layoutOpen"
      :layout="layout"
      @save="saveLayout"
    />

    <q-dialog v-model="presetsOpen">
      <q-card class="ec-card" style="min-width: 360px; max-width: 620px; width: 100%">
        <q-card-section class="row items-center">
          <div class="text-h6 col">{{ t('warehouse.presets.title') }}</div>
          <q-btn flat dense round icon="close" :aria-label="t('app.actions.close')" @click="presetsOpen = false" />
        </q-card-section>
        <q-card-section class="q-gutter-md">
          <div class="text-caption text-grey-7">{{ t('warehouse.presets.applyHint') }}</div>
          <div class="row q-col-gutter-sm items-center">
            <div class="col">
              <q-select
                v-model="presetChoice"
                :options="presetChoices"
                :label="t('warehouse.presets.choose')"
                dense
                outlined
                emit-value
                map-options
              />
            </div>
            <div class="col-auto">
              <q-btn unelevated color="primary" :label="t('warehouse.presets.apply')" :disable="!presetChoice" :loading="applyingPreset" @click="applyPreset" />
            </div>
          </div>
          <q-separator />
          <div class="text-caption text-grey-7">{{ t('warehouse.presets.saveHint') }}</div>
          <div class="row q-col-gutter-sm items-center">
            <div class="col">
              <q-input v-model="newPresetName" dense outlined :label="t('warehouse.presets.name')" @keyup.enter="saveCurrentAsPreset" />
            </div>
            <div class="col-auto">
              <q-btn flat color="primary" :label="t('warehouse.presets.saveAsPreset')" :disable="!newPresetName.trim()" :loading="savingPreset" @click="saveCurrentAsPreset" />
            </div>
          </div>
          <q-separator />
          <PresetManager />
        </q-card-section>
      </q-card>
    </q-dialog>

    <q-dialog v-model="saveFilterOpen">
      <q-card class="ec-card" style="min-width: 320px">
        <q-card-section class="text-h6">{{ t('warehouse.filters.saveTitle') }}</q-card-section>
        <q-card-section>
          <q-input v-model="newFilterName" dense outlined autofocus :label="t('warehouse.filters.name')" @keyup.enter="confirmSaveFilter" />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('warehouse.layout.cancel')" @click="saveFilterOpen = false" />
          <q-btn unelevated color="primary" :label="t('warehouse.filters.save')" :disable="!newFilterName.trim()" @click="confirmSaveFilter" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import FirstStartCard from '../components/FirstStartCard.vue'
import CaseAlertsWidget from '../components/warehouse/CaseAlertsWidget.vue'
import CrewAvailabilityWidget from '../components/warehouse/CrewAvailabilityWidget.vue'
import InventoryCountsWidget from '../components/warehouse/InventoryCountsWidget.vue'
import JobsOverviewWidget from '../components/warehouse/JobsOverviewWidget.vue'
import LedSnapshotWidget from '../components/warehouse/LedSnapshotWidget.vue'
import LiveActivityWidget from '../components/warehouse/LiveActivityWidget.vue'
import LowAvailabilityWidget from '../components/warehouse/LowAvailabilityWidget.vue'
import OfflineQueueWidget from '../components/warehouse/OfflineQueueWidget.vue'
import PackingTodayWidget from '../components/warehouse/PackingTodayWidget.vue'
import ReturnsDueWidget from '../components/warehouse/ReturnsDueWidget.vue'
import ShortagesWidget from '../components/warehouse/ShortagesWidget.vue'
import SystemHealthWidget from '../components/warehouse/SystemHealthWidget.vue'
import ThisWeekWidget from '../components/warehouse/ThisWeekWidget.vue'
import IdleStockWidget from '../components/warehouse/IdleStockWidget.vue'
import ShrinkageWidget from '../components/warehouse/ShrinkageWidget.vue'
import UtilisationWidget from '../components/warehouse/UtilisationWidget.vue'
import PresetManager from '../components/warehouse/PresetManager.vue'
import WarehouseLayoutDialog from '../components/warehouse/WarehouseLayoutDialog.vue'
import { api } from '../boot/axios'
import { isOnline, listQueuedMutations } from '../services/offline/orbitSync'
import { useCrewStore } from '../stores/crew'
import { useDashboardPresetsStore } from '../stores/dashboardPresets'
import { useInventoryStore } from '../stores/inventory'
import { useJobsStore } from '../stores/jobs'
import { useModulesStore } from '../stores/modules'
import { useWarehouseLedsStore } from '../stores/warehouseLeds'
import { moduleForWidget } from '../utils/modules'
import { useWarehouseStore } from '../stores/warehouse'
import { useWarehouseReportsStore } from '../stores/warehouseReports'
import {
  inventoryCounts,
  jobCounts,
  ledHighlights,
  lowAvailabilityProducts,
  onlineControllerCount,
} from '../utils/warehouse-legacy'
import {
  DASHBOARD_STATUS_OPTIONS,
  DEFAULT_LAYOUT,
  formatDay,
  layoutFromPreset,
  newFilterId,
  presetFromLayout,
  REPORT_WIDGET_IDS,
  SPAN_CLASSES,
  toYmd,
  visibleLayout,
  WIDGET_IDS,
} from '../utils/warehouse-dashboard'

const WIDGETS = {
  packing_today: PackingTodayWidget,
  this_week: ThisWeekWidget,
  case_alerts: CaseAlertsWidget,
  returns_due: ReturnsDueWidget,
  shortages: ShortagesWidget,
  live_activity: LiveActivityWidget,
  system_health: SystemHealthWidget,
  inventory_counts: InventoryCountsWidget,
  jobs_overview: JobsOverviewWidget,
  low_availability: LowAvailabilityWidget,
  led_snapshot: LedSnapshotWidget,
  crew_availability: CrewAvailabilityWidget,
  offline_queue: OfflineQueueWidget,
  utilisation: UtilisationWidget,
  idle_stock: IdleStockWidget,
  shrinkage: ShrinkageWidget,
}

const SEARCH_DEBOUNCE_MS = 350

const { t } = useI18n()
const $q = useQuasar()
const store = useWarehouseStore()
const inventory = useInventoryStore()
const jobsStore = useJobsStore()
const crewStore = useCrewStore()
const ledsStore = useWarehouseLedsStore()
const modulesStore = useModulesStore()
const reportsStore = useWarehouseReportsStore()
const backendStatus = ref('unknown')

const search = ref('')
const statuses = ref([])
const activeFilterId = ref(null)
const layoutOpen = ref(false)
const saveFilterOpen = ref(false)
const newFilterName = ref('')
const onlineStatus = ref(true)
const presetsStore = useDashboardPresetsStore()
const presetsOpen = ref(false)
const presetChoice = ref(null)
const applyingPreset = ref(false)
const newPresetName = ref('')
const savingPreset = ref(false)
const pendingCount = ref(0)

let reloadTimer = null

const layout = computed(() => store.preferences?.layout ?? DEFAULT_LAYOUT)
const visibleWidgets = computed(() => visibleLayout(layout.value).filter(item => modulesStore.isOn(moduleForWidget(item.id))))
const savedFilters = computed(() => store.preferences?.saved_filters ?? [])
const filterOptions = computed(() => savedFilters.value.map(item => ({ label: item.name, value: item.id })))
const statusOptions = computed(() => DASHBOARD_STATUS_OPTIONS.map(value => ({
  value,
  label: t(`warehouse.statuses.${value}`),
})))
const todayLabel = computed(() => formatDay(toYmd(new Date())))

const legacy = computed(() => {
  const devices = inventory.devices || []
  const products = inventory.products || []
  const checkedOutDevices = inventory.checkedOutDevices || []
  const activeCrew = (crewStore.members || []).filter(member => member.is_active !== false)
  return {
    counts: inventoryCounts({ devices, products, checkedOutDevices }),
    jobs: jobCounts(jobsStore.jobs || []),
    lowAvailability: lowAvailabilityProducts({ devices, products }),
    highlights: ledHighlights(ledsStore.statuses || []),
    onlineControllers: onlineControllerCount(ledsStore.statuses || []),
    activeCrew,
  }
})

const data = computed(() => store.dashboard || {})

function widgetProps(id) {
  const value = data.value
  switch (id) {
    case 'packing_today': return { jobs: value.packing_today || [] }
    case 'this_week': return { jobs: value.this_week || [] }
    case 'case_alerts': return { alerts: value.case_alerts || [] }
    case 'returns_due': return { jobs: value.returns_due || [] }
    case 'shortages': return { items: value.shortages || [] }
    case 'live_activity': return { items: value.live_activity || [] }
    case 'system_health': return { status: backendStatus.value }
    case 'inventory_counts': return { counts: legacy.value.counts }
    case 'jobs_overview': return { counts: legacy.value.jobs }
    case 'low_availability': return { items: legacy.value.lowAvailability }
    case 'led_snapshot': return { highlights: legacy.value.highlights, onlineControllers: legacy.value.onlineControllers }
    case 'crew_availability': return { members: legacy.value.activeCrew.slice(0, 5), total: legacy.value.activeCrew.length }
    case 'offline_queue': return { online: onlineStatus.value, pendingCount: pendingCount.value }
    case 'utilisation': return { data: reportsStore.summary?.utilisation || null }
    case 'idle_stock': return { data: reportsStore.summary?.idle || null }
    case 'shrinkage': return { data: reportsStore.summary?.shrinkage || null }
    default: return {}
  }
}

async function loadBackendStatus() {
  try {
    const response = await api.get('/api/v1/health/live')
    backendStatus.value = response.data.status || 'ok'
  } catch {
    backendStatus.value = t('home.unreachable')
  }
}

async function loadLegacyData() {
  await Promise.allSettled([
    loadBackendStatus(),
    inventory.fetchAll(),
    jobsStore.fetchAll(),
    inventory.fetchCheckedOutDevices(),
    modulesStore.isOn('crew') ? crewStore.fetchMembers() : null,
    modulesStore.isOn('leds') ? ledsStore.fetchStatuses() : null,
  ])
}

async function reload() {
  try {
    await store.fetchDashboard({
      today: toYmd(new Date()),
      search: search.value.trim(),
      statuses: statuses.value,
    })
  } catch (error) {
    console.error('Failed to load warehouse dashboard:', error)
  } finally {
    await refreshPending()
  }
}

// The report widgets read the whole movements ledger: load them only when shown.
const showsReportWidgets = computed(() => visibleWidgets.value.some(item => REPORT_WIDGET_IDS.includes(item.id)))

async function loadReportSummary() {
  if (!showsReportWidgets.value) return
  try {
    await reportsStore.fetchSummary()
  } catch (error) {
    console.error('Failed to load warehouse report summary:', error)
  }
}

watch(showsReportWidgets, (shown) => {
  if (shown && !reportsStore.summary) loadReportSummary()
})

// A module turned on while this page is open brings its widget back; load what it shows.
watch(() => modulesStore.isOn('crew'), (on) => {
  if (on) crewStore.fetchMembers().catch(() => {})
})
watch(() => modulesStore.isOn('leds'), (on) => {
  if (on) ledsStore.fetchStatuses().catch(() => {})
})

async function refreshAll() {
  await Promise.allSettled([reload(), loadLegacyData(), loadReportSummary()])
}

function scheduleReload() {
  if (reloadTimer) clearTimeout(reloadTimer)
  reloadTimer = setTimeout(() => {
    reloadTimer = null
    reload()
  }, SEARCH_DEBOUNCE_MS)
}

function onSearchInput(value) {
  search.value = value || ''
  activeFilterId.value = null
}

function onStatusesInput(value) {
  statuses.value = value || []
  activeFilterId.value = null
}

watch([search, statuses], scheduleReload)

function applyFilter(filter) {
  search.value = filter?.search || ''
  statuses.value = [...(filter?.statuses || [])]
}

function selectSavedFilter(id) {
  activeFilterId.value = id || null
  const filter = savedFilters.value.find(item => item.id === id)
  if (filter) applyFilter(filter)
  persistPreferences({ active_filter_id: activeFilterId.value })
}

async function persistPreferences(patch = {}) {
  const current = store.preferences || { layout: DEFAULT_LAYOUT, saved_filters: [], active_filter_id: null }
  await store.savePreferences({
    layout: patch.layout ?? current.layout,
    saved_filters: patch.saved_filters ?? current.saved_filters,
    active_filter_id: 'active_filter_id' in patch ? patch.active_filter_id : current.active_filter_id,
  })
}

const presetChoices = computed(() => presetsStore.presets.map(preset => ({ label: preset.name, value: preset.id })))

async function openPresets() {
  presetsOpen.value = true
  await presetsStore.fetchPresets()
}

async function applyPreset() {
  const preset = presetsStore.presets.find(item => item.id === presetChoice.value)
  if (!preset) return
  applyingPreset.value = true
  try {
    await persistPreferences({ layout: layoutFromPreset(preset.layout, WIDGET_IDS) })
    $q.notify({ type: 'positive', message: t('warehouse.presets.applied', { name: preset.name }), position: 'top' })
  } finally {
    applyingPreset.value = false
  }
}

async function saveCurrentAsPreset() {
  const name = newPresetName.value.trim()
  if (!name) return
  savingPreset.value = true
  try {
    await presetsStore.createPreset({ name, layout: presetFromLayout(layout.value) })
    newPresetName.value = ''
    $q.notify({ type: 'positive', message: t('warehouse.presets.saved'), position: 'top' })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || error.message, position: 'top' })
  } finally {
    savingPreset.value = false
  }
}

async function saveLayout(next) {
  await persistPreferences({ layout: next })
}

function openSaveFilter() {
  newFilterName.value = ''
  saveFilterOpen.value = true
}

async function confirmSaveFilter() {
  const name = newFilterName.value.trim()
  if (!name) return
  const filter = {
    id: newFilterId(),
    name,
    search: search.value.trim(),
    statuses: [...statuses.value],
  }
  await persistPreferences({
    saved_filters: [...savedFilters.value, filter],
    active_filter_id: filter.id,
  })
  activeFilterId.value = filter.id
  saveFilterOpen.value = false
}

async function deleteActiveFilter() {
  const id = activeFilterId.value
  if (!id) return
  await persistPreferences({
    saved_filters: savedFilters.value.filter(item => item.id !== id),
    active_filter_id: null,
  })
  activeFilterId.value = null
}

function handleConnectivity() {
  onlineStatus.value = isOnline()
}

async function refreshPending() {
  try {
    pendingCount.value = (await listQueuedMutations()).length
  } catch {
    pendingCount.value = 0
  }
}

onMounted(async () => {
  handleConnectivity()
  window.addEventListener('online', handleConnectivity)
  window.addEventListener('offline', handleConnectivity)
  await store.fetchPreferences()
  const activeId = store.preferences?.active_filter_id ?? null
  activeFilterId.value = activeId
  applyFilter(savedFilters.value.find(item => item.id === activeId))
  await refreshAll()
})

onBeforeUnmount(() => {
  if (reloadTimer) clearTimeout(reloadTimer)
  window.removeEventListener('online', handleConnectivity)
  window.removeEventListener('offline', handleConnectivity)
})
</script>

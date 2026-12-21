<template>
  <div class="warehouse-3d-tab" data-test="warehouse-3d-tab">
    <div class="row items-center q-col-gutter-sm q-mb-sm">
      <div v-if="sitesStore.multiSite" class="col-12 col-sm-4 col-md-3">
        <q-select
          v-model="siteId" :options="siteOptions" :label="t('sites.site')" outlined dense emit-value map-options
          data-test="site-select"
        />
      </div>
      <div class="col">
        <q-select
          :model-value="selectedZoneId" :options="zoneSelectOptions" :label="t('inventory.warehouse3d.findLocation')"
          outlined dense clearable use-input hide-selected fill-input emit-value map-options input-debounce="0"
          data-test="zone-select" @filter="filterZones" @update:model-value="selectZone"
        />
      </div>
    </div>

    <div v-if="path.length" class="row items-center q-gutter-xs q-mb-sm" data-test="breadcrumb">
      <q-chip v-for="part in path" :key="part.id" dense clickable icon="chevron_right" @click="selectZone(part.id)">{{ part.name }}</q-chip>
      <q-chip v-for="child in children" :key="child.id" dense outline clickable color="primary" @click="selectZone(child.id)">{{ child.name }}</q-chip>
    </div>

    <div class="row q-col-gutter-md">
      <div class="col-12 col-md-8">
        <div class="warehouse-3d-tab__view ec-card" data-test="view-area">
          <q-banner v-if="unsupported" class="bg-orange-1 text-orange-9" data-test="unsupported">
            <q-icon name="info" class="q-mr-sm" />{{ t('inventory.warehouse3d.unsupportedTab') }}
          </q-banner>
          <Warehouse3DView
            v-else
            :zones="store.zones" :devices="store.devices" :products="store.products"
            :highlight-zone-ids="highlightIds" :selected-device-ids="viewSelectedIds" :open-case-ids="openCaseIds"
            :site-id="activeSiteId"
            @pick="onPick" @unsupported="unsupported = true"
          />
        </div>
      </div>
      <div class="col-12 col-md-4">
        <div class="warehouse-3d-tab__panel">
        <q-tabs v-model="side" dense inline-label align="left" class="q-mb-sm">
          <q-tab name="devices" :label="t('inventory.warehouse3d.devicesTab', { count: rows.length })" data-test="tab-devices" />
          <q-tab name="check" data-test="tab-check">
            {{ t('inventory.warehouse3d.checkTab') }}
            <q-badge v-if="warningCount" color="orange" class="q-ml-xs">{{ warningCount }}</q-badge>
          </q-tab>
        </q-tabs>
        <div class="warehouse-3d-tab__side">
          <template v-if="side === 'devices'">
            <div v-if="selectedZoneId == null" class="text-caption text-grey-6" data-test="pick-hint">{{ t('inventory.warehouse3d.pickHint') }}</div>
            <div v-else-if="!rows.length" class="text-caption text-grey-6" data-test="no-devices">{{ t('inventory.warehouse3d.noDevices') }}</div>
            <template v-else>
              <div v-if="checkedIds.length" class="row items-center q-gutter-xs q-mb-sm q-pa-xs rounded-borders warehouse-3d-tab__bar" data-test="bulk-bar">
                <div class="col text-caption">{{ t('inventory.warehouse3d.selectedCount', { count: checkedIds.length }, checkedIds.length) }}</div>
                <q-btn v-if="auth.canEdit" dense unelevated no-caps color="primary" icon="drive_file_move" :label="t('inventory.warehouse3d.moveSelected')" data-test="bulk-move" @click="openMove" />
                <q-btn dense flat no-caps :label="t('inventory.warehouse3d.clearSelection')" data-test="bulk-clear" @click="checkedIds = []" />
              </div>
              <q-list dense separator>
                <template v-for="group in groups" :key="`zone-${group.zoneId}`">
                  <q-item-label v-if="showGroups" header class="row items-center q-py-xs warehouse-3d-tab__group" :data-test="`group-${group.zoneId}`">
                    <q-checkbox
                      v-if="auth.canEdit" dense :model-value="groupState(group)" toggle-indeterminate
                      :aria-label="t('inventory.warehouse3d.selectGroup', { zone: group.name || t('inventory.warehouse3d.thisLocation') })"
                      @update:model-value="toggleGroup(group)"
                    />
                    <span class="q-ml-xs cursor-pointer text-weight-medium" @click="selectZone(group.zoneId)">
                      {{ group.name || t('inventory.warehouse3d.thisLocation') }}
                    </span>
                    <span class="text-grey-6 q-ml-xs">({{ group.rows.length }})</span>
                  </q-item-label>
                  <q-item
                    v-for="row in group.rows" :key="row.id" clickable :active="selectedDeviceIds.includes(row.id)" active-class="warehouse-3d-tab__active"
                    :data-test="`device-${row.id}`" @click="selectDevice(row)"
                  >
                    <q-item-section v-if="auth.canEdit" side @click.stop>
                      <q-checkbox v-if="!row.inCaseId" dense :model-value="checkedIds.includes(row.id)" :data-test="`check-${row.id}`" @update:model-value="toggleChecked(row.id)" />
                    </q-item-section>
                    <q-item-section avatar><q-icon :name="row.isCase ? 'luggage' : 'memory'" size="xs" /></q-item-section>
                    <q-item-section>
                      <q-item-label>{{ row.label }}</q-item-label>
                      <q-item-label caption>
                        {{ row.product }}<template v-if="row.caseLabel"> · {{ t('inventory.warehouse3d.inCase', { case: row.caseLabel }) }}</template>
                        <template v-if="!showGroups && zoneNameOf(row)"> · {{ zoneNameOf(row) }}</template>
                      </q-item-label>
                    </q-item-section>
                  </q-item>
                </template>
              </q-list>
            </template>
          </template>
          <WarehouseDataCheck
            v-else :findings="scene.findings" :stats="scene.stats" :coverage="coverage"
            @open-zone="id => emit('open-zone', id)" @open-product="id => emit('open-product', id)"
          />
        </div>
        <DevicePositionEditor v-if="side === 'devices' && selectedDevice" :key="selectedDevice.id" :device="selectedDevice" class="warehouse-3d-tab__editor" />
        </div>
      </div>
    </div>

    <q-dialog v-model="moveOpen">
      <q-card class="ec-card" style="width: 440px; max-width: 95vw" data-test="move-dialog">
        <q-card-section class="text-h6">{{ t('inventory.warehouse3d.moveTitle', { count: checkedIds.length }, checkedIds.length) }}</q-card-section>
        <q-card-section class="q-pt-none">
          <q-select
            v-model="moveTarget" :options="moveOptions" :label="t('inventory.warehouse3d.moveTo')"
            outlined dense use-input hide-selected fill-input emit-value map-options input-debounce="0" autofocus
            data-test="move-target" @filter="filterZones"
          />
          <div class="text-caption text-grey-7 q-mt-sm">{{ t('inventory.warehouse3d.moveHint') }}</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat no-caps :label="t('app.actions.cancel')" @click="moveOpen = false" />
          <q-btn unelevated no-caps color="primary" :label="t('inventory.warehouse3d.moveSelected')" :disable="moveTarget == null" :loading="moving" data-test="move-confirm" @click="confirmMove" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { buildWarehouseScene, dimensionCoverage } from '../utils/warehouse-scene'
import { devicesIn, groupByZone, relativeZoneName, zonePath } from '../utils/warehouse-devices'
import { useAuthStore } from '../stores/auth'
import Warehouse3DView from './Warehouse3DView.vue'
import WarehouseDataCheck from './WarehouseDataCheck.vue'
import DevicePositionEditor from './DevicePositionEditor.vue'

const emit = defineEmits(['open-zone', 'open-product'])
const { t } = useI18n()
const store = useInventoryStore()
const sitesStore = useSitesStore()
const auth = useAuthStore()
const $q = useQuasar()

const side = ref('devices')
const unsupported = ref(false)
const siteId = ref(sitesStore.currentSiteId)
const selectedZoneId = ref(null)
const selectedDeviceIds = ref([])
const openCaseIds = ref([])
const zoneFilter = ref('')
const checkedIds = ref([])
const moveOpen = ref(false)
const moveTarget = ref(null)
const moving = ref(false)

const activeSiteId = computed(() => (sitesStore.multiSite ? siteId.value : null))
const siteOptions = computed(() => sitesStore.activeSites.map(site => ({ label: site.name, value: site.id })))

// The same scene the view builds, for the data check (cheap: it is memoised by the inputs).
const scene = computed(() => buildWarehouseScene({
  zones: store.zones, devices: store.devices, products: store.products,
  siteId: activeSiteId.value, defaultSiteId: sitesStore.defaultSite?.id ?? null,
}))
const coverage = computed(() => dimensionCoverage(store.devices, store.products))
const warningCount = computed(() => scene.value.findings.filter(f => f.severity === 'warning').length)

const siteZones = computed(() => store.zones.filter(z => activeSiteId.value == null || (z.effective_site_id ?? sitesStore.defaultSite?.id) === activeSiteId.value))
const zoneOptions = computed(() => {
  const needle = zoneFilter.value.trim().toLowerCase()
  return siteZones.value
    .map(z => ({ label: zonePath(store.zones, z.id).map(p => p.name).join(' / '), value: z.id }))
    .filter(o => !needle || o.label.toLowerCase().includes(needle))
    .slice(0, 50)
})
// The selection can come from a click in the view, so it must be an option even past the first 50.
const zoneSelectOptions = computed(() => {
  const id = selectedZoneId.value
  if (id == null || zoneOptions.value.some(o => o.value === id)) return zoneOptions.value
  return [{ label: zonePath(store.zones, id).map(p => p.name).join(' / '), value: id }, ...zoneOptions.value]
})
function filterZones(value, update) {
  update(() => { zoneFilter.value = value })
}

const highlightIds = computed(() => (selectedZoneId.value == null ? [] : [selectedZoneId.value]))
const path = computed(() => (selectedZoneId.value == null ? [] : zonePath(store.zones, selectedZoneId.value)))
const children = computed(() => (selectedZoneId.value == null ? [] : siteZones.value.filter(z => z.parent_id === selectedZoneId.value).slice(0, 12).map(z => ({ id: z.id, name: z.name || z.code }))))
const selectedDevice = computed(() => (selectedDeviceIds.value.length === 1 ? store.devices.find(d => d.id === selectedDeviceIds.value[0]) || null : null))
const rows = computed(() => devicesIn(store.zones, store.devices, store.products, selectedZoneId.value))

function selectZone(id) {
  selectedZoneId.value = id ?? null
  selectedDeviceIds.value = []
  checkedIds.value = []
  openCaseIds.value = []
}

const groups = computed(() => groupByZone(store.zones, rows.value, selectedZoneId.value))
// Group headers only when the list spans more than one location (a whole warehouse or a rack).
const showGroups = computed(() => groups.value.length > 1)
const viewSelectedIds = computed(() => [...new Set([...selectedDeviceIds.value, ...checkedIds.value])])
const zoneNameOf = row => (row.zoneId === selectedZoneId.value ? '' : relativeZoneName(store.zones, row.zoneId, selectedZoneId.value))

function toggleChecked(id) {
  checkedIds.value = checkedIds.value.includes(id) ? checkedIds.value.filter(x => x !== id) : [...checkedIds.value, id]
}
// A device in a case follows its case, so only the loose ones can be ticked.
const movable = group => group.rows.filter(row => !row.inCaseId).map(row => row.id)
function groupState(group) {
  const ids = movable(group)
  const n = ids.filter(id => checkedIds.value.includes(id)).length
  return n === 0 ? false : (n === ids.length ? true : null)
}
function toggleGroup(group) {
  const ids = movable(group)
  const all = ids.every(id => checkedIds.value.includes(id))
  const rest = checkedIds.value.filter(id => !ids.includes(id))
  checkedIds.value = all ? rest : [...rest, ...ids]
}

// Where the ticked devices can go: any location of the site being shown.
const moveOptions = computed(() => zoneOptions.value)
function openMove() {
  moveTarget.value = null
  moveOpen.value = true
}
async function confirmMove() {
  if (moveTarget.value == null || !checkedIds.value.length) return
  moving.value = true
  try {
    const result = await store.bulkUpdateDevices(checkedIds.value, { location_zone_id: moveTarget.value })
    $q.notify({ type: 'positive', message: t('inventory.warehouse3d.moved', { count: checkedIds.value.length }, checkedIds.value.length) })
    void result
    checkedIds.value = []
    moveOpen.value = false
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
  } finally {
    moving.value = false
  }
}

function selectDevice(row) {
  const already = selectedDeviceIds.value.length === 1 && selectedDeviceIds.value[0] === row.id
  selectedDeviceIds.value = already ? [] : [row.id]
  // Opening a case shows what is in it; a device inside a case opens its case.
  const caseId = row.isCase ? row.id : row.inCaseId
  openCaseIds.value = already || caseId == null ? [] : [caseId]
}

// A click in the 3D view: a location selects it, a device or group selects those devices.
function onPick(picked) {
  if (!picked) {
    selectZone(null)
    return
  }
  // A part with no location of its own keeps the current one instead of clearing it.
  if (picked.zoneId != null && picked.zoneId !== selectedZoneId.value) selectZone(picked.zoneId)
  selectedDeviceIds.value = picked.deviceIds || []
  const first = (picked.deviceIds || []).map(id => store.devices.find(d => d.id === id)).find(Boolean)
  const isCase = first && store.products.find(p => p.id === first.product_id)?.product_type === 'case'
  openCaseIds.value = isCase ? [first.id] : []
  if ((picked.deviceIds || []).length) side.value = 'devices'
}

watch(activeSiteId, () => selectZone(null))
</script>

<style scoped>
/* The view and the list beside it share one height, taken from the window rather than a fixed
   number, so a tall screen is not left half empty and the list scrolls only when it must. */
.warehouse-3d-tab { --tab-height: clamp(360px, calc(100vh - 300px), 900px); }
.warehouse-3d-tab__view { height: var(--tab-height); position: relative; overflow: hidden; }
.warehouse-3d-tab__panel { height: var(--tab-height); display: flex; flex-direction: column; min-height: 0; }
.warehouse-3d-tab__side { flex: 1 1 auto; min-height: 0; overflow: auto; scrollbar-width: thin; scrollbar-color: rgba(128, 128, 128, 0.6) transparent; }
.warehouse-3d-tab__editor { flex: 0 0 auto; }
@media (max-width: 1023px) {
  /* Stacked under the view on a phone or tablet: as tall as its content, up to a screen. */
  .warehouse-3d-tab__panel { height: auto; max-height: 70vh; }
}
.warehouse-3d-tab__bar { background: rgba(25, 118, 210, 0.16); }
.warehouse-3d-tab__group { background: rgba(128, 128, 128, 0.16); }
.warehouse-3d-tab__active { background: rgba(255, 179, 0, 0.28); color: inherit; }
</style>

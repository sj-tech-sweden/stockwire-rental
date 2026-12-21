<template>
  <div data-test="warehouse-3d-tab">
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
            :highlight-zone-ids="highlightIds" :selected-device-ids="selectedDeviceIds" :open-case-ids="openCaseIds"
            :site-id="activeSiteId"
            @pick="onPick" @unsupported="unsupported = true"
          />
        </div>
      </div>
      <div class="col-12 col-md-4">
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
            <q-list v-else dense separator>
              <q-item
                v-for="row in rows" :key="row.id" clickable :active="selectedDeviceIds.includes(row.id)" active-class="bg-amber-2"
                :data-test="`device-${row.id}`" @click="selectDevice(row)"
              >
                <q-item-section avatar><q-icon :name="row.isCase ? 'luggage' : 'memory'" size="xs" /></q-item-section>
                <q-item-section>
                  <q-item-label>{{ row.label }}</q-item-label>
                  <q-item-label caption>{{ row.product }}<template v-if="row.caseLabel"> · {{ t('inventory.warehouse3d.inCase', { case: row.caseLabel }) }}</template></q-item-label>
                </q-item-section>
              </q-item>
            </q-list>
            <DevicePositionEditor v-if="selectedDevice" :key="selectedDevice.id" :device="selectedDevice" />
          </template>
          <WarehouseDataCheck
            v-else :findings="scene.findings" :stats="scene.stats" :coverage="coverage"
            @open-zone="id => emit('open-zone', id)" @open-product="id => emit('open-product', id)"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { buildWarehouseScene, dimensionCoverage } from '../utils/warehouse-scene'
import { devicesIn, zonePath } from '../utils/warehouse-devices'
import Warehouse3DView from './Warehouse3DView.vue'
import WarehouseDataCheck from './WarehouseDataCheck.vue'
import DevicePositionEditor from './DevicePositionEditor.vue'

const emit = defineEmits(['open-zone', 'open-product'])
const { t } = useI18n()
const store = useInventoryStore()
const sitesStore = useSitesStore()

const side = ref('devices')
const unsupported = ref(false)
const siteId = ref(sitesStore.currentSiteId)
const selectedZoneId = ref(null)
const selectedDeviceIds = ref([])
const openCaseIds = ref([])
const zoneFilter = ref('')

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
  openCaseIds.value = []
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
.warehouse-3d-tab__view { height: clamp(300px, 50vh, 560px); position: relative; overflow: hidden; }
.warehouse-3d-tab__side { max-height: 520px; overflow: auto; }
</style>

<template>
  <q-card class="ec-card q-pa-md" v-if="scanAction === 'job_in'">
    <div class="text-subtitle1 q-mb-sm">{{ t('scan.currentlyCheckedOutDevices', { count: checkedOutDeviceRows.length }) }}</div>
    <div v-if="globalCheckin && globalCheckinProgress" class="q-mb-md">
      <div class="row items-center justify-between q-mb-xs">
        <div class="text-caption text-grey-7">
          {{ t('scan.checkedInProgressSummary', { packed: globalCheckinProgress.checkedIn, required: globalCheckinProgress.total, percent: globalCheckinProgress.percent }) }}
        </div>
        <div class="text-caption text-grey-7">
          {{ t('scan.devicesRemainingCount', { count: globalCheckinProgress.remaining }) }}
        </div>
      </div>
      <q-linear-progress rounded size="12px" color="positive" track-color="grey-4" :value="globalCheckinProgress.percent / 100" />
    </div>
    <q-banner v-if="scanToLocationMode && pendingLocationForDevice" dense rounded class="ec-banner ec-banner--warning q-mb-sm">
      {{ t('scan.awaitingLocationScan', { assetTag: pendingLocationForDevice.assetTag }) }}
      <template #action>
        <q-btn flat dense :label="t('scan.skipLocationScan')" @click="pendingLocationForDevice = null" />
      </template>
    </q-banner>
    <div v-if="globalCheckin">
      <div v-if="!globalCheckinRequirements.length" class="text-grey-5 text-caption q-pa-md text-center">
        {{ t('scan.noDevicesCurrentlyCheckedOut') }}
      </div>
      <div v-if="isTightScreen" class="checked-out-grid">
        <q-card v-for="req in globalCheckinRequirements" :key="req.product_id" flat bordered class="checked-out-card">
          <q-card-section class="q-pb-sm">
            <div class="row items-center">
              <div class="col text-subtitle2">{{ req.product_name }}</div>
              <div class="col-auto">
                <q-btn flat dense round color="primary" icon="place" :aria-label="t('inventory.deviceDialog.locateOnMap')" size="sm" @click="openGlobalCheckinProductLocationMap(req)">
                  <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                </q-btn>
                <q-btn v-if="warehouseLedsStore.hasLeds" flat dense round color="orange" icon="lightbulb" :aria-label="t('warehouseLeds.actions.highlight')" size="sm" @click="highlightJobBins">
                  <q-tooltip>{{ t('warehouseLeds.actions.highlight') }} bins</q-tooltip>
                </q-btn>
              </div>
            </div>
            <div v-if="productZonePath(req.product_id)" class="text-caption text-primary">
              <q-icon name="place" size="12px" class="q-mr-xs" />{{ productZonePath(req.product_id) }}
            </div>
          </q-card-section>
          <q-card-section class="q-pt-none">
            <div class="row q-col-gutter-xs">
              <div class="col-6">
                <q-badge color="grey-8" text-color="white" :label="t('scan.totalCount', { count: req.total })" />
              </div>
              <div class="col-6">
                <q-badge color="blue-8" text-color="white" :label="t('scan.checkedInCount', { count: req.checked_in })" />
              </div>
              <div class="col-6">
                <q-badge :color="req.remaining > 0 ? 'amber-7' : 'green-8'" text-color="black" :label="t('scan.remainingCount', { count: req.remaining })" />
              </div>
              <div class="col-12">
                <div class="text-caption text-grey-7 q-mb-xs">
                  {{ t('scan.productCheckedInProgress', { packed: req.checked_in, required: req.total, percent: req.percent }) }}
                </div>
                <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="req.percent / 100" />
              </div>
            </div>
          </q-card-section>
          <q-card-section class="q-pt-none">
            <div class="text-caption text-grey-6 q-mb-xs">{{ t('scan.checkedOutDevices') }}</div>
            <div v-for="device in checkedOutDeviceRows.filter(r => r.product_id === req.product_id)" :key="device.id" class="row items-center q-gutter-x-sm q-py-xs" style="border-top: 1px solid #eee">
              <div class="col">
                <div class="text-caption text-weight-medium">{{ device.asset_tag || t('scan.unknownAsset') }}</div>
                <div class="text-caption text-grey-6">{{ device.location_name || '' }}</div>
              </div>
              <div class="col-auto">
                <q-btn flat dense round color="primary" icon="place" :aria-label="t('inventory.deviceDialog.locateOnMap')" size="xs" @click="openCheckedOutDeviceLocate(device)">
                  <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                </q-btn>
                <q-btn v-if="warehouseLedsStore.deviceHasLed(device)" flat dense round color="orange" icon="lightbulb" :aria-label="t('warehouseLeds.actions.locate')" size="xs" @click="locateDeviceLed(device.id)">
                  <q-tooltip>{{ t('warehouseLeds.actions.locate') }}</q-tooltip>
                </q-btn>
              </div>
            </div>
            <div v-if="req.remaining > 0" class="q-mt-sm">
              <q-select
                :model-value="globalCheckinDeviceSelections[req.product_id] || null"
                :options="globalCheckinDeviceOptionsForProduct(req.product_id)"
                :label="t('scan.selectDeviceToAdd')"
                outlined
                dense
                clearable
                emit-value
                map-options
                @update:model-value="value => updateGlobalCheckinDeviceSelection(req.product_id, value)"
              />
              <q-btn
                class="q-mt-xs"
                color="primary"
                unelevated
                no-caps
                icon="add_circle"
                :label="t('scan.checkInSelectedDevice')"
                :disable="checkInLoadingDeviceId !== null || !globalCheckinDeviceSelections[req.product_id] || (scanToLocationMode && pendingLocationForDevice)"
                :loading="checkInLoadingDeviceId !== null"
                @click="checkInSelectedGlobalDevice(req)"
              />
            </div>
          </q-card-section>
        </q-card>
      </div>
      <q-table
        v-else
        :rows="globalCheckinRequirements"
        :columns="globalCheckinColumns"
        row-key="product_id"
        flat
        bordered
        dense
        :grid="compactGrid"
        :hide-header="compactGrid"
        :pagination="{ rowsPerPage: 50 }"
        :rows-per-page-options="[30, 50, 100]"
        :no-data-label="t('scan.noDevicesCurrentlyCheckedOut')"
      >
        <template #item="props">
          <div class="q-pa-xs col-12 col-sm-6 col-md-4">
            <q-card flat bordered class="checked-out-card">
              <q-card-section class="q-pb-sm">
                <div class="row items-center">
                  <div class="col text-subtitle2">{{ props.row.product_name }}</div>
                  <div class="col-auto">
                    <q-btn flat dense round color="primary" icon="place" :aria-label="t('inventory.deviceDialog.locateOnMap')" size="sm" @click="openGlobalCheckinProductLocationMap(props.row)">
                      <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                    </q-btn>
                  </div>
                </div>
                <div v-if="productZonePath(props.row.product_id)" class="text-caption text-primary">
                  <q-icon name="place" size="12px" class="q-mr-xs" />{{ productZonePath(props.row.product_id) }}
                </div>
              </q-card-section>
              <q-card-section class="q-pt-none">
                <div class="row q-col-gutter-xs">
                  <div class="col-6">
                    <q-badge color="grey-8" text-color="white" :label="t('scan.totalCount', { count: props.row.total })" />
                  </div>
                  <div class="col-6">
                    <q-badge color="blue-8" text-color="white" :label="t('scan.checkedInCount', { count: props.row.checked_in })" />
                  </div>
                  <div class="col-6">
                    <q-badge :color="props.row.remaining > 0 ? 'amber-7' : 'green-8'" text-color="black" :label="t('scan.remainingCount', { count: props.row.remaining })" />
                  </div>
                  <div class="col-12">
                    <div class="text-caption text-grey-7 q-mb-xs">
                      {{ t('scan.productCheckedInProgress', { packed: props.row.checked_in, required: props.row.total, percent: props.row.percent }) }}
                    </div>
                    <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="props.row.percent / 100" />
                  </div>
                </div>
              </q-card-section>
            </q-card>
          </div>
        </template>
        <template #body-cell-progress="props">
          <q-td :props="props">
            <div class="text-caption q-mb-xs">
              {{ t('scan.productCheckedInProgress', { packed: props.row.checked_in, required: props.row.total, percent: props.row.percent }) }}
            </div>
            <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="props.row.percent / 100" />
          </q-td>
        </template>
        <template #body-cell-location="props">
          <q-td :props="props">
            <div v-if="productZonePath(props.row.product_id)" class="row items-center no-wrap">
              <span class="text-caption">{{ productZonePath(props.row.product_id) }}</span>
              <q-btn flat dense round color="primary" icon="place" :aria-label="t('inventory.deviceDialog.locateOnMap')" size="xs" class="q-ml-xs" @click="openGlobalCheckinProductLocationMap(props.row)">
                <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
              </q-btn>
            </div>
            <span v-else class="text-grey-5">-</span>
          </q-td>
        </template>
        <template #body-cell-action="props">
          <q-td :props="props">
            <div v-if="props.row.remaining > 0" class="row q-col-gutter-xs items-center">
              <div class="col-12">
                <q-select
                  :model-value="globalCheckinDeviceSelections[props.row.product_id] || null"
                  :options="globalCheckinDeviceOptionsForProduct(props.row.product_id)"
                  :label="t('scan.selectDeviceToAdd')"
                  outlined
                  dense
                  clearable
                  emit-value
                  map-options
                  @update:model-value="value => updateGlobalCheckinDeviceSelection(props.row.product_id, value)"
                />
              </div>
              <div class="col-12">
                <q-btn
                  color="primary"
                  unelevated
                  no-caps
                  icon="add_circle"
                  :label="t('scan.checkInSelectedDevice')"
                  :disable="checkInLoadingDeviceId !== null || !globalCheckinDeviceSelections[props.row.product_id] || (scanToLocationMode && pendingLocationForDevice)"
                  :loading="checkInLoadingDeviceId !== null"
                  @click="checkInSelectedGlobalDevice(props.row)"
                />
              </div>
            </div>
            <q-badge v-else color="green-8" text-color="white" :label="t('scan.done')" />
          </q-td>
        </template>
      </q-table>
    </div>
  </q-card>
</template>

<script setup>
// Scan > job in: devices out on jobs, and the global check-in.
import { computed, inject, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../../stores/inventory'
import { useJobsStore } from '../../stores/jobs'
import { useWarehouseLedsStore } from '../../stores/warehouseLeds'
import { useCompactGrid } from '../../composables/useCompactGrid'
import { resolveDeviceScanCode } from '../../utils/scan-workflow'
import { SCAN_PAGE_KEY } from './scanPageContext'

// Page state shared with the scan page (provided in ScanPage.vue).
const {
  activeJobCode,
  checkedOutDeviceRows,
  checkedOutLocateDevice,
  checkedOutLocateOpen,
  focusScanCodeInput,
  globalCheckin,
  globalCheckinDeviceSelections,
  globalCheckinInitialByProduct,
  globalCheckinInitialCount,
  highlightJobBins,
  lastIntakeResult,
  maybeSetPendingLocation,
  pendingLocationForDevice,
  productById,
  productLocationMapOpen,
  productLocationMapProduct,
  productLocations,
  refreshJobsQuietly,
  scanAction,
  scanCode,
  scanResponseMessage,
  scanResultMessage,
  scanResultSuccess,
  scanToLocationMode,
  selectedOrTypedJobCode,
  translateScanError,
} = inject(SCAN_PAGE_KEY)

const store = useInventoryStore()
const jobsStore = useJobsStore()

const warehouseLedsStore = useWarehouseLedsStore()

const $q = useQuasar()
const { t } = useI18n()

const compactGrid = useCompactGrid(1024)

const checkInLoadingDeviceId = ref(null)

const isTightScreen = computed(() => compactGrid.value)

const globalCheckinColumns = computed(() => [
  { name: 'product', label: t('scan.product'), field: 'product_name', align: 'left', sortable: true },
  { name: 'location', label: t('scan.location'), field: 'product_id', align: 'left', sortable: true },
  { name: 'total', label: t('scan.total'), field: 'total', align: 'left', sortable: true },
  { name: 'checked_in', label: t('scan.checkedIn'), field: 'checked_in', align: 'left', sortable: true },
  { name: 'remaining', label: t('scan.remaining'), field: 'remaining', align: 'left', sortable: true },
  { name: 'progress', label: t('scan.checkedInProgress'), field: 'checked_in', align: 'left' },
  { name: 'action', label: '', field: 'product_id', align: 'left' },
])

function buildProductZonePaths(productId) {
  return productLocations(productId).map(place => place.label)
}

function productZonePath(productId) {
  return buildProductZonePaths(productId).join(', ')
}

function openGlobalCheckinProductLocationMap(row) {
  const prod = productById.value.get(row.product_id)
  if (prod) {
    productLocationMapProduct.value = prod
    productLocationMapOpen.value = true
  }
}

function openCheckedOutDeviceLocate(row) {
  checkedOutLocateDevice.value = { location_zone_id: row.location_zone_id, asset_tag: row.asset_tag, serial_number: row.serial_number, id: row.id }
  checkedOutLocateOpen.value = true
}

async function locateDeviceLed(deviceId) {
  try {
    const result = await warehouseLedsStore.locateDevice(deviceId)
    $q.notify({ type: 'positive', message: t('warehouseLeds.locateSuccess', { tag: result.asset_tag || '' }) })
  } catch (err) {
    $q.notify({ type: 'negative', message: err.response?.data?.detail || err.message })
  }
}

const globalCheckinProgress = computed(() => {
  if (!globalCheckin.value || globalCheckinInitialCount.value === null) return null
  const total = globalCheckinInitialCount.value
  const remaining = checkedOutDeviceRows.value.length
  const checkedIn = Math.max(0, total - remaining)
  const percent = total > 0 ? Math.round((checkedIn / total) * 100) : 100
  return { total, remaining, checkedIn, percent }
})

const globalCheckinRequirements = computed(() => {
  if (!globalCheckin.value || !globalCheckinInitialByProduct.value) return []
  const initCounts = globalCheckinInitialByProduct.value
  const currentCounts = {}
  for (const row of checkedOutDeviceRows.value) {
    currentCounts[row.product_id] = (currentCounts[row.product_id] || 0) + 1
  }
  return Object.entries(initCounts).map(([productId, total]) => {
    const remaining = currentCounts[productId] || 0
    const checkedIn = Math.max(0, total - remaining)
    const percent = total > 0 ? Math.min(Math.round((checkedIn / total) * 100), 100) : 100
    const firstDevice = checkedOutDeviceRows.value.find(r => String(r.product_id) === String(productId))
    return {
      product_id: Number(productId),
      product_name: firstDevice?.product_name || '',
      total,
      remaining,
      checked_in: checkedIn,
      percent,
    }
  })
})

const globalCheckinDeviceOptions = computed(() => {
  const map = new Map()
  if (!globalCheckin.value) return map
  for (const device of checkedOutDeviceRows.value) {
    const pid = device.product_id
    if (!map.has(pid)) map.set(pid, [])
    const scanCode = resolveDeviceScanCode(device)
    if (scanCode) {
      map.get(pid).push({
        label: `${device.asset_tag || device.serial_number || t('scan.unknownAsset')} · ${device.location_name || t('scan.unassigned')}`,
        value: device.id,
        scan_code: scanCode,
      })
    }
  }
  return map
})

function globalCheckinDeviceOptionsForProduct(productId) {
  return globalCheckinDeviceOptions.value.get(productId) || []
}

function updateGlobalCheckinDeviceSelection(productId, deviceId) {
  globalCheckinDeviceSelections.value = { ...globalCheckinDeviceSelections.value, [productId]: deviceId }
}

async function checkInSelectedGlobalDevice(req) {
  const selectedDeviceId = globalCheckinDeviceSelections.value[req.product_id]
  if (!selectedDeviceId) return
  const options = globalCheckinDeviceOptionsForProduct(req.product_id)
  const option = options.find(o => o.value === selectedDeviceId)
  if (!option) return
  const device = checkedOutDeviceRows.value.find(d => d.id === selectedDeviceId)
  if (!device) return
  await checkInCheckedOutDevice(device)
  delete globalCheckinDeviceSelections.value[req.product_id]
}

async function checkInCheckedOutDevice(row) {
  if (checkInLoadingDeviceId.value !== null) return
  if (scanToLocationMode.value && pendingLocationForDevice.value) return
  const scanCodeValue = resolveDeviceScanCode(row)
  if (!scanCodeValue) {
    scanResultMessage.value = t('scan.unableUseSelectedDevice')
    scanResultSuccess.value = false
    return
  }
  const jobCode = activeJobCode.value || selectedOrTypedJobCode()
  if (!globalCheckin.value && !jobCode) {
    scanResultMessage.value = t('scan.selectValidJobForIntakeOrGlobal')
    scanResultSuccess.value = false
    return
  }
  checkInLoadingDeviceId.value = row.id
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    const response = await store.processScan({
      scan_code: scanCodeValue,
      action: 'job_in',
      job_code: jobCode || null,
    })
    lastIntakeResult.value = response.success && Number(response.device_id || 0) > 0 ? response : null
    maybeSetPendingLocation(response, scanCodeValue, row.asset_tag)
    void refreshJobsQuietly(response?.affected_job_ids?.length ? response.affected_job_ids : response?.job_id)
    scanResultMessage.value = scanResponseMessage(response, 'scan.scanProcessed')
    scanResultSuccess.value = !!response.success
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    scanResultSuccess.value = false
  } finally {
    checkInLoadingDeviceId.value = null
    focusScanCodeInput()
  }
}
</script>

<style scoped>
.checked-out-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 10px;
}
@media (min-width: 600px) {
  .checked-out-grid {
    grid-template-columns: 1fr 1fr;
  }
}

.checked-out-card {
  background: rgba(255, 255, 255, 0.96);
}
</style>

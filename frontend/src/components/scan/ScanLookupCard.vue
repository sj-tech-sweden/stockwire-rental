<template>
  <q-card v-if="scanAction === 'lookup' && lastLookupResult" flat bordered class="q-mt-md lookup-details-card">
    <q-card-section>
      <div class="row items-center q-mb-sm">
        <q-img
          v-if="lookupProductImageUrl"
          :src="lookupProductImageUrl"
          style="width: 56px; height: 56px; border-radius: 6px"
          fit="cover"
          class="q-mr-sm"
        >
          <template #error>
            <div class="absolute-full flex flex-center bg-grey-3">
              <q-icon name="broken_image" color="grey-6" size="18px" />
            </div>
          </template>
        </q-img>
        <div class="col">
          <div class="text-subtitle1">{{ t('scan.lookupDetails') }}</div>
          <div v-if="lastLookupResult.device_details?.asset_tag" class="text-h6 text-weight-bold">
            {{ lastLookupResult.device_details.asset_tag }}
          </div>
          <div v-if="lastLookupResult.product_details?.name" class="text-caption text-grey-4">
            {{ lastLookupResult.product_details.name }}
          </div>
        </div>
        <div class="col-auto row q-gutter-xs">
          <q-btn
            v-if="lastLookupResult.zone_id || lastLookupResult.device_details?.location_zone_name"
            color="primary" icon="place" unelevated no-caps size="sm"
            :label="t('inventory.deviceDialog.locateOnMap')"
            @click="openScanLookupLocateMap(lastLookupResult)"
          />
          <q-btn
            v-if="lastLookupResult.device_id && warehouseLedsStore.zoneHasLed(lastLookupResult.zone_id)"
            color="orange" icon="lightbulb" unelevated no-caps size="sm"
            :label="t('warehouseLeds.actions.locate')"
            @click="lookupLocateLed(lastLookupResult.device_id)"
          />
        </div>
      </div>

      <div v-if="lastLookupResult.device_details" class="row q-col-gutter-xs q-mb-sm">
        <div class="col-auto">
          <EcStatusChip
            :label="lastLookupResult.device_details.status || '-'"
            :tone="lastLookupResult.device_details.status === 'available' ? 'success' : lastLookupResult.device_details.status === 'on_rent' ? 'info' : 'neutral'"
          />
        </div>
        <div class="col-auto">
          <EcStatusChip :label="lastLookupResult.device_details.condition || '-'" />
        </div>
        <div v-if="lastLookupResult.device_details.location_zone_name" class="col-auto">
          <EcStatusChip icon="place" :label="lastLookupResult.device_details.location_zone_name" tone="info" />
        </div>
      </div>

      <q-separator class="q-my-sm" />

      <div v-if="lookupDeviceEntries.length" class="q-mb-sm">
        <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.device') }}</div>
        <div v-for="entry in lookupDeviceEntries" :key="`device-${entry.key}`" class="lookup-row">
          <span class="lookup-label">{{ entry.label }}</span>
          <span class="lookup-value">{{ formatLookupValue(entry.value) }}</span>
        </div>
      </div>

      <div v-if="lookupProductEntries.length" class="q-mb-sm">
        <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.product') }}</div>
        <div v-for="entry in lookupProductEntries" :key="`product-${entry.key}`" class="lookup-row">
          <span class="lookup-label">{{ entry.label }}</span>
          <span class="lookup-value">{{ formatLookupValue(entry.value) }}</span>
        </div>
      </div>

      <div v-if="lookupLocationEntries.length" class="q-mb-sm">
        <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.location') }}</div>
        <div v-for="entry in lookupLocationEntries" :key="`location-${entry.key}`" class="lookup-row">
          <span class="lookup-label">{{ entry.label }}</span>
          <span class="lookup-value">{{ formatLookupValue(entry.value) }}</span>
        </div>
      </div>

      <div v-if="lookupMaintenanceEntries.length">
        <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.maintenanceHistory') }}</div>
        <div
          v-for="item in lookupMaintenanceEntries"
          :key="`maintenance-${item.id}`"
          class="lookup-maintenance-item"
        >
          <span>#{{ item.id }} {{ item.maintenance_type }} - {{ item.status }}</span>
          <span>{{ formatLookupValue(item.scheduled_date || item.completed_date || item.created_at) }}</span>
        </div>
      </div>
      <div v-else>
        <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.maintenanceHistory') }}</div>
        <div class="text-grey-5">{{ t('scan.noMaintenanceRecords') }}</div>
      </div>
    </q-card-section>
  </q-card>
</template>

<script setup>
// Scan > lookup: what the scanned device is, where it is and its maintenance.
import { computed, inject } from 'vue'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { useWarehouseLedsStore } from '../../stores/warehouseLeds'
import { SCAN_PAGE_KEY } from './scanPageContext'

// Page state shared with the scan page (provided in ScanPage.vue).
const {
  lastLookupResult,
  lookupMapDeviceId,
  lookupMapOpen,
  lookupProductImageUrl,
  scanAction,
} = inject(SCAN_PAGE_KEY)

const warehouseLedsStore = useWarehouseLedsStore()

const { t } = useI18n()

function openScanLookupLocateMap(result) {
  if (result?.device_id) {
    lookupMapDeviceId.value = result.device_id
    lookupMapOpen.value = true
  }
}

async function lookupLocateLed(deviceId) {
  try {
    await warehouseLedsStore.locateDevice(deviceId)
  } catch (err) {
    console.error('LED locate failed:', err)
  }
}

const lookupDeviceEntries = computed(() => detailEntries(lastLookupResult.value?.device_details, [
  ['asset_tag', 'Asset tag'],
  ['serial_number', 'Serial number'],
  ['barcode', 'Barcode'],
  ['qr_code', 'QR code'],
  ['rfid', 'RFID'],
  ['status', 'Status'],
  ['condition', 'Condition'],
  ['location_zone_name', 'Location'],
  ['usage_hours', 'Usage hours'],
  ['purchase_date', 'Purchase date'],
  ['warranty_end_date', 'Warranty end'],
  ['retire_date', 'Retire date'],
  ['notes', 'Notes'],
]))
const lookupProductEntries = computed(() => detailEntries(lastLookupResult.value?.product_details, [
  ['sku', t('scan.productSku')],
  ['name', t('scan.productName')],
  ['category', t('scan.categoryName')],
  ['brand', t('scan.brandName')],
  ['manufacturer', t('scan.manufacturerName')],
  ['product_type', t('scan.productType')],
  ['weight_kg', t('scan.weightKg')],
  ['height_cm', t('scan.heightCm')],
  ['width_cm', t('scan.widthCm')],
  ['depth_cm', t('scan.depthCm')],
  ['maintenance_interval_days', t('scan.maintenanceIntervalDays')],
  ['power_consumption_watts', t('scan.powerWatts')],
  ['daily_rate', t('scan.dailyRate')],
]))
const lookupLocationEntries = computed(() => detailEntries(lastLookupResult.value?.location_details, [
  ['code', t('scan.code')],
  ['name', t('scan.locationName')],
  ['zone_type', t('scan.zoneType')],
  ['is_active', t('app.general.active')],
]).map(entry => {
  if (entry.key === 'zone_type') {
    const zoneKey = 'inventory.zoneType' + entry.value.charAt(0).toUpperCase() + entry.value.slice(1)
    const translated = t(zoneKey)
    entry.value = translated !== zoneKey ? translated : entry.value
  }
  return entry
}))
const lookupMaintenanceEntries = computed(() => {
  const raw = lastLookupResult.value?.maintenance_details
  return Array.isArray(raw) ? raw : []
})

function detailEntries(source, fields) {
  if (!source || typeof source !== 'object') return []
  const rows = []
  for (const [key, label] of fields || []) {
    const value = source[key]
    if (value === null || value === undefined || value === '') continue
    rows.push({ key, label, value })
  }
  return rows
}

function formatLookupValue(value) {
  if (value === null || value === undefined || value === '') return '-'
  if (typeof value === 'boolean') return value ? t('common.true') : t('common.false')
  if (typeof value === 'number') return String(value)
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.join(', ')
  return JSON.stringify(value)
}
</script>

<style scoped>
.lookup-details-card {
  background: var(--scan-lookup-bg, rgba(15, 21, 26, 0.65));
}

.lookup-row {
  display: grid;
  grid-template-columns: minmax(160px, 240px) 1fr;
  gap: 8px;
  padding: 2px 0;
}

.lookup-label {
  color: var(--scan-lookup-label, #9ca3af);
  text-transform: capitalize;
}

.lookup-value {
  color: var(--scan-lookup-value, #e5e7eb);
  word-break: break-word;
}

.lookup-maintenance-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 4px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}
</style>

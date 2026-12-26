<template>
  <div v-if="canShowMaintenanceActions" class="q-mt-md">
    <div v-if="modulesStore.isOn('maintenance')" class="row q-gutter-sm q-mb-sm">
      <div class="col-12 col-sm-auto">
        <q-select
          v-model="scanMaintenanceType"
          :options="maintenanceTypeOptions"
          :label="t('scan.maintenanceType')"
          emit-value
          map-options
          outlined
          dense
          style="min-width: 180px"
        />
      </div>
    </div>
    <div class="row q-gutter-sm">
      <q-btn
        v-if="modulesStore.isOn('maintenance')"
        color="primary"
        unelevated
        icon="build_circle"
        :label="t('scan.markNeedsMaintenance')"
        :loading="saving"
        @click="scheduleMaintenanceFromLookup"
      />
      <q-btn
        color="warning"
        unelevated
        icon="warning"
        :label="t('scan.markAsDefective')"
        :loading="saving"
        @click="defectDialogOpen = true"
      />
    </div>
  </div>
</template>

<script setup>
// Scan > maintenance: schedule maintenance or report a defect for the scanned device.
import { computed, inject, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../../stores/inventory'
import { useModulesStore } from '../../stores/modules'
import { SCAN_PAGE_KEY } from './scanPageContext'

// Page state shared with the scan page (provided in ScanPage.vue).
const {
  defectDialogOpen,
  lastIntakeResult,
  lastLookupCode,
  lastLookupResult,
  saving,
  scanAction,
  scanResponseMessage,
  scanResultMessage,
  scanResultSuccess,
  translateScanError,
} = inject(SCAN_PAGE_KEY)

const store = useInventoryStore()
// Without the module there are no maintenance tasks to make, but a defect can always be reported.
const modulesStore = useModulesStore()

const { t } = useI18n()

const scanMaintenanceType = ref('inspection')
const scanIntervalMode = ref('calendar')
const scanIntervalValue = ref(null)

const maintenanceTargetCode = computed(() => {
  if (scanAction.value === 'lookup') {
    return String(lastLookupCode.value || '').trim()
  }
  if (scanAction.value === 'job_in') {
    return String(lastIntakeResult.value?.asset_tag || '').trim()
  }
  return ''
})

const canShowMaintenanceActions = computed(() => {
  if (scanAction.value === 'lookup') {
    return !!lastLookupResult.value?.success && Number(lastLookupResult.value?.device_id || 0) > 0
  }
  if (scanAction.value === 'job_in') {
    return !!lastIntakeResult.value?.success && Number(lastIntakeResult.value?.device_id || 0) > 0
  }
  return false
})

const maintenanceTypeOptions = computed(() => [
  { label: t('scan.maintenanceInspection'), value: 'inspection' },
  { label: t('scan.maintenanceCleaning'), value: 'cleaning' },
  { label: t('scan.maintenanceRepair'), value: 'repair' },
  { label: t('scan.maintenanceCalibration'), value: 'calibration' },
  { label: t('scan.maintenancePatTest'), value: 'pat_test' },
  { label: t('inventory.maintenanceTypeScheduled'), value: 'scheduled' },
  { label: t('scan.maintenanceModification'), value: 'modification' },
])

async function scheduleMaintenanceFromLookup() {
  const lookupCode = maintenanceTargetCode.value
  if (!lookupCode) return

  saving.value = true
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    const response = await store.processScan({
      scan_code: lookupCode,
      action: 'maintenance',
      maintenance_type: scanMaintenanceType.value,
      interval_mode: scanIntervalMode.value,
      interval_value: scanIntervalValue.value,
    })
    scanResultMessage.value = scanResponseMessage(response, 'scan.maintenanceScheduled')
    scanResultSuccess.value = !!response.success
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.maintenanceScheduleFailed'))
    scanResultSuccess.value = false
  } finally {
    saving.value = false
  }
}
</script>

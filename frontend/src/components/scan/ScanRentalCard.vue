<template>
  <q-card class="ec-card q-pa-md" v-if="isRentalScanMode">
    <div class="text-subtitle1 q-mb-sm">{{ t('scan.rentalScanTimeline') }}</div>
    <div class="text-caption text-grey-6 q-mb-sm">{{ t('scan.rentalScanTimelineHelp') }}</div>
    <q-list dense separator>
      <q-item v-for="item in recentRentalAuditRows" :key="item.id">
        <q-item-section>
          <q-item-label>
            <q-badge class="q-mr-xs" :color="rentalActionColor(item.action)" text-color="white" :label="rentalActionLabel(item.action)" />
            {{ item.product_name || item.scan_code || t('scan.rental') }}
            <span v-if="item.job_code"> · {{ item.job_code }}</span>
          </q-item-label>
          <q-item-label caption>{{ translateScanMessage(item) }}</q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-item-label caption>{{ formatScanTime(item.created_at) }}</q-item-label>
        </q-item-section>
      </q-item>
      <q-item v-if="!recentRentalAuditRows.length" class="q-pa-md">
        <q-item-section class="ec-empty-state">
          <div class="ec-empty-state__text">{{ t('scan.noRentalScansYet') }}</div>
        </q-item-section>
      </q-item>
    </q-list>
  </q-card>
</template>

<script setup>
// Scan > rental actions: the latest rental scans.
import { computed, inject } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../../stores/inventory'
import { SCAN_PAGE_KEY } from './scanPageContext'

// Page state shared with the scan page (provided in ScanPage.vue).
const {
  RENTAL_SCAN_ACTIONS,
  formatScanTime,
  scanAction,
  translateScanMessage,
} = inject(SCAN_PAGE_KEY)

const store = useInventoryStore()

const { t } = useI18n()

const isRentalScanMode = computed(() => RENTAL_SCAN_ACTIONS.includes(scanAction.value))

const recentRentalAuditRows = computed(() => {
  return (store.auditLogs || [])
    .filter(item => RENTAL_SCAN_ACTIONS.includes(String(item.action || '').toLowerCase()))
    .slice(0, 20)
})

function rentalActionLabel(action) {
  const key = String(action || '').toLowerCase()
  if (key === 'rental_receive') return t('scan.received')
  if (key === 'rental_job_out') return t('scan.toJob')
  if (key === 'rental_job_in') return t('scan.fromJob')
  if (key === 'rental_return_supplier') return t('scan.supplierReturn')
  return key || t('scan.rental')
}

function rentalActionColor(action) {
  const key = String(action || '').toLowerCase()
  if (key === 'rental_receive') return 'positive'
  if (key === 'rental_job_out') return 'primary'
  if (key === 'rental_job_in') return 'teal'
  if (key === 'rental_return_supplier') return 'orange-8'
  return 'grey-7'
}
</script>

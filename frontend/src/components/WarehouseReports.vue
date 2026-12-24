<template>
  <div>
    <div class="row q-col-gutter-sm items-center q-mb-md">
      <div class="col-6 col-md-2">
        <DateField v-model="period.date_from" :label="t('warehouseReports.from')" :disable="report === 'idle'" />
      </div>
      <div class="col-6 col-md-2">
        <DateField v-model="period.date_to" :label="t('warehouseReports.to')" :disable="report === 'idle'" />
      </div>
      <div class="col-6 col-md-2">
        <CalcInput live integer v-model="idleMonths" :min="1" :max="120" dense outlined :label="t('warehouseReports.idleMonths')" />
      </div>
      <div class="col-auto row q-gutter-sm">
        <q-btn unelevated color="primary" icon="refresh" :label="t('warehouseReports.run')" :loading="Boolean(store.loading[report])" @click="load" />
        <q-btn flat color="primary" icon="download" :label="t('reports.export')" @click="exportOpen = true" />
      </div>
    </div>

    <q-tabs v-model="report" dense inline-label align="left" class="q-mb-sm" no-caps>
      <q-tab name="utilisation" icon="timelapse" :label="t('warehouseReports.utilisation')" />
      <q-tab v-if="authStore.canSeeFinances" name="payback" icon="savings" :label="t('warehouseReports.payback')" />
      <q-tab name="idle" icon="hourglass_empty" :label="t('warehouseReports.idle')" />
      <q-tab name="shrinkage" icon="report_problem" :label="t('warehouseReports.shrinkage')" />
      <q-tab name="maintenance" icon="build" :label="t('warehouseReports.maintenance')" />
    </q-tabs>

    <EcBanner v-if="store.stale[report]" tone="warning" :text="t('warehouseReports.offline')" class="q-mb-sm" />
    <div class="text-caption text-grey-7 q-mb-sm">{{ t(`warehouseReports.hint.${report}`) }}</div>

    <template v-if="data">
      <div class="row q-gutter-lg q-mb-md">
        <div v-for="stat in stats" :key="stat.label">
          <div class="text-caption text-grey-7">{{ stat.label }}</div>
          <div class="text-h6" :class="stat.class">{{ stat.value }}</div>
        </div>
      </div>

      <q-toggle
        v-if="detailRows.length"
        v-model="showDetail"
        dense
        class="q-mb-sm"
        :label="report === 'idle' ? t('warehouseReports.showBulk') : t('warehouseReports.perDevice')"
      />
      <DataTable
        :name="`report-${report}${showDetail && detailRows.length ? '-detail' : ''}`"
        flat
        bordered
        dense
        :rows="showDetail && detailRows.length ? detailRows : rows"
        :columns="showDetail && detailRows.length ? detailColumns : columns"
        :row-key="rowKey"
        :pagination="{ rowsPerPage: 25 }"
        :no-data-label="t('warehouseReports.noData')"
      />
    </template>

    <ReportExportDialog
      v-model="exportOpen"
      entity-type="warehouse_report"
      :entity-id="0"
      :params="exportParams"
    />
  </div>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useRoute } from 'vue-router'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'

import ReportExportDialog from './ReportExportDialog.vue'
import DateField from './DateField.vue'
import { WAREHOUSE_REPORTS, useWarehouseReportsStore } from '../stores/warehouseReports'
import { formatMoney } from '../utils/inventory-helpers'
import { defaultPeriod, formatPercent } from '../utils/warehouse-reports'
import { columnsFor } from '../utils/finance-access'
import { useAuthStore } from '../stores/auth'
import DataTable from './DataTable.vue'

const authStore = useAuthStore()

const { t } = useI18n()
const $q = useQuasar()
const route = useRoute()
const store = useWarehouseReportsStore()

const allowedReports = WAREHOUSE_REPORTS.filter(name => name !== 'payback' || authStore.canSeeFinances)
const report = ref(allowedReports.includes(route.query.report) ? route.query.report : 'utilisation')
const period = reactive(defaultPeriod())
const idleMonths = ref(6)
const showDetail = ref(false)
const exportOpen = ref(false)

const data = computed(() => store.reports[report.value] || null)
const exportParams = computed(() => ({ ...period, idle_months: idleMonths.value }))

function query() {
  if (report.value === 'idle') return { months: idleMonths.value || 6 }
  return { date_from: period.date_from || undefined, date_to: period.date_to || undefined }
}

async function load() {
  try {
    await store.fetchReport(report.value, query())
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('warehouseReports.failed') })
  }
}

watch(report, () => {
  showDetail.value = false
  load()
})
onMounted(load)

const money = value => (value === null || value === undefined ? '–' : formatMoney(value))
const col = (name, field, format, align = 'right') => ({
  name,
  field,
  label: t(`warehouseReports.columns.${name}`),
  align,
  sortable: true,
  format,
})
const productCol = col('product', row => row.product_name || row.sku || '–', undefined, 'left')
const skuCol = col('sku', 'sku', undefined, 'left')
const assetCol = col('assetTag', 'asset_tag', undefined, 'left')

const COLUMNS = {
  utilisation: [
    productCol, skuCol, col('units', 'units'), col('daysOut', 'days_out'), col('daysOwned', 'days_owned'),
    col('trips', 'trips'), col('utilisation', 'utilisation', formatPercent),
  ],
  payback: [
    productCol, skuCol, col('devices', 'devices'), col('purchasePrice', 'purchase_price', money),
    col('revenue', 'revenue', money), col('periodRevenue', 'period_revenue', money), col('paidBack', 'paid_back'),
    col('payback', 'payback', formatPercent),
  ],
  idle: [
    assetCol, productCol, col('status', 'status', undefined, 'left'), col('lastOut', 'last_out', v => (v ? String(v).slice(0, 10) : '–')),
    col('idleDays', 'idle_days'), col('purchasePrice', 'purchase_price', money), col('value', 'value', money),
  ],
  shrinkage: [
    col('month', 'period', undefined, 'left'), col('lost', 'lost'), col('lostValue', 'lost_value', money),
    col('found', 'found'), col('foundValue', 'found_value', money), col('netValue', 'net_value', money),
  ],
  maintenance: [
    productCol, skuCol, col('devices', 'devices'), col('maintenanceCount', 'maintenance_count'),
    col('cost', 'maintenance_cost', money), col('costPerDevice', 'cost_per_device', money), col('defects', 'defects'),
    col('rentals', 'rentals'), col('defectRate', 'defect_rate', formatPercent),
  ],
}

const DETAIL_COLUMNS = {
  utilisation: [
    assetCol, productCol, col('status', 'status', undefined, 'left'), col('daysOut', 'days_out'),
    col('daysOwned', 'days_owned'), col('trips', 'trips'), col('utilisation', 'utilisation', formatPercent),
  ],
  payback: [
    assetCol, productCol, col('purchaseDate', 'purchase_date'), col('purchasePrice', 'purchase_price', money),
    col('revenue', 'revenue', money), col('remaining', 'remaining', money), col('payback', 'payback', formatPercent),
  ],
  idle: [
    productCol, skuCol, col('units', 'units'), col('lastOut', 'last_out', v => (v ? String(v).slice(0, 10) : '–')),
    col('idleDays', 'idle_days'), col('value', 'value', money),
  ],
  shrinkage: [
    productCol, skuCol, col('lost', 'lost'), col('lostValue', 'lost_value', money),
    col('found', 'found'), col('foundValue', 'found_value', money), col('netValue', 'net_value', money),
  ],
}

const columns = computed(() => columnsFor(COLUMNS[report.value], authStore.canSeeFinances))
const detailColumns = computed(() => columnsFor(DETAIL_COLUMNS[report.value] || [], authStore.canSeeFinances))

const rows = computed(() => {
  const value = data.value || {}
  if (report.value === 'idle') return value.devices || []
  if (report.value === 'shrinkage') return value.periods || []
  return value.products || []
})

const detailRows = computed(() => {
  const value = data.value || {}
  if (report.value === 'utilisation' || report.value === 'payback') return value.devices || []
  if (report.value === 'idle' || report.value === 'shrinkage') return value.products || []
  return []
})

function rowKey(row) {
  return row.device_id ?? row.period ?? row.product_id
}

const allStats = computed(() => {
  const value = data.value || {}
  switch (report.value) {
    case 'utilisation':
      return [{ label: t('warehouseReports.columns.utilisation'), value: formatPercent(value.utilisation) }]
    case 'payback':
      return [
        { label: t('warehouseReports.columns.purchasePrice'), value: money(value.purchase_price) },
        { label: t('warehouseReports.columns.revenue'), value: money(value.revenue) },
        { label: t('warehouseReports.columns.periodRevenue'), value: money(value.period_revenue) },
      ]
    case 'idle':
      return [
        { label: t('warehouseReports.idleSince'), value: value.cutoff || '–' },
        { label: t('warehouseReports.columns.devices'), value: value.device_count ?? 0 },
        { label: t('warehouseReports.columns.value'), value: money(value.value) },
      ]
    case 'shrinkage': {
      const totals = value.totals || {}
      return [
        { label: t('warehouseReports.columns.lostValue'), value: money(totals.lost_value) },
        { label: t('warehouseReports.columns.foundValue'), value: money(totals.found_value) },
        { label: t('warehouseReports.columns.netValue'), value: money(totals.net_value), class: Number(totals.net_value || 0) < 0 ? 'text-negative' : '' },
        ...(value.sources || []).map(row => ({
          label: t(`warehouseReports.sources.${row.source}`),
          value: money(row.net_value),
        })),
      ]
    }
    case 'maintenance':
      return [
        { label: t('warehouseReports.columns.cost'), value: money(value.maintenance_cost) },
        { label: t('warehouseReports.columns.defects'), value: value.defects ?? 0 },
      ]
    default:
      return []
  }
})
// An amount that is hidden comes without a value.
const stats = computed(() => allStats.value.filter(item => authStore.canSeeFinances || item.value !== '–'))
</script>

<template>
  <q-page class="q-pa-md ec-page">
    <EcPageHeader :title="t('finance.title')">
      <q-btn color="primary" icon="refresh" :label="t('finance.reload')" outline @click="reload" :loading="isLoading" />
      <q-btn
        v-if="authStore.canEdit"
        color="primary"
        icon="add"
        :label="t('finance.newTransaction')"
        unelevated
        @click="editing = null; dialogOpen = true"
      />
    </EcPageHeader>

    <EcBanner v-if="missingRates.length" data-testid="finance-missing-rates" tone="warning" class="q-mb-md">
      {{ t('finance.missingRates', { currencies: missingRates.join(', '), currency: totalsCurrency }) }}
      <template v-if="authStore.isAdmin" #action>
        <q-btn flat no-caps :label="t('purchasing.editRates')" :to="{ path: '/settings', query: { tab: 'fxRates' } }" />
      </template>
    </EcBanner>
    <div v-if="summary.rates_updated_at" class="text-caption ec-text-muted q-mb-sm" data-testid="finance-converted-note">
      {{ t('finance.convertedNote', { currency: totalsCurrency, date: formatDateTime(summary.rates_updated_at) }) }}
    </div>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.pendingAmount')"
          :value="formatMoney(summary.pending_amount)"
          :caption="t('finance.transactionsCount', { count: summary.pending_count })"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.overdueAmount')"
          :value="formatMoney(summary.overdue_amount)"
          :caption="t('finance.overdueCount', { count: summary.overdue_count })"
          tone="danger"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.completedAmount')"
          :value="formatMoney(summary.completed_amount)"
          :caption="t('finance.completedCount', { count: summary.completed_count })"
          tone="success"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.allTransactions')"
          :value="summary.total_transactions"
          :caption="t('finance.currentDataset')"
        />
      </div>
    </div>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.projectedJobValue')"
          :value="formatMoney(jobInsights.projected_total_value)"
          :caption="t('finance.jobsTotal', { count: jobInsights.jobs_total })"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.activePipeline')"
          :value="formatMoney(jobInsights.projected_active_value)"
          :caption="t('finance.activeJobsCount', { count: jobInsights.jobs_active })"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.collectedTransactions')"
          :value="formatMoney(jobInsights.collected_total)"
          :caption="t('finance.fromCompletedTransactions')"
          tone="success"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.completedJobsValue')"
          :value="formatMoney(jobInsights.projected_completed_value)"
          :caption="t('finance.completedJobsCount', { count: jobInsights.jobs_completed })"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.salesPaid')"
          :value="formatMoney(jobInsights.sales_paid_value)"
          :caption="t('finance.paidJobsCount', { count: jobInsights.invoice_paid_jobs })"
          tone="success"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <EcMetricCard
          :label="t('finance.salesUnpaid')"
          :value="formatMoney(jobInsights.sales_unpaid_value)"
          :caption="t('finance.unpaidJobsCount', { count: jobInsights.invoice_unpaid_jobs })"
          tone="danger"
        />
      </div>
    </div>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-sm-6 col-lg-4">
        <EcMetricCard
          :label="t('finance.warehouseProductsValue')"
          :value="formatMoney(summary.warehouse_products_value)"
          :caption="t('finance.fromProductReplaceCost')"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-4">
        <EcMetricCard
          :label="t('finance.warehouseDevicesValue')"
          :value="formatMoney(summary.warehouse_devices_value)"
          :caption="t('finance.fromDevicePurchasePrice')"
        />
      </div>
      <div class="col-12 col-sm-6 col-lg-4">
        <EcMetricCard
          :label="t('finance.warehouseTotalValue')"
          :value="formatMoney(summary.warehouse_total_value)"
          :caption="t('finance.productsPlusDevices')"
        />
      </div>
    </div>

    <q-card flat bordered class="ec-card q-mb-md">
      <q-card-section>
        <div class="text-subtitle2 q-mb-sm">{{ t('finance.topJobsByProjectedValue') }}</div>
        <DataTable
          name="finance-jobs"
          :rows="jobInsights.top_jobs || []"
          :columns="jobColumns"
          row-key="job_id"
          dense
          flat
          bordered
          :cards="1025"
          :pagination="{ rowsPerPage: 8 }"
          hide-bottom
          :no-data-label="t('finance.noTopJobs')"
        >
          <template #body-cell-estimated_value="props">
            <q-td :props="props">{{ formatMoney(props.value) }}</q-td>
          </template>
          <template #body-cell-completed_transaction_total="props">
            <q-td :props="props">{{ formatMoney(props.value) }}</q-td>
          </template>
          <template #body-cell-status="props">
            <q-td :props="props">
              <EcStatusChip :label="jobStatusLabel(props.value)" :tone="props.value === 'completed' ? 'success' : (props.value === 'cancelled' ? 'neutral' : 'info')" />
            </q-td>
          </template>
      <template #body-cell-completion_percent="props">
        <q-td :props="props">{{ props.value }}%</q-td>
      </template>
    </DataTable>
  </q-card-section>
</q-card>

    <EcFilters :label="t('app.general.filters')" :active="activeFilters">
      <q-card flat bordered class="ec-card">
        <q-card-section class="q-gutter-sm row items-end">
          <q-select
            v-model="filters.status"
            :options="statusOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('finance.status')"
            class="col-12 col-sm-6 col-md-3"
          />
          <q-select
            v-model="filters.transaction_type"
            :options="typeOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('finance.type')"
            class="col-12 col-sm-6 col-md-3"
          />
          <q-select
            v-model="filters.job_id"
            :options="jobOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('finance.job')"
            class="col-12 col-sm-6 col-md-3"
          />
          <q-input
            v-model="filters.customer_name"
            outlined
            dense
            clearable
            :label="t('finance.customerContains')"
            class="col-12 col-sm-6 col-md-3"
          />
          <DateRange v-model:from="filters.from_date" v-model:to="filters.to_date" :from-label="t('finance.from')" :to-label="t('finance.to')" class="col-12 col-md-6" />
          <q-checkbox v-model="filters.overdue_only" :label="t('finance.overdueOnly')" class="col-12 col-sm-6 col-md-2" />
          <div class="col-12 col-sm-6 col-md-4 row justify-end q-gutter-sm">
            <q-btn flat color="primary" :label="t('finance.reset')" @click="resetFilters" />
            <q-btn color="primary" :label="t('finance.applyFilters')" unelevated @click="applyFilters" :loading="isLoading" />
          </div>
        </q-card-section>
      </q-card>
    </EcFilters>

    <DataTable
      name="transactions"
      :rows="store.transactions"
      :columns="columns"
      row-key="id"
      flat
      bordered
      :cards="1025"
      :loading="isLoading"
      :pagination="{ rowsPerPage: 50 }"
      :rows-per-page-options="[25, 50, 100, 0]"
      class="ec-card"
      :no-data-label="t('finance.noTransactions')"
    >
      <template #body-cell-transaction_type="props">
        <q-td :props="props">
          <EcStatusChip :label="typeLabel(props.value)" tone="info" />
        </q-td>
      </template>

      <template #body-cell-status="props">
        <q-td :props="props">
          <EcStatusChip :label="statusLabel(props.value, props.row.is_overdue)" :tone="statusTone(props.row)" />
        </q-td>
      </template>

      <template #body-cell-amount="props">
        <q-td :props="props">
          {{ formatMoney(props.value, props.row.currency) }}
          <div v-if="props.row.original_currency" class="text-caption ec-text-muted">{{ transactionNote(t, props.row) }}</div>
        </q-td>
      </template>

      <template #body-cell-transaction_date="props">
        <q-td :props="props">{{ formatDateTime(props.value) }}</q-td>
      </template>

      <template #body-cell-due_date="props">
        <q-td :props="props">
          <span>{{ formatDateTime(props.value) }}</span>
          <span v-if="props.row.is_overdue" class="text-negative q-ml-xs">({{ t('finance.daysOverdue', { days: props.row.days_overdue }) }})</span>
        </q-td>
      </template>

      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn
            v-if="authStore.canEdit && props.row.status !== 'completed'"
            flat
            round
            dense
            icon="done" :aria-label="t('jobs.markCompleted')"
            color="positive"
            @click="settle(props.row)"
          />
          <q-btn
            v-if="authStore.canEdit"
            flat
            round
            dense
            icon="edit" :aria-label="t('app.actions.edit')"
            color="primary"
            @click="editing = props.row; dialogOpen = true"
          />
          <q-btn
            v-if="authStore.canEdit"
            flat
            round
            dense
            icon="delete" :aria-label="t('app.actions.delete')"
            color="negative"
            @click="remove(props.row)"
          />
        </q-td>
      </template>
    </DataTable>

    <TransactionDialog
      v-model="dialogOpen"
      :transaction="editing"
      @saved="onTransactionSaved"
    />
  </q-page>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import EcFilters from '@sj-tech-sweden/ui/vue/EcFilters.vue'
import EcMetricCard from '@sj-tech-sweden/ui/vue/EcMetricCard.vue'
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import TransactionDialog from '../components/TransactionDialog.vue'
import DateRange from '../components/DateRange.vue'
import { useAuthStore } from '../stores/auth'
import { useFinanceStore } from '../stores/finance'
import { useJobsStore } from '../stores/jobs'
import { useSettingsStore } from '../stores/settings'
import { normalizeCurrencyCode } from '../constants/currencies'
import { transactionNote } from '../utils/converted-amount'
import { confirm } from '../utils/confirm'
import DataTable from '../components/DataTable.vue'

const $q = useQuasar()
const authStore = useAuthStore()
const store = useFinanceStore()
const jobsStore = useJobsStore()
const settingsStore = useSettingsStore()
const { t } = useI18n()

const dialogOpen = ref(false)
const editing = ref(null)

const filters = reactive({
  status: null,
  transaction_type: null,
  job_id: null,
  customer_name: '',
  from_date: '',
  to_date: '',
  overdue_only: false,
})
const activeFilters = computed(() => Object.values(filters).filter(Boolean).length)

const statusOptions = computed(() => [
  { label: t('finance.statusPending'), value: 'pending' },
  { label: t('finance.statusCompleted'), value: 'completed' },
  { label: t('finance.statusFailed'), value: 'failed' },
  { label: t('finance.statusCancelled'), value: 'cancelled' },
  { label: t('finance.statusRefunded'), value: 'refunded' },
])

const typeOptions = computed(() => [
  { label: t('finance.typeRental'), value: 'rental' },
  { label: t('finance.typeDeposit'), value: 'deposit' },
  { label: t('finance.typePayment'), value: 'payment' },
  { label: t('finance.typeRefund'), value: 'refund' },
  { label: t('finance.typeFee'), value: 'fee' },
  { label: t('finance.typeDiscount'), value: 'discount' },
  { label: t('finance.typeChargeBack'), value: 'charge_back' },
])

const columns = computed(() => [
  { name: 'id', label: 'ID', field: 'id', align: 'left', sortable: true },
  { name: 'transaction_type', label: t('finance.type'), field: 'transaction_type', align: 'left', sortable: true },
  { name: 'status', label: t('finance.status'), field: 'status', align: 'left', sortable: true },
  { name: 'amount', label: t('finance.amount'), field: 'amount', align: 'right', sortable: true },
  { name: 'currency', card: false, label: t('finance.currencyShort'), field: 'currency', align: 'left', sortable: true },
  { name: 'job_code', label: t('finance.job'), field: 'job_code', align: 'left', sortable: true },
  { name: 'customer_name', label: t('finance.customer'), field: 'customer_name', align: 'left', sortable: true },
  { name: 'transaction_date', label: t('finance.transactionDate'), field: 'transaction_date', align: 'left', sortable: true },
  { name: 'due_date', label: t('finance.dueDate'), field: 'due_date', align: 'left', sortable: true },
  { name: 'actions', buttons: 3, label: '', field: 'id', align: 'right' },
])

const jobColumns = computed(() => [
  { name: 'job_code', label: t('finance.job'), field: 'job_code', align: 'left' },
  { name: 'customer_name', label: t('finance.customer'), field: 'customer_name', align: 'left' },
  { name: 'status', label: t('finance.status'), field: 'status', align: 'left' },
  { name: 'requirement_lines', label: t('finance.reqLines'), field: 'requirement_lines', align: 'right' },
  { name: 'completion_percent', label: t('finance.pickPercent'), field: 'completion_percent', align: 'right' },
  { name: 'estimated_value', label: t('finance.projectedValue'), field: 'estimated_value', align: 'right' },
  { name: 'completed_transaction_total', label: t('finance.collected'), field: 'completed_transaction_total', align: 'right' },
])

const summary = computed(() => store.summary || {})
const jobInsights = computed(() => store.jobInsights || {
  jobs_total: 0,
  jobs_active: 0,
  jobs_completed: 0,
  jobs_cancelled: 0,
  projected_total_value: '0.00',
  projected_active_value: '0.00',
  projected_completed_value: '0.00',
  sales_total_value: '0.00',
  sales_paid_value: '0.00',
  sales_unpaid_value: '0.00',
  invoice_paid_jobs: 0,
  invoice_unpaid_jobs: 0,
  transaction_total: '0.00',
  collected_total: '0.00',
  top_jobs: [],
})
const isLoading = computed(() => store.loading || store.summaryLoading || store.jobInsightsLoading)
const jobOptions = computed(() => {
  return (jobsStore.jobs || []).map(job => ({
    label: `${job.job_code}${job.customer_name ? ` - ${job.customer_name}` : ''}`,
    value: job.id,
  }))
})

// The totals are in the currency the server converted them to.
const totalsCurrency = computed(() => normalizeCurrencyCode(summary.value.currency || settingsStore.companyProfile?.currency, 'SEK'))
// The job totals use the same transactions, so the summary knows every missing rate.
const missingRates = computed(() => summary.value.missing_rates || [])

function formatMoney(value, currency) {
  const amount = Number(value || 0)
  const curr = normalizeCurrencyCode(currency || totalsCurrency.value, 'SEK')
  try {
    return new Intl.NumberFormat('sv-SE', {
      style: 'currency',
      currency: curr,
      maximumFractionDigits: 2,
    }).format(amount)
  } catch {
    return new Intl.NumberFormat('sv-SE', {
      style: 'currency',
      currency: 'SEK',
      maximumFractionDigits: 2,
    }).format(amount)
  }
}

function formatDateTime(value) {
  if (!value) return '-'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return '-'
  return dt.toLocaleString(displayLocale())
}

function statusTone(row) {
  if (row.is_overdue) return 'danger'
  if (row.status === 'completed') return 'success'
  if (row.status === 'pending') return 'warning'
  if (row.status === 'failed') return 'danger'
  if (row.status === 'cancelled') return 'neutral'
  if (row.status === 'refunded') return 'info'
  return 'info'
}

function statusLabel(value, isOverdue) {
  if (isOverdue && value !== 'completed') return t('finance.overdue')
  const hit = statusOptions.value.find(item => item.value === value)
  return hit?.label || value || t('finance.unknown')
}

function jobStatusLabel(value) {
  const mapping = {
    draft: t('jobs.statusDraft'),
    confirmed: t('jobs.statusConfirmed'),
    in_progress: t('jobs.statusInProgress'),
    completed: t('jobs.statusCompleted'),
    cancelled: t('jobs.statusCancelled'),
  }
  return mapping[value] || value
}

function typeLabel(value) {
  const hit = typeOptions.value.find(item => item.value === value)
  return hit?.label || value || t('finance.unknown')
}

async function reload() {
  await Promise.all([
    jobsStore.fetchAll(),
    store.fetchSummary(),
    store.fetchJobInsights(),
    store.fetchTransactions({ ...filters }),
  ])
}

async function applyFilters() {
  try {
    await store.fetchTransactions({ ...filters })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || error?.message || t('finance.failedFilterTransactions') })
  }
}

async function resetFilters() {
  filters.status = null
  filters.transaction_type = null
  filters.job_id = null
  filters.customer_name = ''
  filters.from_date = ''
  filters.to_date = ''
  filters.overdue_only = false
  await applyFilters()
}

async function onTransactionSaved() {
  dialogOpen.value = false
  editing.value = null
  try {
    await Promise.all([store.fetchSummary(), store.fetchJobInsights(), store.fetchTransactions({ ...filters })])
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || error?.message || t('finance.failedFilterTransactions') })
  }
}

async function settle(row) {
  try {
    await store.settleTransaction(row.id)
    await Promise.all([store.fetchSummary(), store.fetchJobInsights(), store.fetchTransactions({ ...filters })])
    $q.notify({ type: 'positive', message: t('finance.transactionSettled') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || error?.message || t('finance.failedSettleTransaction') })
  }
}

function remove(row) {
  confirm($q, t, {
    title: t('finance.deleteTransaction'),
    message: t('finance.deleteTransactionPrompt', { id: row.id }),
    okLabel: t('app.actions.delete'),
    danger: true,
  }).onOk(async () => {
    try {
      await store.deleteTransaction(row.id)
      await Promise.all([store.fetchSummary(), store.fetchJobInsights(), store.fetchTransactions({ ...filters })])
      $q.notify({ type: 'positive', message: t('finance.transactionDeleted') })
    } catch (error) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || error?.message || t('finance.failedDeleteTransaction') })
    }
  })
}

onMounted(async () => {
  try {
    await settingsStore.fetchCompanyProfile()
    await reload()
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || error?.message || t('finance.failedLoadFinanceData') })
  }
})
</script>

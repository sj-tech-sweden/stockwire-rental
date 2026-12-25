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
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.pendingAmount') }}</div>
            <div class="ec-metric-value">{{ formatMoney(summary.pending_amount) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.transactionsCount', { count: summary.pending_count }) }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.overdueAmount') }}</div>
            <div class="ec-metric-value ec-text-danger">{{ formatMoney(summary.overdue_amount) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.overdueCount', { count: summary.overdue_count }) }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.completedAmount') }}</div>
            <div class="ec-metric-value ec-text-success">{{ formatMoney(summary.completed_amount) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.completedCount', { count: summary.completed_count }) }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.allTransactions') }}</div>
            <div class="ec-metric-value">{{ summary.total_transactions }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.currentDataset') }}</div>
          </q-card-section>
        </q-card>
      </div>
    </div>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.projectedJobValue') }}</div>
            <div class="ec-metric-value">{{ formatMoney(jobInsights.projected_total_value) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.jobsTotal', { count: jobInsights.jobs_total }) }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.activePipeline') }}</div>
            <div class="ec-metric-value">{{ formatMoney(jobInsights.projected_active_value) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.activeJobsCount', { count: jobInsights.jobs_active }) }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.collectedTransactions') }}</div>
            <div class="ec-metric-value ec-text-success">{{ formatMoney(jobInsights.collected_total) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.fromCompletedTransactions') }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.completedJobsValue') }}</div>
            <div class="ec-metric-value">{{ formatMoney(jobInsights.projected_completed_value) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.completedJobsCount', { count: jobInsights.jobs_completed }) }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.salesPaid') }}</div>
            <div class="ec-metric-value ec-text-success">{{ formatMoney(jobInsights.sales_paid_value) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.paidJobsCount', { count: jobInsights.invoice_paid_jobs }) }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-3">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.salesUnpaid') }}</div>
            <div class="ec-metric-value ec-text-danger">{{ formatMoney(jobInsights.sales_unpaid_value) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.unpaidJobsCount', { count: jobInsights.invoice_unpaid_jobs }) }}</div>
          </q-card-section>
        </q-card>
      </div>
    </div>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-sm-6 col-lg-4">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.warehouseProductsValue') }}</div>
            <div class="ec-metric-value">{{ formatMoney(summary.warehouse_products_value) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.fromProductReplaceCost') }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-4">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.warehouseDevicesValue') }}</div>
            <div class="ec-metric-value">{{ formatMoney(summary.warehouse_devices_value) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.fromDevicePurchasePrice') }}</div>
          </q-card-section>
        </q-card>
      </div>
      <div class="col-12 col-sm-6 col-lg-4">
        <q-card flat bordered class="ec-card">
          <q-card-section>
            <div class="ec-metric-label">{{ t('finance.warehouseTotalValue') }}</div>
            <div class="ec-metric-value">{{ formatMoney(summary.warehouse_total_value) }}</div>
            <div class="text-caption ec-text-muted">{{ t('finance.productsPlusDevices') }}</div>
          </q-card-section>
        </q-card>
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
          :grid="compactGrid"
          :hide-header="compactGrid"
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

      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered class="ec-card">
            <q-card-section class="q-pb-sm">
              <div class="text-subtitle2">{{ props.row.job_code }}</div>
              <div class="text-caption ec-text-muted">{{ props.row.customer_name || '-' }}</div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <div class="row q-col-gutter-sm">
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.status') }}</div>
                  <EcStatusChip
                    :label="jobStatusLabel(props.row.status)"
                    :tone="props.row.status === 'completed' ? 'success' : (props.row.status === 'cancelled' ? 'neutral' : 'info')"
                  />
                </div>
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.reqLines') }}</div>
                  <div class="text-caption">{{ props.row.requirement_lines }}</div>
                </div>
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.pickPercent') }}</div>
                  <div class="text-caption">{{ props.row.completion_percent }}%</div>
                </div>
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.projectedValue') }}</div>
                  <div class="text-caption">{{ formatMoney(props.row.estimated_value) }}</div>
                </div>
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.collected') }}</div>
                  <div class="text-caption">{{ formatMoney(props.row.completed_transaction_total) }}</div>
                </div>
              </div>
            </q-card-section>
          </q-card>
        </div>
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
          <DateField v-model="filters.from_date" :label="t('finance.from')" class="col-12 col-sm-6 col-md-3" />
          <DateField v-model="filters.to_date" :label="t('finance.to')" class="col-12 col-sm-6 col-md-3" />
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
      :grid="compactGrid"
      :hide-header="compactGrid"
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

      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered class="ec-card">
            <q-card-section class="q-pb-sm">
              <div class="row items-center justify-between">
                <div class="text-subtitle2">#{{ props.row.id }}</div>
                <div class="row q-gutter-xs">
                  <EcStatusChip :label="typeLabel(props.row.transaction_type)" tone="info" />
                  <EcStatusChip :label="statusLabel(props.row.status, props.row.is_overdue)" :tone="statusTone(props.row)" />
                </div>
              </div>
              <div class="text-caption ec-text-muted">{{ props.row.customer_name || '-' }} · {{ props.row.job_code || '-' }}</div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <div class="row q-col-gutter-sm">
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.amount') }}</div>
                  <div class="text-caption">{{ formatMoney(props.row.amount, props.row.currency) }}</div>
                  <div v-if="props.row.original_currency" class="text-caption ec-text-muted">{{ transactionNote(t, props.row) }}</div>
                </div>
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.currencyShort') }}</div>
                  <div class="text-caption">{{ props.row.currency || '-' }}</div>
                </div>
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.transactionDate') }}</div>
                  <div class="text-caption">{{ formatDateTime(props.row.transaction_date) }}</div>
                </div>
                <div class="col-6">
                  <div class="text-caption ec-text-muted">{{ t('finance.dueDate') }}</div>
                  <div class="text-caption">
                    {{ formatDateTime(props.row.due_date) }}
                    <span v-if="props.row.is_overdue" class="text-negative">({{ t('finance.daysOverdue', { days: props.row.days_overdue }) }})</span>
                  </div>
                </div>
              </div>
            </q-card-section>
            <q-card-actions v-if="authStore.canEdit" align="right">
              <q-btn
                v-if="props.row.status !== 'completed'"
                flat
                dense
                round
                icon="done" :aria-label="t('jobs.markCompleted')"
                color="positive"
                @click="settle(props.row)"
              />
              <q-btn flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="editing = props.row; dialogOpen = true" />
              <q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="remove(props.row)" />
            </q-card-actions>
          </q-card>
        </div>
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
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import TransactionDialog from '../components/TransactionDialog.vue'
import DateField from '../components/DateField.vue'
import { useAuthStore } from '../stores/auth'
import { useFinanceStore } from '../stores/finance'
import { useJobsStore } from '../stores/jobs'
import { useSettingsStore } from '../stores/settings'
import { normalizeCurrencyCode } from '../constants/currencies'
import { transactionNote } from '../utils/converted-amount'
import { useCompactGrid } from '../composables/useCompactGrid'
import { confirm } from '../utils/confirm'
import DataTable from '../components/DataTable.vue'

const $q = useQuasar()
const authStore = useAuthStore()
const store = useFinanceStore()
const jobsStore = useJobsStore()
const settingsStore = useSettingsStore()
const { t } = useI18n()
const compactGrid = useCompactGrid(1024)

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
  { name: 'currency', label: t('finance.currencyShort'), field: 'currency', align: 'left', sortable: true },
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

<template>
  <div class="q-gutter-md" data-testid="integration-sync-log">
    <div class="text-body2 text-grey-7">{{ t('settings.syncLog.intro') }}</div>

    <div class="row q-col-gutter-md">
      <div v-for="item in summary" :key="item.system" class="col-12 col-sm-6 col-md-4">
        <q-card flat bordered class="q-pa-md cursor-pointer" :class="{ 'bg-blue-1': item.system === system }" @click="toggleSystem(item.system)">
          <div class="text-subtitle2">{{ systemLabel(item.system) }}</div>
          <div class="text-caption">
            {{ t('settings.integrations.twenty.totalSynced') }}: {{ item.success }} ·
            <span :class="item.failed ? 'text-negative' : ''">{{ t('settings.integrations.twenty.totalFailed') }}: {{ item.failed }}</span>
          </div>
          <div class="text-caption text-grey-7">
            {{ t('settings.integrations.twenty.lastSync') }}: {{ formatDate(item.last_success_at) || t('settings.integrations.twenty.never') }}
          </div>
          <div v-if="item.last_failure_at" class="text-caption text-negative">
            {{ t('settings.syncLog.lastFailure') }}: {{ formatDate(item.last_failure_at) }}
          </div>
        </q-card>
      </div>
    </div>

    <div class="row items-center q-gutter-sm wrap">
      <q-select
        v-model="system"
        :options="systemOptions"
        :label="t('settings.syncLog.system')"
        dense outlined emit-value map-options clearable
        style="min-width: 200px"
        data-testid="sync-log-system"
      />
      <q-btn-toggle
        v-model="status"
        :options="statusOptions"
        dense unelevated toggle-color="primary" no-caps
        data-testid="sync-log-status"
      />
      <q-space />
      <q-btn flat dense icon="refresh" :label="t('app.actions.refresh')" :loading="loading" @click="load" />
    </div>

    <EcBanner v-if="error" data-testid="sync-log-error" tone="danger" :text="error" />

    <DataTable
      name="sync-log"
      v-model:pagination="pagination"
      :rows="rows"
      :columns="columns"
      row-key="id"
      dense flat bordered
      :loading="loading"
      :rows-per-page-options="[25, 50, 100]"
      binary-state-sort
      @request="onRequest"
    >
      <template #body-cell-system="props">
        <q-td :props="props">{{ systemLabel(props.row.system) }}</q-td>
      </template>
      <template #body-cell-direction="props">
        <q-td :props="props">{{ directionLabel(props.row.direction) }}</q-td>
      </template>
      <template #body-cell-status="props">
        <q-td :props="props">
          <EcStatusChip :label="statusLabel(props.row.status)" :tone="statusTone(props.row.status)" />
        </q-td>
      </template>
      <template #body-cell-error_message="props">
        <q-td :props="props" class="text-negative" style="white-space: normal; max-width: 360px">{{ props.row.error_message || '' }}</q-td>
      </template>
      <template #no-data>
        <EcEmptyState :text="t('settings.syncLog.empty')" dense />
      </template>
    </DataTable>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import { displayLocale } from '../utils/display-locale'
import { api } from '../boot/axios'
import DataTable from './DataTable.vue'

const { t } = useI18n()

const rows = ref([])
const summary = ref([])
const loading = ref(false)
const error = ref('')
const system = ref(null)
const status = ref(null)
const pagination = ref({ page: 1, rowsPerPage: 25, rowsNumber: 0 })

const KNOWN_SYSTEMS = ['twenty', 'productionplanner', 'eventory', 'partner', 'vendor_catalog', 'fx']

function systemLabel(value) {
  return KNOWN_SYSTEMS.includes(value) ? t(`settings.syncLog.systems.${value}`) : value
}
function directionLabel(value) {
  return ['inbound', 'outbound'].includes(value) ? t(`settings.syncLog.directions.${value}`) : value
}
function statusLabel(value) {
  return ['success', 'failed', 'pending'].includes(value) ? t(`settings.syncLog.statuses.${value}`) : value
}
function statusTone(value) {
  if (value === 'failed') return 'danger'
  if (value === 'success') return 'success'
  return 'neutral'
}
function formatDate(value) {
  return value ? new Date(value).toLocaleString(displayLocale()) : ''
}

const systemOptions = computed(() => {
  const systems = new Set([...KNOWN_SYSTEMS, ...summary.value.map(item => item.system)])
  return [...systems].map(value => ({ label: systemLabel(value), value }))
})
const statusOptions = computed(() => [
  { label: t('common.all'), value: null },
  { label: t('settings.syncLog.statuses.success'), value: 'success' },
  { label: t('settings.syncLog.statuses.failed'), value: 'failed' },
])

const columns = computed(() => [
  { name: 'created_at', label: t('settings.integrations.twenty.logDate'), field: 'created_at', width: 200, align: 'left', format: formatDate },
  { name: 'system', label: t('settings.syncLog.system'), field: 'system', align: 'left' },
  { name: 'direction', label: t('settings.integrations.twenty.logDirection'), field: 'direction', align: 'left' },
  { name: 'entity_type', label: t('settings.integrations.twenty.logEntity'), field: 'entity_type', align: 'left' },
  { name: 'operation', label: t('settings.integrations.twenty.logOperation'), field: 'operation', align: 'left' },
  { name: 'status', label: t('settings.integrations.twenty.logStatus'), field: 'status', align: 'left' },
  { name: 'error_message', label: t('settings.syncLog.error'), field: 'error_message', align: 'left' },
])

function toggleSystem(value) {
  system.value = system.value === value ? null : value
}

// Only the newest request may fill the screen: a slow earlier answer must not replace it.
let latestRequest = 0

async function load() {
  const request = ++latestRequest
  loading.value = true
  error.value = ''
  try {
    const { rowsPerPage, page } = pagination.value
    const params = { skip: (page - 1) * rowsPerPage, limit: rowsPerPage }
    if (system.value) params.system = system.value
    if (status.value) params.status = status.value
    const [log, systems] = await Promise.all([
      api.get('/api/v1/integrations/sync-log', { params }),
      api.get('/api/v1/integrations/sync-log/systems'),
    ])
    if (request !== latestRequest) return
    rows.value = log.data.items
    pagination.value = { ...pagination.value, rowsNumber: log.data.total }
    summary.value = systems.data
  } catch {
    if (request === latestRequest) error.value = t('settings.syncLog.loadFailed')
  } finally {
    if (request === latestRequest) loading.value = false
  }
}

function onRequest({ pagination: next }) {
  pagination.value = { ...pagination.value, page: next.page, rowsPerPage: next.rowsPerPage }
  load()
}

watch([system, status], () => {
  pagination.value = { ...pagination.value, page: 1 }
  load()
})

onMounted(load)
</script>

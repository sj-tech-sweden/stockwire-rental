<template>
  <q-card class="ec-card q-pa-md">
    <div class="row items-center q-mb-sm">
      <div class="text-subtitle1 col">{{ t('settings.offlineQueue.title') }}</div>
      <EcStatusChip
        :label="offlineOnline ? t('settings.offlineQueue.online') : t('settings.offlineQueue.offline')"
        :tone="offlineOnline ? 'success' : 'warning'"
        class="q-mr-sm"
      />
      <q-btn flat dense icon="refresh" :label="t('app.actions.refresh')" @click="loadOfflineQueue" class="q-mr-sm" />
      <q-btn color="primary" dense unelevated icon="cloud_upload" :label="t('settings.offlineQueue.flushNow')" :loading="offlineQueueFlushing" @click="flushOfflineQueueNow" class="q-mr-sm" />
      <q-btn
        color="warning"
        dense
        unelevated
        icon="replay"
        :label="t('settings.offlineQueue.retryFailed')"
        :loading="offlineQueueRetryingFailed"
        :disable="!failedCount"
        @click="retryFailedOfflineQueue"
        class="q-mr-sm"
      />
      <q-btn
        color="deep-orange"
        dense
        unelevated
        icon="rule_folder"
        :label="t('settings.offlineQueue.clearBlocked')"
        :disable="!offlineQueueDeferredIds.length"
        @click="clearBlockedOfflineQueue"
        class="q-mr-sm"
      />
      <q-btn color="negative" dense unelevated icon="delete_sweep" :label="t('settings.offlineQueue.clearAll')" :disable="!offlineQueueRows.length" @click="clearOfflineQueueAll" />
    </div>

    <div class="row items-center q-gutter-xs q-mb-sm">
      <div class="text-caption ec-text-muted q-mr-xs">{{ t('settings.offlineQueue.policy') }}:</div>
      <EcStatusChip :label="t('settings.offlineQueue.policyMerge')" />
      <EcStatusChip :label="t('settings.offlineQueue.policyLww')" tone="info" />
      <EcStatusChip :label="t('settings.offlineQueue.policyGuarded')" tone="warning" />
    </div>

    <div class="text-caption ec-text-muted q-mb-sm">
      Pending operations: {{ offlineQueueRows.length }}
      <span v-if="failedCount"> · Failed pending retry: {{ failedCount }}</span>
      <span v-if="offlineQueueDeferredIds.length"> · Blocked unresolved: {{ offlineQueueDeferredIds.length }}</span>
      <span v-if="offlineQueueLastResult"> · Last flush: {{ offlineQueueLastResult.flushed }} flushed, {{ offlineQueueLastResult.failed }} failed</span>
    </div>

    <DataTable
      name="offline-queue"
      :rows="offlineQueueRows"
      :columns="offlineQueueColumns"
      row-key="id"
      flat
      bordered
      dense
      :pagination="{ rowsPerPage: 50 }"
      :rows-per-page-options="[25, 50, 100, 0]"
      class="q-mb-md"
    >
      <template #body-cell-conflictPolicy="props">
        <q-td :props="props">
          <EcStatusChip
            :label="props.value || t('settings.offlineQueue.defaultPolicy')"
            :tone="props.value === 'merge' ? 'neutral' : props.value === 'guarded' ? 'warning' : 'info'"
          />
        </q-td>
      </template>
      <template #body-cell-status="props">
        <q-td :props="props">
          <EcStatusChip :label="props.value" :tone="props.value === 'failed' ? 'danger' : props.value === 'blocked' ? 'warning' : 'neutral'" />
          <div v-if="props.row.rejected?.detail" class="text-caption text-negative">{{ props.row.rejected.detail }}</div>
        </q-td>
      </template>
      <template #body-cell-createdAt="props">
        <q-td :props="props">{{ formatOfflineDate(props.value) }}</q-td>
      </template>
      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeOfflineQueueRow(props.row)" />
        </q-td>
      </template>
    </DataTable>
  </q-card>
</template>

<script setup>
// Settings > Offline queue: changes waiting to be sent, and retrying them.
import { computed, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { displayLocale } from '../../utils/display-locale'
import { flushQueue } from '../../boot/orbit-sync'
import DataTable from '../DataTable.vue'
import {
  clearQueuedMutations,
  isOnline,
  listQueuedMutations,
  pruneStaleBlockedQueuedMutations,
  removeQueuedMutation,
  retryRejectedMutations,
} from '../../services/offline/orbitSync'

const $q = useQuasar()
const { t } = useI18n()

const offlineQueueRows = ref([])
const offlineQueueFlushing = ref(false)
const offlineQueueRetryingFailed = ref(false)
const offlineQueueLastResult = ref(null)
const offlineQueueFailedIds = ref([])
const offlineQueueDeferredIds = ref([])

const offlineQueueFailedIdSet = computed(() => new Set(offlineQueueFailedIds.value))
const offlineQueueDeferredIdSet = computed(() => new Set(offlineQueueDeferredIds.value))

const failedCount = computed(() => offlineQueueRows.value.filter(row => row.status === 'failed').length)

const offlineQueueColumns = [
  { name: 'method', label: 'Method', field: 'method', align: 'left' },
  { name: 'url', label: 'URL', field: 'url', align: 'left' },
  { name: 'conflictPolicy', label: 'Policy', field: 'conflictPolicy', align: 'left' },
  { name: 'status', label: 'Status', field: 'status', align: 'left' },
  { name: 'createdAt', label: 'Queued At', field: 'createdAt', align: 'left' },
  { name: 'actions', buttons: 1, label: '', field: 'actions', align: 'right' },
]

const offlineOnline = computed(() => isOnline())

function formatOfflineDate(value) {
  if (!value) return '-'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return String(value)
  return parsed.toLocaleString(displayLocale())
}

async function loadOfflineQueue() {
  await pruneStaleBlockedQueuedMutations()
  const rows = await listQueuedMutations()
  const existingIds = new Set(rows.map(row => row.id))
  offlineQueueFailedIds.value = offlineQueueFailedIds.value.filter(id => existingIds.has(id))
  offlineQueueDeferredIds.value = offlineQueueDeferredIds.value.filter(id => existingIds.has(id))
  offlineQueueRows.value = rows.map(row => ({
    ...row,
    status: row.rejected || offlineQueueFailedIdSet.value.has(row.id)
      ? 'failed'
      : row.held
        ? 'waiting'
      : offlineQueueDeferredIdSet.value.has(row.id)
        ? 'blocked'
        : 'pending',
  }))
}

async function removeOfflineQueueRow(row) {
  if (!row?.id) return
  await removeQueuedMutation(row.id)
  offlineQueueFailedIds.value = offlineQueueFailedIds.value.filter(id => id !== row.id)
  offlineQueueDeferredIds.value = offlineQueueDeferredIds.value.filter(id => id !== row.id)
  await loadOfflineQueue()
  $q.notify({ type: 'positive', message: t('settings.offlineQueue.queuedOperationRemoved') })
}

async function clearOfflineQueueAll() {
  await clearQueuedMutations()
  offlineQueueFailedIds.value = []
  offlineQueueDeferredIds.value = []
  await loadOfflineQueue()
  $q.notify({ type: 'positive', message: t('settings.offlineQueue.cleared') })
}

async function clearBlockedOfflineQueue() {
  if (!offlineQueueDeferredIds.value.length) {
    $q.notify({ type: 'info', message: t('settings.offlineQueue.noBlockedToClear') })
    return
  }

  const blockedSet = new Set(offlineQueueDeferredIds.value)
  const rows = await listQueuedMutations()
  const blockedRows = rows.filter(row => blockedSet.has(row.id))
  for (const row of blockedRows) {
    if (!row?.id) continue
    await removeQueuedMutation(row.id)
  }
  offlineQueueDeferredIds.value = []
  offlineQueueFailedIds.value = offlineQueueFailedIds.value.filter(id => !blockedSet.has(id))
  await loadOfflineQueue()
  $q.notify({ type: 'positive', message: t('settings.offlineQueue.clearedBlocked', { count: blockedRows.length }) })
}

// Sends what waits, and says how it went. Without a connection nothing is sent.
async function sendQueue() {
  const result = await flushQueue()
  if (!result) throw new Error(t('settings.offlineQueue.flushFailed'))
  offlineQueueFailedIds.value = result.failedIds || []
  offlineQueueDeferredIds.value = result.deferredIds || []
  offlineQueueLastResult.value = result
  await loadOfflineQueue()
  return result
}

async function flushOfflineQueueNow() {
  offlineQueueFlushing.value = true
  try {
    const result = await sendQueue()
    $q.notify({
      type: (result.failed || result.deferred) ? 'warning' : 'positive',
      message: t('settings.offlineQueue.flushComplete', { flushed: result.flushed, failed: result.failed, blocked: result.deferred || 0, pruned: result.pruned || 0 }),
    })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.message || t('settings.offlineQueue.flushFailed') })
  } finally {
    offlineQueueFlushing.value = false
  }
}

async function retryFailedOfflineQueue() {
  if (!failedCount.value) {
    $q.notify({ type: 'info', message: t('settings.offlineQueue.noFailedToRetry') })
    return
  }

  offlineQueueRetryingFailed.value = true
  try {
    await retryRejectedMutations()
    const result = await sendQueue()
    const failed = result.failed + result.rejected
    $q.notify({ type: failed ? 'warning' : 'positive', message: t('settings.offlineQueue.retryComplete', { flushed: result.flushed, failed }) })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.message || t('settings.offlineQueue.retryFailedMessage') })
  } finally {
    offlineQueueRetryingFailed.value = false
  }
}

onMounted(() => loadOfflineQueue())
</script>

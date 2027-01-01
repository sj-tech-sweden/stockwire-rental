<template>
  <q-page class="q-pa-md ec-page packing-mode">
    <div class="row items-center q-mb-md q-col-gutter-sm">
      <div class="col-auto">
        <q-btn flat round icon="arrow_back" :aria-label="fromJob ? t('warehouse.packing.backToJob') : t('warehouse.packing.back')" @click="goBack" />
      </div>
      <div class="col text-h6">{{ isReturn ? t('returns.checkInTitle') : t('warehouse.packing.title') }}</div>
      <div class="col-auto row q-gutter-sm">
        <q-btn flat color="primary" icon="devices" :label="t('warehouse.packing.openScanPage')" @click="openScanPage" />
        <q-btn flat color="negative" icon="stop_circle" :label="isReturn ? t('returns.closeSession') : t('warehouse.packing.closeSession')" :disable="!sessionId || closing" @click="confirmClose" />
      </div>
    </div>

    <q-inner-loading :showing="packing.loading && !packing.snapshot" />

    <q-card v-if="loadError" class="ec-card q-pa-md">
      <EcEmptyState :text="loadError" dense />
      <q-btn class="q-mt-md" color="primary" unelevated :label="t('warehouse.packing.retry')" @click="start" />
    </q-card>

    <q-card class="ec-card q-pa-md q-mb-md">
      <PackingBoard
        :snapshot="packing.snapshot"
        :connected="connected"
        :pending-count="packing.pendingScans.length"
        :highlight-product-id="lastProductId"
      />
    </q-card>

    <JobCasesCard v-if="!isReturn" :job-id="jobId" class="q-mb-md" />

    <q-card v-if="!isReturn && currentPickList" class="ec-card q-pa-md q-mb-md">
      <PickList
        :pick-list="currentPickList"
        large
        :lightable="authStore.canScan"
        :light-count="packing.lightCount"
        @update:light-count="packing.setLightCount"
      />
    </q-card>

    <q-card v-if="isReturn" class="ec-card q-pa-md q-mb-md">
      <ReturnCheckInPanel :job-id="jobId" :refresh-key="scanCount" />
    </q-card>

    <q-card v-if="waitingForQuantity.length" class="ec-card q-pa-md q-mb-md" flat bordered>
      <div class="text-subtitle2 q-mb-sm">{{ t('bulkStock.waitingForQuantity') }}</div>
      <div class="row q-gutter-sm">
        <q-btn
          v-for="scan in waitingForQuantity"
          :key="scan.scan_id"
          outline
          color="primary"
          icon="pin"
          :label="scan.scan_code"
          @click="answerQuantity(scan)"
        />
      </div>
    </q-card>

    <q-card class="ec-card q-pa-sm packing-mode__scanbar" flat bordered>
      <OpenCaseBar
        v-if="!isReturn"
        class="q-mb-sm"
        :job-id="jobId"
        :stack="openCases.stack.value"
        :offered="openCases.offered.value"
        :opening="openCases.opening.value"
        :disable="!sessionId"
        @open="openCases.open"
        @close="openCases.close"
      />
      <SourceJobBar
        v-if="!isReturn"
        class="q-mb-sm"
        :job-id="jobId"
        :source="sourceJob.source.value"
        :overlaps="sourceJob.overlaps.value"
        :refresh-key="scanCount"
        :disable="!sessionId"
        @choose="sourceJob.choose"
        @move="submitCode"
      />
      <div class="row q-col-gutter-sm items-center no-wrap">
        <div class="col">
          <q-input
            ref="scanInputRef"
            v-model="scanInput"
            dense
            outlined
            autofocus
            :disable="!sessionId"
            :label="t('warehouse.packing.scanLabel')"
            :placeholder="t('warehouse.packing.scanPlaceholder')"
            @keyup.enter="submitTyped"
          />
        </div>
        <div class="col-auto">
          <q-btn unelevated color="primary" icon="qr_code_scanner" :label="t('app.nav.scan')" :disable="!sessionId" @click="captureOpen = true" />
        </div>
      </div>
    </q-card>

    <FieldScanDialog
      v-model="captureOpen"
      :field-label="t('warehouse.packing.scanLabel')"
      @captured="code => submitCode(code)"
    />
    <BulkQuantityDialog
      v-model="bulkPrompt.open"
      v-bind="bulkPrompt.props"
      @submit="bulkPrompt.answer"
      @cancel="bulkPrompt.cancel"
    />
  </q-page>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useRoute, useRouter } from 'vue-router'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import BulkQuantityDialog from '../components/BulkQuantityDialog.vue'
import FieldScanDialog from '../components/FieldScanDialog.vue'
import { useBulkQuantityPrompt } from '../composables/useBulkQuantityPrompt'
import { useOpenCase } from '../composables/useOpenCase'
import { useSourceJob } from '../composables/useSourceJob'
import { needsBulkQuantity, stockForQuantity } from '../utils/bulk-stock'
import { useInventoryStore } from '../stores/inventory'
import PackingBoard from '../components/warehouse/PackingBoard.vue'
import JobCasesCard from '../components/warehouse/JobCasesCard.vue'
import OpenCaseBar from '../components/warehouse/OpenCaseBar.vue'
import PickList from '../components/warehouse/PickList.vue'
import ReturnCheckInPanel from '../components/warehouse/ReturnCheckInPanel.vue'
import SourceJobBar from '../components/warehouse/SourceJobBar.vue'
import { flushQueue } from '../boot/orbit-sync'
import { isRealtimeOpen, reconnectRealtime, subscribeRealtime, subscribeRoom } from '../services/realtime/client'
import { translateScanError, translateScanMessage } from '../utils/scan-messages'
import { useAuthStore } from '../stores/auth'
import { usePackingStore } from '../stores/packing'
import { confirm } from '../utils/confirm'

const PRESENCE_INTERVAL_MS = 20000
const SESSION_KEY = (jobId, mode) => (mode === 'return' ? `sw_return_session_${jobId}` : `sw_packing_session_${jobId}`)

const { t } = useI18n()
const $q = useQuasar()
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const packing = usePackingStore()
const inventoryStore = useInventoryStore()

const jobId = computed(() => Number(route.params.jobId))
// The same multi-scanner session checks gear back in on /check-in/:jobId.
const isReturn = computed(() => route.path.startsWith('/check-in/'))
// Opened from the job page, so going back means back to the job.
const fromJob = computed(() => route.query.from === 'job')
const mode = computed(() => (isReturn.value ? 'return' : 'pack'))
const scanCount = ref(0)
const sessionId = computed(() => packing.snapshot?.session?.id ?? null)
const connected = ref(isRealtimeOpen())
const scanInput = ref('')
const scanInputRef = ref(null)
const captureOpen = ref(false)
const closing = ref(false)
const loadError = ref('')
const lastProductId = ref(null)
const { prompt: bulkPrompt, ask: askBulkQuantity } = useBulkQuantityPrompt()

const openCases = useOpenCase(computed(() => (isReturn.value ? null : jobId.value)), { scan: submitCode })
const sourceJob = useSourceJob(computed(() => (isReturn.value ? null : jobId.value)))

// Bulk-product scans that still need a quantity, e.g. ones taken offline.
const waitingForQuantity = computed(() => packing.snapshot?.waiting_for_quantity || [])

let unsubscribeRoom = null
let unsubscribeRealtime = null
let presenceTimer = null
let releasePickList = null
let releaseLights = null

// The packing store is shared: only a snapshot of this job and mode may drive
// this page, or check-in scans could land in the packing session (as job-out).
function snapshotFitsPage(snapshot) {
  const session = snapshot?.session
  return Boolean(session) && Number(session.job_id) === jobId.value && (session.mode || 'pack') === mode.value
}

async function start() {
  loadError.value = ''
  packing.snapshot = null
  try {
    await packing.openJob(jobId.value, mode.value)
  } catch (error) {
    const cached = window.localStorage.getItem(SESSION_KEY(jobId.value, mode.value))
    if (cached) {
      await packing.loadSnapshot(Number(cached)).catch(() => {})
    }
    if (!snapshotFitsPage(packing.snapshot)) {
      packing.snapshot = null
      loadError.value = translateScanError(t, error, t('warehouse.packing.loadFailed'))
      return
    }
  }
  if (sessionId.value) {
    window.localStorage.setItem(SESSION_KEY(jobId.value, mode.value), String(sessionId.value))
    await packing.refreshPending(sessionId.value)
    void packing.postPresence(sessionId.value)
    if (!isReturn.value) {
      releasePickList?.()
      releaseLights?.()
      releasePickList = packing.followPickList(jobId.value)
      releaseLights = packing.followLights(jobId.value)
    }
  }
}

const currentPickList = computed(() => packing.pickLists[jobId.value] || null)

async function resync() {
  if (!sessionId.value) return
  await packing.loadSnapshot(sessionId.value).catch(() => {})
  await packing.refreshPending(sessionId.value)
  if (!isReturn.value) await Promise.all([packing.refreshPickList(jobId.value), packing.refreshJobCases(jobId.value)])
}

function onRealtime(event) {
  if (event.topic === 'realtime.connected') {
    connected.value = true
    if (event.payload?.reconnected) {
      void flushQueue()
      void resync()
    }
    return
  }
  if (event.topic === 'realtime.disconnected') {
    connected.value = false
    return
  }
  if (event.topic !== 'packing.updated' || Number(event.payload?.job_id) !== jobId.value) return
  const current = Number(packing.snapshot?.session?.version ?? -1)
  if (Number(event.payload?.version ?? 0) > current) {
    void packing.loadSnapshot(sessionId.value).catch(() => {})
  }
}

function onVisibilityChange() {
  if (document.visibilityState !== 'visible') return
  reconnectRealtime()
  void resync()
}

function notifyForResult(result) {
  if (result.duplicate) {
    $q.notify({ type: 'warning', message: t('warehouse.packing.alreadyProcessed'), position: 'top' })
    return
  }
  if (result.result === 'already_packed') {
    $q.notify({ type: 'warning', message: t('warehouse.packing.alreadyPacked'), position: 'top' })
    return
  }
  if (result.result === 'rejected') {
    $q.notify({ type: 'negative', message: translateScanMessage(t, result), position: 'top' })
    return
  }
  scanCount.value += 1
  const code = result.snapshot?.recent_scans?.[0]?.scan_code || ''
  const overPacked = result.warnings?.includes('over_pack')
  if (result.message_params?.from_job) {
    const { case_not_used: caseNotUsed, broken, jobs_overlap: overlap } = result.message_params
    const text = `${code}: ${translateScanMessage(t, result)}`
    $q.notify({
      type: caseNotUsed || broken || overlap || overPacked ? 'warning' : 'positive',
      message: overPacked ? `${text}. ${t('warehouse.packing.overPackWarning')}` : text,
      position: 'top',
    })
    return
  }
  if (overPacked) {
    $q.notify({ type: 'warning', message: t('warehouse.packing.overPackWarning'), position: 'top' })
    return
  }
  if (result.message_params?.case_not_used) {
    $q.notify({ type: 'warning', message: translateScanMessage(t, result), position: 'top' })
    return
  }
  if (result.message_params?.into_case) {
    $q.notify({ type: 'positive', message: t('warehouse.packing.packedInCase', { code, case: result.message_params.into_case }), position: 'top' })
    return
  }
  $q.notify({ type: 'positive', message: isReturn.value ? t('returns.checkedIn', { code }) : t('warehouse.packing.packed', { code }), position: 'top' })
}

// Ask how many units a bulk-product scan is for and send the same scan again.
async function sendQuantity(code, needs, caseFields = {}) {
  const line = (packing.snapshot?.lines || []).find(item => item.product_id === needs.product_id)
  const answer = await askBulkQuantity(
    { ...needs, product_name: needs.product_name || line?.product_name || needs.message_params?.product || code },
    { action: isReturn.value ? 'job_in' : 'job_out', fromJob: caseFields.from_job },
  )
  if (!answer) return null
  return packing.submitScan(sessionId.value, code, { scanId: needs.scan_id, quantity: answer.quantity, owner: answer.owner_crew_id, caseFields: isReturn.value ? caseFields : { ...caseFields, from_job: answer.from_job } })
}

async function answerQuantity(scan) {
  try {
    const line = (packing.snapshot?.lines || []).find(item => item.product_id === scan.product_id)
    const stock = await inventoryStore.fetchProductStock(scan.product_id).catch(() => null)
    const job = (stock?.out_on_jobs || []).find(row => row.job_id === jobId.value)
    // The code of a location means the units there.
    const code = scan.scan_code.trim()
    const bin = isReturn.value ? null : (inventoryStore.zones || []).find(zone => [zone.code, zone.barcode, zone.qr_code].includes(code))
    const here = (stock?.levels || []).find(level => level.zone_id === bin?.id)
    const { owners } = stockForQuantity(here ? { levels: [here] } : stock, isReturn.value ? 'job_in' : 'job_out', job)
    const suggested = Math.min(line?.remaining || 0, here?.on_hand ?? Infinity) || null
    const outcome = await sendQuantity(scan.scan_code, {
      ...scan,
      owners,
      suggested_quantity: suggested,
      on_hand: isReturn.value ? null : stock?.on_hand ?? null,
      out_on_jobs: isReturn.value ? [] : (stock?.out_on_jobs || []).filter(row => row.job_id !== jobId.value),
    }, sourceJob.fields())
    if (outcome?.result) notifyForResult(outcome.result)
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, error.message), position: 'top' })
  }
}

// `caseFields` say which case it goes in, unless the scan opens one.
async function submitCode(code, caseFields = openCases.scanFields()) {
  if (!sessionId.value || !String(code || '').trim()) return null
  try {
    let used = caseFields
    let outcome = await sourceJob.send(code, fromJob => {
      used = { ...caseFields, ...fromJob }
      return packing.submitScan(sessionId.value, code, { caseFields: used })
    })
    if (!outcome.queued && needsBulkQuantity(outcome.result)) {
      outcome = await sendQuantity(code, outcome.result, used)
      if (!outcome) return null
    }
    if (outcome.queued) {
      $q.notify({ type: 'info', message: t('warehouse.packing.savedOffline'), position: 'top' })
      return outcome
    }
    const result = outcome.result
    openCases.noteScanned(result.scanned_case)
    const record = result.snapshot.recent_scans.find(item => item.scan_id === result.scan_id)
    if (record?.product_id) lastProductId.value = record.product_id
    notifyForResult(result)
    return outcome
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, error.message), position: 'top' })
    return null
  }
}

async function submitTyped() {
  const code = scanInput.value
  scanInput.value = ''
  await submitCode(code)
  scanInputRef.value?.focus?.()
}

function confirmClose() {
  confirm($q, t, {
    title: isReturn.value ? t('returns.closeSession') : t('warehouse.packing.closeSession'),
    message: isReturn.value ? t('returns.closeConfirm') : t('warehouse.packing.closeConfirm'),
    okLabel: isReturn.value ? t('returns.closeSession') : t('warehouse.packing.closeSession'),
  }).onOk(async () => {
    closing.value = true
    try {
      await packing.closeSession(sessionId.value)
      window.localStorage.removeItem(SESSION_KEY(jobId.value, mode.value))
      $q.notify({ type: 'positive', message: t('warehouse.packing.closed'), position: 'top' })
      await goBack()
    } catch (error) {
      $q.notify({ type: 'negative', message: translateScanError(t, error, error.message), position: 'top' })
    } finally {
      closing.value = false
    }
  })
}

async function openScanPage() {
  await router.push({ path: '/scan', query: { packingJob: String(jobId.value), packingMode: mode.value } })
}

async function goBack() {
  await router.push({ path: fromJob.value ? `/jobs/${jobId.value}` : '/' })
}

onMounted(async () => {
  await start()
  unsubscribeRoom = subscribeRoom(`job:${jobId.value}`)
  unsubscribeRealtime = subscribeRealtime(onRealtime)
  presenceTimer = setInterval(() => {
    if (sessionId.value) void packing.postPresence(sessionId.value)
  }, PRESENCE_INTERVAL_MS)
  document.addEventListener('visibilitychange', onVisibilityChange)
  window.addEventListener('pageshow', onVisibilityChange)
})

onBeforeUnmount(() => {
  releaseLights?.()
  releaseLights = null
  releasePickList?.()
  releasePickList = null
  if (unsubscribeRoom) unsubscribeRoom()
  if (unsubscribeRealtime) unsubscribeRealtime()
  if (presenceTimer) clearInterval(presenceTimer)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  window.removeEventListener('pageshow', onVisibilityChange)
})
</script>

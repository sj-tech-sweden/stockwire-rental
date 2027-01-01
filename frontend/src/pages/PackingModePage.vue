<template>
  <q-page class="q-pa-md ec-page packing-mode">
    <div class="row items-center q-mb-md q-col-gutter-sm">
      <div class="col-auto">
        <q-btn flat round icon="arrow_back" :aria-label="fromJob ? t('warehouse.packing.backToJob') : t('warehouse.packing.back')" @click="goBack" />
      </div>
      <div class="col text-h6">{{ title }}</div>
      <div class="col-auto row q-gutter-sm">
        <q-btn flat color="primary" icon="devices" :label="t('warehouse.packing.openScanPage')" @click="openScanPage" />
        <q-btn flat color="negative" icon="stop_circle" :label="isReturn ? t('returns.closeSession') : t('warehouse.packing.closeSession')" :disable="!sessionId || openedOffline || closing" @click="confirmClose" />
      </div>
    </div>

    <q-inner-loading :showing="packing.loading && !packing.snapshot" />

    <div v-if="!isReturn" class="q-mb-md">
      <q-btn-toggle
        :model-value="mode"
        :options="modeOptions"
        spread
        no-caps
        unelevated
        toggle-color="primary"
        color="grey-3"
        text-color="grey-9"
        :aria-label="t('warehouse.prepack.modeLabel')"
        @update:model-value="setMode"
      />
      <div class="text-caption text-grey-7 q-mt-xs">{{ t(`warehouse.prepack.modeHint.${mode}`) }}</div>
    </div>

    <q-card v-if="loadError" class="ec-card q-pa-md">
      <EcEmptyState :text="loadError" dense />
      <q-btn class="q-mt-md" color="primary" unelevated :label="t('warehouse.packing.retry')" @click="start" />
    </q-card>

    <q-card class="ec-card q-pa-md q-mb-md">
      <PackingBoard
        :snapshot="sessionId ? packing.snapshot : null"
        :connected="connected"
        :pending-count="packing.pendingScans.length"
        :highlight-product-id="lastProductId"
      />
    </q-card>

    <template v-if="!isReturn">
      <PrepackedCard v-if="mode !== 'load_home'" :job-id="jobId" :loading="mode === 'pack'" class="q-mb-md" @load="code => submitCode(code)" />
      <VehicleLoadsCard v-if="mode !== 'prepack'" :job-id="jobId" :direction="direction" class="q-mb-md" />
      <JobCasesCard v-if="mode !== 'prepack'" :job-id="jobId" class="q-mb-md" />
    </template>

    <q-card v-if="picks && currentPickList" class="ec-card q-pa-md q-mb-md">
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
      <VehicleBar v-if="mode === 'pack' || mode === 'load_home'" class="q-mb-sm" :job-id="jobId" :direction="direction" />
      <div v-if="isReturn" class="q-mb-sm row items-center q-gutter-sm">
        <q-toggle v-model="unloadOnly" :label="t('warehouse.prepack.unloadOnly')" />
        <div class="col text-caption text-grey-7">{{ t('warehouse.prepack.unloadOnlyHint') }}</div>
        <q-btn v-if="prepacking.toUnpack.length" flat no-caps color="primary" icon="unarchive" :label="t('warehouse.prepack.openUnpack')" to="/unpack" />
      </div>
      <OpenCaseBar
        v-if="!isReturn"
        class="q-mb-sm"
        :job-id="jobId"
        :mode="mode"
        :stack="openCases.stack.value"
        :offered="openCases.offered.value"
        :opening="openCases.opening.value"
        :disable="!sessionId"
        @open="openCases.open"
        @close="openCases.close"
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
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useRoute, useRouter } from 'vue-router'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import BulkQuantityDialog from '../components/BulkQuantityDialog.vue'
import FieldScanDialog from '../components/FieldScanDialog.vue'
import { useBulkQuantityPrompt } from '../composables/useBulkQuantityPrompt'
import { useOpenCase } from '../composables/useOpenCase'
import { useTakePrepacked } from '../composables/useTakePrepacked'
import { needsBulkQuantity, stockForQuantity } from '../utils/bulk-stock'
import { useInventoryStore } from '../stores/inventory'
import PackingBoard from '../components/warehouse/PackingBoard.vue'
import JobCasesCard from '../components/warehouse/JobCasesCard.vue'
import OpenCaseBar from '../components/warehouse/OpenCaseBar.vue'
import PickList from '../components/warehouse/PickList.vue'
import PrepackedCard from '../components/warehouse/PrepackedCard.vue'
import ReturnCheckInPanel from '../components/warehouse/ReturnCheckInPanel.vue'
import VehicleBar from '../components/warehouse/VehicleBar.vue'
import VehicleLoadsCard from '../components/warehouse/VehicleLoadsCard.vue'
import { flushQueue } from '../boot/orbit-sync'
import { isOnline } from '../services/offline/orbitSync'
import { isRealtimeOpen, reconnectRealtime, subscribeRealtime, subscribeRoom } from '../services/realtime/client'
import { translateScanError, translateScanMessage } from '../utils/scan-messages'
import { useAuthStore } from '../stores/auth'
import { useJobsStore } from '../stores/jobs'
import { usePackingStore } from '../stores/packing'
import { usePrepackingStore } from '../stores/prepacking'
import { confirm } from '../utils/confirm'
import { countUnits } from '../utils/job-cases'

const PRESENCE_INTERVAL_MS = 20000
const SESSION_KEYS = { pack: 'sw_packing_session', prepack: 'sw_prepack_session', load_home: 'sw_load_home_session', return: 'sw_return_session' }
const SESSION_KEY = (jobId, mode) => `${SESSION_KEYS[mode]}_${jobId}`
const UNLOAD_ONLY_KEY = 'sw_unload_only'

const { t } = useI18n()
const $q = useQuasar()
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const jobsStore = useJobsStore()
const packing = usePackingStore()
const prepacking = usePrepackingStore()
const inventoryStore = useInventoryStore()

const jobId = computed(() => Number(route.params.jobId))
// The same multi-scanner session checks gear back in on /check-in/:jobId.
const isReturn = computed(() => route.path.startsWith('/check-in/'))
// Packing in one step, or in two: ?mode=prepack leaves it in the warehouse, and ?mode=load_home loads
// it at the venue.
const mode = computed(() => {
  if (isReturn.value) return 'return'
  return ['prepack', 'load_home'].includes(route.query.mode) ? route.query.mode : 'pack'
})
const direction = computed(() => (mode.value === 'load_home' ? 'home' : 'out'))
const picks = computed(() => mode.value === 'pack' || mode.value === 'prepack')
const title = computed(() => ({
  return: t('returns.checkInTitle'),
  prepack: t('warehouse.prepack.mode.prepack'),
  load_home: t('warehouse.prepack.mode.load_home'),
}[mode.value] || t('warehouse.packing.title')))
const modeOptions = computed(() => ['prepack', 'pack', 'load_home']
  // There is nothing at the venue before something is out.
  .filter(value => value !== 'load_home' || mode.value === 'load_home' || prepacking.loads[jobId.value]?.entries.length)
  .map(value => ({ value, label: t(`warehouse.prepack.mode.${value}`) })))
const unloadOnly = ref(window.localStorage.getItem(UNLOAD_ONLY_KEY) === '1')
watch(unloadOnly, value => window.localStorage.setItem(UNLOAD_ONLY_KEY, value ? '1' : '0'))

function setMode(value) {
  if (value === mode.value) return
  const { mode: _old, ...query } = route.query
  void router.replace({ path: route.path, query: value === 'pack' ? query : { ...query, mode: value } })
}
// Opened from the job page, so going back means back to the job.
const fromJob = computed(() => route.query.from === 'job')
const scanCount = ref(0)
// The packing store is shared: a session of another job or mode must never take this page's scans.
const sessionId = computed(() => (snapshotFitsPage(packing.snapshot) ? packing.snapshot.session.id : null))
// Opened without a connection: it has a temporary id until the server knows it.
const openedOffline = computed(() => sessionId.value < 0)
const connected = ref(isRealtimeOpen())
const scanInput = ref('')
const scanInputRef = ref(null)
const captureOpen = ref(false)
const closing = ref(false)
const loadError = ref('')
const lastProductId = ref(null)
const { prompt: bulkPrompt, ask: askBulkQuantity } = useBulkQuantityPrompt()

const openCases = useOpenCase(computed(() => (isReturn.value ? null : jobId.value)), { scan: submitCode, mode })
const { needsTake, askTake } = useTakePrepacked()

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
  const known = packing.snapshot?.session
  const jobCode = known?.job_id === jobId.value ? known.job_code : jobsStore.jobs.find(job => job.id === jobId.value)?.job_code
  lastProductId.value = null
  packing.snapshot = null
  stopFollowing()
  const startedMode = mode.value
  try {
    await packing.openJob(jobId.value, startedMode)
  } catch (error) {
    const cached = window.localStorage.getItem(SESSION_KEY(jobId.value, startedMode))
    if (cached) {
      await packing.loadSnapshot(Number(cached)).catch(() => {})
    }
    if (!error?.response && startedMode === mode.value && !sessionId.value) {
      await packing.openJobOffline(jobId.value, startedMode, jobCode)
    }
    if (startedMode === mode.value && !sessionId.value) {
      packing.snapshot = null
      loadError.value = translateScanError(t, error, t('warehouse.packing.loadFailed'))
      return
    }
  }
  if (startedMode !== mode.value) {
    // Another mode was chosen meanwhile, and this answer may have come after that one's.
    if (!sessionId.value) await start()
    return
  }
  if (sessionId.value) {
    if (!openedOffline.value) {
      window.localStorage.setItem(SESSION_KEY(jobId.value, mode.value), String(sessionId.value))
      void packing.postPresence(sessionId.value)
    }
    await packing.refreshPending(sessionId.value)
    if (picks.value) {
      stopFollowing()
      releasePickList = packing.followPickList(jobId.value)
      releaseLights = packing.followLights(jobId.value)
    }
  }
}

function stopFollowing() {
  releaseLights?.()
  releaseLights = null
  releasePickList?.()
  releasePickList = null
}

watch(mode, start)

const currentPickList = computed(() => packing.pickLists[jobId.value] || null)

async function resync() {
  if (!sessionId.value) return
  if (openedOffline.value) {
    if (isOnline()) await start()
  } else await packing.loadSnapshot(sessionId.value).catch(() => {})
  await packing.refreshPending(sessionId.value)
  const lists = [prepacking.refreshFollowed({ jobId: jobId.value })]
  if (isReturn.value) lists.push(prepacking.fetchToUnpack())
  else lists.push(packing.refreshPickList(jobId.value), packing.refreshJobCases(jobId.value))
  await Promise.all(lists)
}

function onRealtime(event) {
  if (event.topic === 'realtime.connected') {
    connected.value = true
    if (event.payload?.reconnected || openedOffline.value) {
      // What waits is sent first, so that the lists that are read after it have it.
      void flushQueue().finally(resync)
    }
    return
  }
  if (event.topic === 'realtime.disconnected') {
    connected.value = false
    return
  }
  if (event.topic !== 'packing.updated' || Number(event.payload?.job_id) !== jobId.value || !sessionId.value) return
  if (openedOffline.value) {
    void start()
    return
  }
  const current = Number(packing.snapshot?.session?.version ?? -1)
  if (Number(event.payload?.version ?? 0) > current) {
    void packing.loadSnapshot(sessionId.value).catch(() => {})
  }
}

// Also when the connection was away too short for the live updates to notice.
function onOnline() {
  void flushQueue().finally(resync)
}

function onVisibilityChange() {
  if (document.visibilityState !== 'visible') return
  reconnectRealtime()
  void resync()
}

const TOLD_IN_FULL = ['case_loaded', 'loaded_home', 'units_loaded_home', 'case_unloaded', 'moved_to_vehicle']

function notifyForResult(result) {
  if (result.duplicate) {
    $q.notify({ type: 'warning', message: t('warehouse.packing.alreadyProcessed'), position: 'top' })
    return
  }
  if (result.result === 'already_packed') {
    $q.notify({ type: 'warning', message: mode.value === 'load_home' ? translateScanMessage(t, result) : t('warehouse.packing.alreadyPacked'), position: 'top' })
    return
  }
  if (result.result === 'rejected') {
    $q.notify({ type: 'negative', message: translateScanMessage(t, result), position: 'top' })
    return
  }
  if (result.warnings?.includes('over_pack')) {
    $q.notify({ type: 'warning', message: t('warehouse.packing.overPackWarning'), position: 'top' })
    return
  }
  scanCount.value += 1
  const code = result.snapshot?.recent_scans?.[0]?.scan_code || ''
  // What stays behind, or where it went, says more than that it was packed.
  if (result.message_params?.left) {
    $q.notify({ type: 'warning', message: translateScanMessage(t, result), position: 'top', timeout: 8000 })
    return
  }
  if (TOLD_IN_FULL.includes(result.message_code)) {
    $q.notify({ type: 'positive', message: translateScanMessage(t, result), position: 'top' })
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
    { action: isReturn.value ? 'job_in' : 'job_out' },
  )
  if (!answer) return null
  return packing.submitScan(sessionId.value, code, { scanId: needs.scan_id, quantity: answer.quantity, owner: answer.owner_crew_id, caseFields })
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
    const outcome = await sendQuantity(scan.scan_code, { ...scan, owners, suggested_quantity: suggested })
    if (outcome?.result) notifyForResult(outcome.result)
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, error.message), position: 'top' })
  }
}

// `caseFields` say which case it goes in, unless the scan opens one.
async function submitCode(code, scanFields = openCases.scanFields()) {
  if (!sessionId.value || !String(code || '').trim()) return null
  const caseFields = {
    ...scanFields,
    ...prepacking.vehicleFields(jobId.value, mode.value),
    ...(isReturn.value && unloadOnly.value ? { unload_only: true } : {}),
  }
  try {
    let outcome = await packing.submitScan(sessionId.value, code, { caseFields })
    if (!outcome.queued && needsBulkQuantity(outcome.result)) {
      outcome = await sendQuantity(code, outcome.result, caseFields)
      if (!outcome) return null
    }
    if (outcome.queued) {
      $q.notify({ type: 'info', message: t('warehouse.packing.savedOffline'), position: 'top' })
      return outcome
    }
    const result = outcome.result
    if (needsTake(result) && !scanFields.take_prepacked) {
      return await askTake(result) ? await submitCode(code, { ...scanFields, take_prepacked: true }) : null
    }
    if (isReturn.value) void prepacking.fetchToUnpack()
    openCases.noteScanned(result)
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

// What a person who says that they are done should know. It never stops them.
const leftBehind = computed(() => {
  if (mode.value === 'pack') {
    const count = countUnits(prepacking.prepacked[jobId.value]?.lines)
    return count ? t('warehouse.prepack.closeLeftToLoad', { count }, count) : ''
  }
  if (mode.value !== 'load_home') return ''
  const count = prepacking.loads[jobId.value]?.left_at_venue || 0
  return count ? t('warehouse.prepack.closeLeftAtVenue', { count }, count) : ''
})

function confirmClose() {
  confirm($q, t, {
    title: isReturn.value ? t('returns.closeSession') : t('warehouse.packing.closeSession'),
    message: [leftBehind.value, isReturn.value ? t('returns.closeConfirm') : t('warehouse.packing.closeConfirm')].filter(Boolean).join(' '),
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
  if (isReturn.value) void prepacking.fetchToUnpack()
  await start()
  unsubscribeRoom = subscribeRoom(`job:${jobId.value}`)
  unsubscribeRealtime = subscribeRealtime(onRealtime)
  presenceTimer = setInterval(() => {
    if (sessionId.value && !openedOffline.value) void packing.postPresence(sessionId.value)
  }, PRESENCE_INTERVAL_MS)
  document.addEventListener('visibilitychange', onVisibilityChange)
  window.addEventListener('pageshow', onVisibilityChange)
  window.addEventListener('online', onOnline)
})

onBeforeUnmount(() => {
  stopFollowing()
  if (unsubscribeRoom) unsubscribeRoom()
  if (unsubscribeRealtime) unsubscribeRealtime()
  if (presenceTimer) clearInterval(presenceTimer)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  window.removeEventListener('pageshow', onVisibilityChange)
  window.removeEventListener('online', onOnline)
})
</script>

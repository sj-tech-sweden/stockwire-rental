<template>
  <div class="display-screen" :class="{ 'display-screen--contrast': options.high_contrast, 'display-screen--large': options.large_type }">
    <div v-if="!token" class="display-pair">
      <div class="display-pair__title">{{ t('warehouse.display.pairTitle') }}</div>
      <img v-if="qrDataUrl" :src="qrDataUrl" class="display-pair__qr" :alt="t('warehouse.display.qrAlt')" />
      <div class="display-pair__code">{{ code || '······' }}</div>
      <div class="display-pair__hint">{{ t('warehouse.display.pairHint') }}</div>
      <div v-if="pairingError" class="display-pair__error">{{ pairingError }}</div>
    </div>

    <template v-else>
      <div class="display-header">
        <div class="display-header__title">
          {{ state?.display?.name || t('warehouse.display.title') }}
          <span v-if="state?.display?.preset_name" class="display-header__preset">· {{ state.display.preset_name }}</span>
        </div>
        <div class="display-header__status">
          <span :class="connected ? 'display-dot display-dot--ok' : 'display-dot display-dot--warn'" />
          {{ connected ? t('warehouse.display.live') : t('warehouse.display.reconnecting') }}
          <span v-if="lastLoadedAt" class="display-header__updated">· {{ t('warehouse.display.updatedAt', { time: lastLoadedAt.toLocaleTimeString(displayLocale()) }) }}</span>
        </div>
      </div>

      <div v-if="loadError" class="display-error">{{ loadError }}</div>

      <div v-if="state?.display?.mode === 'packing'" class="display-body">
        <PackingBoard
          v-if="packingSnapshot"
          :snapshot="packingSnapshot"
          :connected="connected"
          :large-type="options.large_type"
          :high-contrast="options.high_contrast"
        />
        <div v-else class="display-waiting">
          {{ state.job_code ? t('warehouse.display.waitingForPacking', { job: state.job_code }) : t('warehouse.display.noJob') }}
        </div>
      </div>

      <div v-else class="display-body display-body--widgets">
        <div v-if="!widgetLayout.length" class="display-waiting">{{ t('warehouse.display.noWidgets') }}</div>
        <div v-else class="row q-col-gutter-md">
          <div v-for="item in widgetLayout" :key="item.id" :class="SPAN_CLASSES[item.span] || SPAN_CLASSES.compact">
            <component :is="WIDGETS[item.id]" v-bind="widgetProps(item.id)" />
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import QRCode from 'qrcode'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'

import { api } from '../boot/axios'
import CaseAlertsWidget from '../components/warehouse/CaseAlertsWidget.vue'
import CrewAvailabilityWidget from '../components/warehouse/CrewAvailabilityWidget.vue'
import InventoryCountsWidget from '../components/warehouse/InventoryCountsWidget.vue'
import JobsOverviewWidget from '../components/warehouse/JobsOverviewWidget.vue'
import LedSnapshotWidget from '../components/warehouse/LedSnapshotWidget.vue'
import LiveActivityWidget from '../components/warehouse/LiveActivityWidget.vue'
import LowAvailabilityWidget from '../components/warehouse/LowAvailabilityWidget.vue'
import PackingBoard from '../components/warehouse/PackingBoard.vue'
import PackingTodayWidget from '../components/warehouse/PackingTodayWidget.vue'
import ReturnsDueWidget from '../components/warehouse/ReturnsDueWidget.vue'
import ShortagesWidget from '../components/warehouse/ShortagesWidget.vue'
import SystemHealthWidget from '../components/warehouse/SystemHealthWidget.vue'
import ThisWeekWidget from '../components/warehouse/ThisWeekWidget.vue'
import {
  isRealtimeOpen,
  reconnectRealtime,
  subscribeRealtime,
  subscribeRoom,
} from '../services/realtime/client'
import { SPAN_CLASSES, visibleLayout } from '../utils/warehouse-dashboard'

const DISPLAY_TOKEN_KEY = 'sw_display_token'
const DISPLAY_ID_KEY = 'sw_display_id'
const PAIRING_POLL_MS = 3000
const HEARTBEAT_MS = 30000
const RESYNC_MS = 60000
const LOAD_RETRY_MS = 10000
const WAREHOUSE_TOPICS = ['warehouse.', 'warehouse_leds.', 'jobs.', 'inventory.', 'cases.', 'crew.']
const WIDGETS = {
  packing_today: PackingTodayWidget,
  this_week: ThisWeekWidget,
  case_alerts: CaseAlertsWidget,
  returns_due: ReturnsDueWidget,
  shortages: ShortagesWidget,
  live_activity: LiveActivityWidget,
  system_health: SystemHealthWidget,
  inventory_counts: InventoryCountsWidget,
  jobs_overview: JobsOverviewWidget,
  low_availability: LowAvailabilityWidget,
  led_snapshot: LedSnapshotWidget,
  crew_availability: CrewAvailabilityWidget,
}

const { t } = useI18n()

const token = ref(window.localStorage.getItem(DISPLAY_TOKEN_KEY) || '')
const state = ref(null)
const dashboard = ref(null)
const packingSnapshot = ref(null)
const connected = ref(isRealtimeOpen())
const code = ref('')
const qrDataUrl = ref('')
const pairingError = ref('')
const lastLoadedAt = ref(null)
const loadError = ref('')

let pairing = null
let pollTimer = null
let heartbeatTimer = null
let resyncTimer = null
let unsubscribeRealtime = null
let unsubscribeJob = null
let dashboardTimer = null
let retryTimer = null

const options = computed(() => state.value?.display?.options || { high_contrast: false, large_type: false })
// Crew names are only shown on screens that opt in, whatever the preset lists.
const widgetLayout = computed(() => visibleLayout(state.value?.display?.layout || [])
  .filter(item => WIDGETS[item.id])
  .filter(item => item.id !== 'crew_availability' || options.value.show_crew))

function headers() {
  return { 'X-Display-Token': token.value }
}

function widgetProps(id) {
  const value = dashboard.value || {}
  const crew = value.crew || { total: 0, members: [] }
  const led = value.led || { onlineControllers: 0, highlights: [] }
  switch (id) {
    case 'packing_today': return { jobs: value.packing_today || [] }
    case 'this_week': return { jobs: value.this_week || [] }
    case 'case_alerts': return { alerts: value.case_alerts || [] }
    case 'returns_due': return { jobs: value.returns_due || [] }
    case 'shortages': return { items: value.shortages || [] }
    case 'live_activity': return { items: value.live_activity || [] }
    case 'system_health': return { status: value.system_health || 'unknown' }
    case 'inventory_counts': return { counts: value.inventory_counts || {} }
    case 'jobs_overview': return { counts: value.jobs_overview || {} }
    case 'low_availability': return { items: value.low_availability || [] }
    case 'led_snapshot': return { highlights: led.highlights || [], onlineControllers: led.onlineControllers || 0 }
    case 'crew_availability': return { members: crew.members || [], total: crew.total || 0 }
    default: return {}
  }
}

async function startPairing() {
  stopPairing()
  pairingError.value = ''
  try {
    const response = await api.post('/api/v1/displays/pairings')
    pairing = response.data
    code.value = pairing.code
    const link = `${window.location.origin}/displays?code=${pairing.code}`
    qrDataUrl.value = await QRCode.toDataURL(link, { width: 360, margin: 1 })
    pollTimer = setInterval(pollPairing, PAIRING_POLL_MS)
  } catch (error) {
    pairingError.value = error?.response?.data?.detail || t('warehouse.display.pairingFailed')
  }
}

function stopPairing() {
  if (pollTimer) clearInterval(pollTimer)
  pollTimer = null
}

async function pollPairing() {
  if (!pairing) return
  try {
    const response = await api.get(`/api/v1/displays/pairings/${pairing.pairing_id}`, { params: { secret: pairing.secret } })
    if (response.data.status === 'claimed' && response.data.token) {
      stopPairing()
      token.value = response.data.token
      window.localStorage.setItem(DISPLAY_TOKEN_KEY, token.value)
      if (response.data.display_id) window.localStorage.setItem(DISPLAY_ID_KEY, String(response.data.display_id))
      await loadState()
      startSession()
      reconnectRealtime()
    } else if (response.data.status === 'expired') {
      await startPairing()
    }
  } catch {
    // Keep polling; a dropped request is retried on the next tick.
  }
}

// Heartbeats and periodic resyncs run for as long as the display holds a token. They start
// both on load and right after pairing, so a freshly paired screen shows as online.
function startSession() {
  stopSession()
  sendHeartbeat()
  heartbeatTimer = setInterval(sendHeartbeat, HEARTBEAT_MS)
  resyncTimer = setInterval(loadState, RESYNC_MS)
}

function stopSession() {
  if (heartbeatTimer) clearInterval(heartbeatTimer)
  if (resyncTimer) clearInterval(resyncTimer)
  heartbeatTimer = null
  resyncTimer = null
}

function clearPairing() {
  stopSession()
  window.localStorage.removeItem(DISPLAY_TOKEN_KEY)
  window.localStorage.removeItem(DISPLAY_ID_KEY)
  token.value = ''
  state.value = null
  dashboard.value = null
  packingSnapshot.value = null
  if (unsubscribeJob) unsubscribeJob()
  unsubscribeJob = null
  subscribedJobId = null
  void startPairing()
}

async function loadState() {
  if (!token.value) return
  try {
    const response = await api.get('/api/v1/displays/me', { headers: headers() })
    state.value = response.data
    loadError.value = ''
  } catch (error) {
    if (error?.response?.status === 401) {
      clearPairing()
      return
    }
    loadError.value = error?.response
      ? t('warehouse.display.loadFailed', { status: error.response.status })
      : t('warehouse.display.offlineRetry')
    if (!retryTimer) retryTimer = setTimeout(() => { retryTimer = null; void loadState() }, LOAD_RETRY_MS)
    return
  }

  if (state.value.display.mode === 'packing') {
    dashboard.value = null
    const packing = await api.get('/api/v1/displays/me/packing', { headers: headers() }).catch(() => null)
    packingSnapshot.value = packing?.data || null
    syncJobRoom(state.value.display.job_id)
  } else {
    packingSnapshot.value = null
    syncJobRoom(null)
    await loadDashboard()
  }
  lastLoadedAt.value = new Date()
}

async function loadDashboard() {
  const response = await api.get('/api/v1/displays/me/dashboard', { headers: headers() }).catch(() => null)
  if (response) dashboard.value = response.data
}

let subscribedJobId = null

// Re-subscribe only when the assigned job changes; the periodic resync calls this every minute.
function syncJobRoom(jobId) {
  if (jobId === subscribedJobId) return
  if (unsubscribeJob) unsubscribeJob()
  subscribedJobId = jobId || null
  unsubscribeJob = jobId ? subscribeRoom(`job:${jobId}`) : null
}

function scheduleDashboardRefresh() {
  if (dashboardTimer) clearTimeout(dashboardTimer)
  dashboardTimer = setTimeout(() => {
    dashboardTimer = null
    if (state.value?.display?.mode === 'general') void loadDashboard()
  }, 350)
}

function onRealtime(event) {
  const topic = String(event?.topic || '')
  if (topic === 'realtime.connected') {
    connected.value = true
    if (event.payload?.reconnected) void loadState()
    return
  }
  if (topic === 'realtime.disconnected') {
    connected.value = false
    return
  }
  if (topic === 'displays.updated' && Number(event.payload?.id) === Number(window.localStorage.getItem(DISPLAY_ID_KEY))) {
    if (event.payload?.action === 'revoke') {
      clearPairing()
    } else {
      void loadState()
    }
    return
  }
  if (topic === 'packing.updated' && state.value?.display?.mode === 'packing') {
    if (Number(event.payload?.job_id) !== Number(state.value.display.job_id)) return
    if (Number(event.payload?.version || 0) > Number(packingSnapshot.value?.session?.version ?? -1)) {
      void api.get('/api/v1/displays/me/packing', { headers: headers() })
        .then(response => { packingSnapshot.value = response.data || packingSnapshot.value })
        .catch(() => {})
    }
    return
  }
  if (WAREHOUSE_TOPICS.some(prefix => topic.startsWith(prefix)) && state.value?.display?.mode === 'general') {
    scheduleDashboardRefresh()
  }
}

function sendHeartbeat() {
  if (!token.value) return
  api.post('/api/v1/displays/me/heartbeat', null, { headers: headers() }).catch(() => {})
}

function onWake() {
  if (document.visibilityState === 'hidden') return
  reconnectRealtime()
  void loadState()
}

onMounted(async () => {
  unsubscribeRealtime = subscribeRealtime(onRealtime)
  document.addEventListener('visibilitychange', onWake)
  window.addEventListener('pageshow', onWake)
  if (token.value) {
    await loadState()
    startSession()
  } else {
    await startPairing()
  }
})

onBeforeUnmount(() => {
  stopPairing()
  stopSession()
  if (dashboardTimer) clearTimeout(dashboardTimer)
  if (retryTimer) clearTimeout(retryTimer)
  if (unsubscribeRealtime) unsubscribeRealtime()
  if (unsubscribeJob) unsubscribeJob()
  document.removeEventListener('visibilitychange', onWake)
  window.removeEventListener('pageshow', onWake)
})
</script>

<style scoped>
.display-screen {
  min-height: 100vh;
  padding: 24px;
  box-sizing: border-box;
  background: #101418;
  color: #f5f5f5;
  pointer-events: none;
}
.display-screen--contrast {
  background: #000;
}
.display-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}
.display-header__title {
  font-size: 1.8rem;
  font-weight: 700;
}
.display-header__preset {
  font-weight: 400;
  opacity: 0.7;
}
.display-header__updated {
  opacity: 0.6;
}
.display-header__status {
  font-size: 1.1rem;
  opacity: 0.85;
}
.display-dot {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  margin-right: 6px;
}
.display-dot--ok { background: #4caf50; }
.display-dot--warn { background: #ff9800; }
.display-pair {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
}
.display-pair__title {
  font-size: 2.4rem;
  font-weight: 600;
  margin-bottom: 24px;
}
.display-pair__qr {
  width: min(360px, 60vw);
  height: auto;
  background: #fff;
  padding: 12px;
  border-radius: 12px;
}
.display-pair__code {
  font-size: 5rem;
  font-weight: 700;
  letter-spacing: 0.3em;
  margin: 24px 0 12px;
  font-variant-numeric: tabular-nums;
}
.display-pair__hint {
  font-size: 1.4rem;
  opacity: 0.85;
  max-width: 640px;
}
.display-pair__error {
  margin-top: 16px;
  color: #ff8a80;
}
.display-body--widgets :deep(.ec-card) {
  background: #1b2228;
  color: #f5f5f5;
}
.display-error {
  background: #5d1f1f;
  color: #ffd7d7;
  padding: 12px 16px;
  border-radius: 8px;
  margin-bottom: 16px;
  font-size: 1.1rem;
}
.display-waiting {
  font-size: 2rem;
  padding: 80px 0;
  text-align: center;
  opacity: 0.85;
}
.display-screen--large :deep(.ec-empty-state__text) {
  font-size: 1.4rem;
}
</style>

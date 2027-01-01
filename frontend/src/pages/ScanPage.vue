<template>
  <q-page class="scan-page q-pa-md">
    <div class="scan-shell">
      <q-card v-if="packingLink" class="ec-card q-pa-md q-mb-md packing-link-card">
        <div class="row items-center q-col-gutter-sm">
          <div class="col-12 col-md">
            <div class="text-subtitle1">
              <q-icon name="inventory_2" class="q-mr-xs" />{{ t('scan.packingLinkedTo', { job: packingLink.jobCode }) }}<span v-if="sessionModeLabel(packingLink.mode)"> · {{ sessionModeLabel(packingLink.mode) }}</span>
            </div>
            <div class="text-caption text-grey-6">{{ t('scan.packingLinkHint') }}</div>
          </div>
          <div class="col-auto row items-center q-gutter-sm">
            <q-toggle v-model="packingCompact" dense :label="t('scan.packingCompact')" />
            <q-btn flat dense color="primary" icon="swap_horiz" :label="t('scan.packingSwitchJob')" @click="packingPickerOpen = true" />
            <q-btn flat dense color="negative" icon="link_off" :label="t('scan.packingUnlink')" @click="unlinkPacking" />
          </div>
        </div>
        <div v-if="packingLink.mode !== 'return' && modulesStore.isOn('leds')" class="row items-center q-gutter-sm q-mt-sm">
          <span class="text-subtitle2">{{ t('warehouse.packing.lightsLabel') }}</span>
          <PickLightToggle :model-value="packing.lightCount" @update:model-value="packing.setLightCount" />
        </div>
        <PickList v-if="packingLink.mode !== 'return' && linkedPickList" :pick-list="linkedPickList" class="q-mt-sm" />
      </q-card>
      <q-card v-else-if="packing.activeSessions.length" class="ec-card q-pa-md q-mb-md packing-link-card">
        <div class="row items-center q-gutter-sm">
          <div class="col text-subtitle2">{{ t('scan.packingAvailable', { count: packing.activeSessions.length }) }}</div>
          <q-btn flat dense color="primary" icon="link" :label="t('scan.packingFollow')" @click="packingPickerOpen = true" />
        </div>
      </q-card>

      <EcDialog v-model="packingPickerOpen" :title="t('scan.packingPickTitle')" size="sm">
        <q-list>
          <q-item
            v-for="session in packing.activeSessions"
            :key="session.session_id"
            clickable
            @click="linkPackingSession(session); packingPickerOpen = false"
          >
            <q-item-section>
              <q-item-label>{{ session.job_code }}<span v-if="sessionModeLabel(session.mode)"> · {{ sessionModeLabel(session.mode) }}</span></q-item-label>
              <q-item-label caption>{{ t('scan.packingSessionVersion', { version: session.version }) }}</q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-icon v-if="packingLink && packingLink.sessionId === session.session_id" name="check" color="positive" />
            </q-item-section>
          </q-item>
          <EcEmptyState v-if="!packing.activeSessions.length" :text="t('scan.packingNoSession')" dense />
        </q-list>
        <template #actions>
          <q-btn flat :label="t('scan.packingClose')" @click="packingPickerOpen = false" />
        </template>
      </EcDialog>

      <EcDialog v-model="ambiguousScanOpen" :title="t('scan.ambiguousCodeTitle')" size="sm">
        <div class="text-body2">
          {{ t('scan.ambiguousCodeHint', { code: ambiguousScan?.code }) }}
        </div>
        <q-list separator>
          <q-item
            v-for="candidate in ambiguousScan?.candidates || []"
            :key="candidate.device_id"
            clickable
            @click="chooseScanCandidate(candidate)"
          >
            <q-item-section>
              <q-item-label>{{ candidate.asset_tag }}</q-item-label>
              <q-item-label caption>{{ candidate.product_name }}</q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-item-label caption>{{ DEVICE_STATUS_LABEL_KEYS[candidate.status] ? t(DEVICE_STATUS_LABEL_KEYS[candidate.status]) : candidate.status }}</q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
        <template #actions>
          <q-btn flat :label="t('common.cancel')" @click="ambiguousScan = null" />
        </template>
      </EcDialog>

      <q-card class="scanner-card q-pa-lg q-mb-md">
        <ScannerTarget
          class="q-mb-md"
          icon="qr_code_scanner"
          :title="t('scan.title')"
          :subtitle="t('scan.subtitle')"
          :feedback="scannerFeedback"
        />

        <div v-if="!packingCompact" class="row q-mb-md">
          <q-btn-toggle
            :model-value="scanActionGroup"
            toggle-color="primary"
            color="grey-8"
            text-color="grey-2"
            unelevated
            no-caps
            spread
            class="full-width"
            :options="scanActionGroupButtonsDisplay"
            @update:model-value="onScanGroupChanged"
          />
        </div>

        <div v-if="scanActionVariantButtons.length && !packingCompact" class="row q-gutter-sm q-mb-md justify-center">
          <q-btn-toggle
            :model-value="scanAction"
            toggle-color="primary"
            color="grey-9"
            text-color="grey-3"
            unelevated
            no-caps
            :options="scanActionVariantButtons"
            @update:model-value="onScanVariantChanged"
          />
        </div>

        <div class="row items-center justify-center q-gutter-xs q-mb-sm">
          <div class="text-caption ec-text-muted">{{ t('scan.hotkeysHint') }}</div>
          <q-btn
            flat
            dense
            round
            size="sm"
            icon="help_outline" :aria-label="t('scan.showKeyboardShortcuts')"
            color="grey-5"
            @click="showShortcutHelp = true"
          >
            <q-tooltip>{{ t('scan.showKeyboardShortcuts') }}</q-tooltip>
          </q-btn>
        </div>

        <div v-if="scanAction === 'job_out' || scanAction === 'rental_job_out' || scanAction === 'job_in' || scanAction === 'rental_job_in'" class="q-mb-md">
          <div class="step-row">
            <div class="step-item" :class="activeJobCode ? 'step-done' : 'step-active'">
              <span class="step-dot">1</span>
              <span>{{ t('scan.selectJob') }}</span>
            </div>
            <div class="step-line" />
            <div class="step-item" :class="activeJobCode ? 'step-active' : 'step-pending'">
              <span class="step-dot">2</span>
              <span>{{ scanAction === 'rental_job_out' || scanAction === 'rental_job_in' ? t('scan.scanRental') : t('scan.scanDevice') }}</span>
            </div>
          </div>
        </div>

        <div v-if="scanAction === 'assign_component'" class="q-mb-md">
          <div class="step-row">
            <div class="step-item" :class="componentDestinationReady ? 'step-done' : 'step-active'">
              <span class="step-dot">1</span>
              <span>{{ t('scan.selectParentDevice') }}</span>
            </div>
            <div class="step-line" />
            <div class="step-item" :class="componentDestinationReady ? 'step-active' : 'step-pending'">
              <span class="step-dot">2</span>
              <span>{{ t('scan.scanDevices') }}</span>
            </div>
          </div>
        </div>

        <EcBanner v-if="scanAction === 'assign_component' && componentDestinationReady" tone="info" class="q-mb-md">
          {{ t('scan.componentDestinationReady', { device: componentDestinationLabel }) }}
          <q-btn flat dense no-caps class="q-ml-sm" :label="t('scan.changeDestination')" @click="clearComponentDestination" />
          <div class="text-caption q-mt-xs">{{ t('scan.step2ComponentHelp') }}</div>
        </EcBanner>

        <EcBanner v-if="scanAction === 'assign_component' && !componentDestinationReady" tone="warning" :text="t('scan.step1RequiredComponent')" class="q-mb-md" />

        <div v-if="scanAction === 'move'" class="q-mb-md">
          <div class="step-row">
            <div class="step-item" :class="moveDestinationReady ? 'step-done' : 'step-active'">
              <span class="step-dot">1</span>
              <span>{{ t('scan.selectOrScanDestination') }}</span>
            </div>
            <div class="step-line" />
            <div class="step-item" :class="moveDestinationReady ? 'step-active' : 'step-pending'">
              <span class="step-dot">2</span>
              <span>{{ t('scan.scanDevices') }}</span>
            </div>
          </div>
        </div>

        <EcBanner v-if="scanAction === 'move' && moveDestinationReady" tone="info" class="q-mb-md">
          {{ t('scan.destination') }}: {{ moveDestinationLabel }}
          <q-btn flat dense no-caps class="q-ml-sm" :label="t('scan.changeDestination')" @click="clearMoveDestination" />
          <div class="text-caption q-mt-xs">{{ t('scan.step2DestinationHelp') }}</div>
        </EcBanner>

        <EcBanner v-if="scanAction === 'move' && !moveDestinationReady" tone="warning" :text="t('scan.step1RequiredMove')" class="q-mb-md" />

        <EcBanner
          v-if="(scanAction === 'job_out' || scanAction === 'rental_job_out' || scanAction === 'job_in' || scanAction === 'rental_job_in') && activeJobCode"
          tone="success"
          class="q-mb-md"
        >
          {{ t('scan.jobSelected') }}: {{ activeJobCode }}
          <span v-if="activeJobId"> (#{{ activeJobId }})</span>
          <q-btn flat dense no-caps class="q-ml-sm" :label="t('scan.change')" @click="clearActiveJob" />
        </EcBanner>

        <EcBanner
          v-if="scanAction === 'job_in' && globalCheckin"
          tone="info"
          :text="t('scan.step2ScanAndSubmit', { item: t('scan.device').toLowerCase(), submit: scanSubmitLabel })"
          class="q-mb-md"
        />

        <EcBanner
          v-if="(scanAction === 'job_out' || scanAction === 'rental_job_out' || scanAction === 'job_in' || scanAction === 'rental_job_in') && activeJobCode"
          tone="info"
          :text="t('scan.step2ScanAndSubmit', { item: scanAction === 'rental_job_out' ? t('scan.rental').toLowerCase() : t('scan.device').toLowerCase(), submit: scanSubmitLabel })"
          class="q-mb-md"
        />

        <div class="row q-col-gutter-sm q-mb-sm items-end">
          <div class="col-12 col-md-4" v-if="scanAction === 'assign_component'">
            <q-select
              v-model="scanComponentDeviceId"
              :options="componentParentSelectOptions"
              :label="t('scan.orSelectParentDevice')"
              outlined
              dense
              clearable
              emit-value
              map-options
            />
          </div>
          <div class="col-12 col-md-4" v-if="(scanAction === 'job_out' || scanAction === 'rental_job_out') && !activeJobCode">
            <SearchSelect v-model="scanJobId" :options="openJobSelectOptions" data-tour="scan-job-select" :label="t('scan.selectJob')" clearable />
          </div>
          <div class="col-12 col-md-4" v-if="scanAction === 'job_in' && !globalCheckin && !activeJobCode">
            <SearchSelect v-model="scanJobId" :options="intakeJobSelectOptions" :label="t('scan.selectJobWithCheckedOutDevices')" clearable />
          </div>
          <div class="col-12 col-md-4" v-if="scanAction === 'job_in'">
            <q-toggle
              v-model="globalCheckin"
              :label="t('scan.globalCheckInNoJob')"
              color="primary"
              class="q-mb-sm"
              @update:model-value="onGlobalCheckinChanged"
            />
            <q-toggle
              v-model="scanToLocationMode"
              :label="t('scan.scanToLocationMode')"
              class="q-mb-sm"
            />
          </div>
          <div class="col-12 col-md-4" v-if="scanAction === 'rental_job_in' && !activeJobCode">
            <SearchSelect v-model="scanJobId" :options="jobSelectOptions" :label="t('scan.selectJob')" clearable />
          </div>
        </div>

        <div class="row q-gutter-sm q-mb-md justify-center">
          <q-btn-toggle
            v-model="inputMode"
            toggle-color="primary"
            color="grey-9"
            text-color="grey-3"
            unelevated
            no-caps
            :options="inputModeButtons"
            @update:model-value="onInputModeChanged"
          />
        </div>

        <div v-if="inputMode === 'camera'" class="camera-wrap q-mb-md">
          <video ref="videoRef" class="camera-video" playsinline muted />
          <div v-if="cameraError" class="camera-overlay text-negative">{{ cameraError }}</div>
          <div v-else-if="!cameraRunning" class="camera-overlay text-grey-4">{{ t('scan.startingCamera') }}</div>
        </div>

        <div v-if="inputMode === 'nfc'" class="nfc-wrap q-mb-md text-center">
          <q-icon name="nfc" size="44px" :color="nfcRunning ? 'primary' : 'grey-5'" />
          <div class="text-caption q-mt-sm" :class="nfcRunning ? 'text-primary' : 'ec-text-muted'">
            {{ nfcRunning ? t('scan.nfcReady') : nfcError || t('scan.startingNfc') }}
          </div>
        </div>

        <VehicleBar v-if="packsInCases && sessionMode !== 'prepack'" class="q-mb-sm" :job-id="activeJobId" :direction="sessionMode === 'load_home' ? 'home' : 'out'" />
        <OpenCaseBar
          v-if="packsInCases"
          class="q-mb-md"
          :job-id="activeJobId"
          :mode="sessionMode"
          :stack="openCases.stack.value"
          :offered="openCases.offered.value"
          :opening="openCases.opening.value"
          :disable="saving"
          @open="openCases.open"
          @close="openCases.close"
        />

        <q-form @submit.prevent="runScanAction">
          <div class="row q-col-gutter-sm items-end">
            <div class="col-12 col-md-10">
              <q-input
                ref="scanCodeInputRef"
                v-model="scanCode"
                :label="t('scan.scanCode')"
                data-tour="scan-code"
                outlined
                dense
                :placeholder="scanCodePlaceholder"
                @keyup.enter="runScanAction"
              />
            </div>
            <div class="col-12 col-md-2">
              <q-btn color="primary" unelevated icon="qr_code_scanner" :label="scanSubmitLabel" type="submit" :loading="saving" class="full-width scan-submit-btn" />
            </div>
          </div>
        </q-form>

        <ScanMaintenanceActions />

        <ScanLookupCard />

        <LocateDeviceMapDialog v-model="lookupMapOpen" :device="lookupMapDevice" />

        <EcBanner v-if="scanResultMessage" :tone="scanResultSuccess ? 'success' : 'danger'" :text="scanResultMessage" class="q-mt-md" />

        <q-card v-if="scanAction === 'move'" flat bordered class="q-mt-md recent-moves-card">
          <q-card-section class="q-pb-sm">
            <div class="row items-center">
              <div class="text-subtitle2 col">{{ t('scan.recentlyMovedLastFive') }}</div>
              <q-btn
                v-if="recentMovedDevices.length"
                flat
                dense
                no-caps
                icon="clear_all"
                :label="t('scan.clear')"
                @click="recentMovedDevices = []"
              />
            </div>
            <div class="text-caption recent-moves-help">{{ t('scan.recentMovesHelp') }}</div>
          </q-card-section>
          <q-list dense separator>
            <q-item v-for="item in recentMovedDevices" :key="item.id">
              <q-item-section>
                <q-item-label>
                  <span class="text-weight-medium">{{ item.asset_tag }}</span>
                  <span v-if="item.product_name"> · {{ item.product_name }}</span>
                </q-item-label>
                <q-item-label caption>
                  {{ item.destination }} · {{ formatScanTime(item.moved_at) }}
                </q-item-label>
                <q-item-label caption>{{ item.message }}</q-item-label>
              </q-item-section>
            </q-item>
            <EcEmptyState v-if="!recentMovedDevices.length" :text="t('scan.noMovesYet')" dense />
          </q-list>
        </q-card>

        <q-card v-if="scanAction === 'assign_component'" flat bordered class="q-mt-md recent-moves-card">
          <q-card-section class="q-pb-sm">
            <div class="row items-center">
              <div class="text-subtitle2 col">{{ t('scan.recentlyMovedLastFive') }}</div>
              <q-btn v-if="recentMovedDevices.length" flat dense no-caps icon="clear_all" :label="t('scan.clear')" @click="recentMovedDevices = []" />
            </div>
            <div class="text-caption recent-moves-help">{{ t('scan.recentMovesHelp') }}</div>
          </q-card-section>
          <q-list dense separator>
            <q-item v-for="item in recentMovedDevices" :key="item.id">
              <q-item-section>
                <q-item-label>
                  <span class="text-weight-medium">{{ item.asset_tag }}</span>
                  <span v-if="item.product_name"> · {{ item.product_name }}</span>
                </q-item-label>
                <q-item-label caption>
                  {{ item.destination }} · {{ formatScanTime(item.moved_at) }}
                </q-item-label>
                <q-item-label caption>{{ item.message }}</q-item-label>
              </q-item-section>
            </q-item>
            <EcEmptyState v-if="!recentMovedDevices.length" :text="t('scan.noMovesYet')" dense />
          </q-list>
        </q-card>
      </q-card>

      <ScanWorkflowCard />

      <ScanCheckinCard />

      <ScanRentalCard />

      <ShortcutHelpDialog v-model="showShortcutHelp" />
      <BulkQuantityDialog
        v-model="bulkPrompt.open"
        v-bind="bulkPrompt.props"
        @submit="bulkPrompt.answer"
        @cancel="bulkPrompt.cancel"
      />

      <DefectReportDialog
        v-model="defectDialogOpen"
        :device-id="maintenanceTargetDeviceId"
      />
      <ProductLocationMapDialog
        v-model="productLocationMapOpen"
        :product="productLocationMapProduct"
      />
      <LocateDeviceMapDialog
        v-model="checkedOutLocateOpen"
        :device="checkedOutLocateDevice"
      />
    </div>
  </q-page>
</template>

<script setup>
import { groupProductLocations } from '../utils/scan-locations'
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch, provide } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import { useRoute, useRouter } from 'vue-router'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import { DEVICE_STATUSES, useInventoryStore } from '../stores/inventory'
import { useJobsStore } from '../stores/jobs'
import { usePackingStore } from '../stores/packing'
import { usePrepackingStore } from '../stores/prepacking'
import { useWarehouseLedsStore } from '../stores/warehouseLeds'
import { useProductImage } from '../composables/useProductImage'
import { useCameraScanner, useNfcScanner } from '../composables/useScanInputDevices'
import {
  jobDateRange,
  orderJobsForScanOut,
  readScanContext,
  restorableScanContext,
  writeScanContext,
} from '../utils/scan-jobs'
import { translateScanError as translateScanErrorFor, translateScanMessage as translateScanMessageFor } from '../utils/scan-messages'
import { findBulkProductByCode, needsBulkQuantity, stockForQuantity } from '../utils/bulk-stock'
import { isOnline } from '../services/offline/orbitSync'
import { useBulkQuantityPrompt } from '../composables/useBulkQuantityPrompt'
import BulkQuantityDialog from '../components/BulkQuantityDialog.vue'
import ScannerTarget from '../components/ScannerTarget.vue'
import ShortcutHelpDialog from '../components/ShortcutHelpDialog.vue'
import DefectReportDialog from '../components/DefectReportDialog.vue'
import { useStockLevels } from '../composables/useStockLevels'
import ProductLocationMapDialog from '../components/ProductLocationMapDialog.vue'
import LocateDeviceMapDialog from '../components/LocateDeviceMapDialog.vue'
import PickLightToggle from '../components/warehouse/PickLightToggle.vue'
import { useModulesStore } from '../stores/modules'
import OpenCaseBar from '../components/warehouse/OpenCaseBar.vue'
import VehicleBar from '../components/warehouse/VehicleBar.vue'
import PickList from '../components/warehouse/PickList.vue'
import { useOpenCase } from '../composables/useOpenCase'
import { useTakePrepacked } from '../composables/useTakePrepacked'
import { useCaseSuggestionsStore } from '../stores/caseSuggestions'
import { SCAN_PAGE_KEY } from '../components/scan/scanPageContext'
import ScanWorkflowCard from '../components/scan/ScanWorkflowCard.vue'
import ScanCheckinCard from '../components/scan/ScanCheckinCard.vue'
import ScanRentalCard from '../components/scan/ScanRentalCard.vue'
import ScanLookupCard from '../components/scan/ScanLookupCard.vue'
import ScanMaintenanceActions from '../components/scan/ScanMaintenanceActions.vue'
import SearchSelect from '../components/SearchSelect.vue'

const store = useInventoryStore()
const jobsStore = useJobsStore()
const packing = usePackingStore()
const prepacking = usePrepackingStore()
const { needsTake, askTake } = useTakePrepacked()
const { prompt: bulkPrompt, ask: askBulkQuantity } = useBulkQuantityPrompt()
// Scan actions that take a quantity for a bulk (counted) product.
const BULK_SCAN_ACTIONS = ['job_out', 'job_in', 'move']
const warehouseLedsStore = useWarehouseLedsStore()
warehouseLedsStore.ensureLoaded()
const caseSuggestionsStore = useCaseSuggestionsStore()
const $q = useQuasar()
const { t } = useI18n()
const modulesStore = useModulesStore()
const route = useRoute()
const router = useRouter()

const saving = ref(false)

const scanAction = ref('lookup')
const scanCode = ref('')
const scanZoneId = ref(null)
const scanCaseDeviceId = ref(null)
const scanComponentDeviceId = ref(null)
const scanZoneCode = ref('')
const scanJobCode = ref('')
const scanJobId = ref(null)
const globalCheckin = ref(false)
const activeJobCode = ref('')
const PACKING_LINK_KEY = 'sw_packing_link'
const packingLink = ref(readPackingLink())
const linkedPickList = computed(() => (packingLink.value ? packing.pickLists[packingLink.value.jobId] || null : null))
let releasePickList = null
let releaseLinkedLights = null
function followLinkedPickList(link) {
  releasePickList?.()
  releaseLinkedLights?.()
  releasePickList = null
  releaseLinkedLights = null
  if (link && link.mode !== 'return') {
    releasePickList = packing.followPickList(link.jobId)
    releaseLinkedLights = packing.followLights(link.jobId)
  }
}
const packingCompact = ref(false)
const packingPickerOpen = ref(false)
const activeJobId = ref(null)

const scanResultMessage = ref('')
const scanResultSuccess = ref(false)
const scannerFeedback = ref(null) // { type, icon, label, sublabel, thumbnail } | null
const lastLookupCode = ref('')
const lastLookupResult = ref(null)
const { imageUrl: lookupProductImageUrl, fetchImage: fetchLookupProductImage, cleanup: clearLookupProductImage } = useProductImage()
const lastIntakeResult = ref(null)
const recentMovedDevices = ref([])
const workflowDeviceSelections = ref({})

const applyingRouteContext = ref(false)

const scanToLocationMode = ref(false)
const pendingLocationForDevice = ref(null) // { scanCode, assetTag, deviceId } | null
const globalCheckinInitialCount = ref(null)
const globalCheckinInitialByProduct = ref(null)
const globalCheckinDeviceSelections = ref({})

const inputMode = ref('keyboard')
const scanCodeInputRef = ref(null)
const { videoRef, cameraRunning, cameraError, startCameraScan, stopCameraScan } = useCameraScanner({
  t,
  isActive: () => inputMode.value === 'camera',
  isBusy: () => saving.value,
  onCode: scanDetectedCode,
})
const { nfcRunning, nfcError, startNfcScan, stopNfcScan } = useNfcScanner({
  t,
  isBusy: () => saving.value,
  onCode: scanDetectedCode,
})

// A code read by the camera or from an NFC tag is scanned like a typed one.
async function scanDetectedCode(code) {
  scanCode.value = code
  await runScanAction()
}
const showShortcutHelp = ref(false)

const defectDialogOpen = ref(false)

const supportsCamera = computed(() => {
  return typeof navigator !== 'undefined'
    && !!navigator.mediaDevices
    && typeof navigator.mediaDevices.getUserMedia === 'function'
    && typeof window !== 'undefined'
    && typeof window.BarcodeDetector !== 'undefined'
})

const supportsNfc = computed(() => {
  return typeof window !== 'undefined' && typeof window.NDEFReader !== 'undefined'
})

const RENTAL_SCAN_ACTIONS = ['rental_receive', 'rental_job_out', 'rental_job_in', 'rental_return_supplier']

const scanActionGroupButtons = computed(() => [
  { label: t('scan.lookup'), value: 'lookup', icon: 'search' },
  { label: t('scan.move'), value: 'move', icon: 'swap_horiz' },
  { label: t('scan.assignComponent'), value: 'assign_component', icon: 'widgets' },
  { label: t('scan.outtake'), value: 'outtake', icon: 'shopping_cart_checkout' },
  { label: t('scan.intake'), value: 'intake', icon: 'assignment_return' },
  { label: t('scan.rentalOps'), value: 'rental_ops', icon: 'inventory_2' },
])

const scanActionGroupButtonsDisplay = computed(() =>
  $q.screen.lt.sm
    ? scanActionGroupButtons.value.map(({ icon, value, label }) => ({ icon, value, title: label, 'aria-label': label }))
    : scanActionGroupButtons.value
)

const scanActionGroupState = ref({
  outtake: 'job_out',
  intake: 'job_in',
  rental_ops: 'rental_receive',
})

function actionToGroup(action) {
  if (action === 'job_out' || action === 'rental_job_out') return 'outtake'
  if (action === 'job_in' || action === 'rental_job_in') return 'intake'
  if (action === 'rental_receive' || action === 'rental_return_supplier') return 'rental_ops'
  return action
}

function defaultActionForGroup(group) {
  if (group === 'outtake' || group === 'intake' || group === 'rental_ops') {
    return scanActionGroupState.value[group]
  }
  return group
}

const scanActionGroup = computed(() => actionToGroup(scanAction.value))

const scanActionVariantButtons = computed(() => {
  if (scanActionGroup.value === 'outtake') {
    return [
      { label: t('scan.deviceOut'), value: 'job_out', icon: 'shopping_cart_checkout' },
      { label: t('scan.rentalOut'), value: 'rental_job_out', icon: 'local_shipping' },
    ]
  }
  if (scanActionGroup.value === 'intake') {
    return [
      { label: t('scan.deviceIn'), value: 'job_in', icon: 'assignment_return' },
      { label: t('scan.rentalIn'), value: 'rental_job_in', icon: 'assignment_returned' },
    ]
  }
  if (scanActionGroup.value === 'rental_ops') {
    return [
      { label: t('scan.receive'), value: 'rental_receive', icon: 'inventory' },
      { label: t('scan.returnSupplier'), value: 'rental_return_supplier', icon: 'undo' },
    ]
  }
  return []
})

function onScanGroupChanged(group) {
  const nextAction = defaultActionForGroup(group)
  if (scanAction.value === nextAction) return
  scanAction.value = nextAction
  onActionChanged()
}

function onScanVariantChanged(nextAction) {
  if (scanAction.value === nextAction) return
  const group = actionToGroup(nextAction)
  if (group === 'outtake' || group === 'intake' || group === 'rental_ops') {
    scanActionGroupState.value[group] = nextAction
  }
  scanAction.value = nextAction
  onActionChanged()
}

function cycleScanVariant(direction) {
  const variants = scanActionVariantButtons.value
  if (!variants.length) return
  const currentIndex = variants.findIndex((option) => option.value === scanAction.value)
  const fallbackIndex = 0
  const startIndex = currentIndex >= 0 ? currentIndex : fallbackIndex
  const nextIndex = (startIndex + direction + variants.length) % variants.length
  const next = variants[nextIndex]
  if (!next) return
  onScanVariantChanged(next.value)
}

function isEditableElement(target) {
  if (!target || typeof target.closest !== 'function') return false
  const tag = String(target.tagName || '').toLowerCase()
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return true
  if (target.isContentEditable) return true
  return !!target.closest('[contenteditable="true"]')
}

function onGlobalScanHotkey(event) {
  if ((event.key === '?' || (event.key === '/' && event.shiftKey)) && !isEditableElement(event.target)) {
    event.preventDefault()
    showShortcutHelp.value = true
    return
  }

  if (!event.altKey || event.metaKey || event.ctrlKey) return

  if (event.shiftKey && event.key === 'ArrowLeft') {
    event.preventDefault()
    cycleScanVariant(-1)
    return
  }
  if (event.shiftKey && event.key === 'ArrowRight') {
    event.preventDefault()
    cycleScanVariant(1)
    return
  }

  if (event.shiftKey) return
  if (isEditableElement(event.target)) return

  const groupByDigit = {
    '1': 'lookup',
    '2': 'move',
    '3': 'outtake',
    '4': 'intake',
    '5': 'rental_ops',
  }
  const group = groupByDigit[event.key]
  if (!group) return
  event.preventDefault()
  onScanGroupChanged(group)
}

const inputModeButtons = computed(() => {
  const buttons = [{ label: t('scan.keyboard'), value: 'keyboard' }]
  if (supportsCamera.value) buttons.push({ label: t('scan.camera'), value: 'camera' })
  if (supportsNfc.value) buttons.push({ label: 'NFC', value: 'nfc' })
  return buttons
})

const scanSubmitLabel = computed(() => {
  if (scanAction.value === 'move') {
    return moveDestinationReady.value ? t('scan.moveDevice') : t('scan.setDestination')
  }
  if (scanAction.value === 'assign_component') {
    return componentDestinationReady.value ? t('scan.assignAsComponent') : t('scan.selectParentDevice')
  }
  if (scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') {
    return activeJobCode.value ? (scanAction.value === 'rental_job_out' ? t('scan.scanRental') : t('scan.scanDevice')) : t('scan.selectJob')
  }
  if (scanAction.value === 'job_in') {
    if (!activeJobCode.value && !globalCheckin.value) return t('scan.selectJob')
    return t('scan.scanDevice')
  }
  if (scanAction.value === 'rental_job_in') {
    if (!activeJobCode.value) return t('scan.selectJob')
    return t('scan.scanDevice')
  }
  if (scanAction.value === 'rental_receive') return t('scan.receiveRental')
  if (scanAction.value === 'rental_return_supplier') return t('scan.returnRental')
  return t('scan.scan')
})

const scanCodePlaceholder = computed(() => {
  if (scanAction.value === 'move') {
    return moveDestinationReady.value
      ? t('scan.scanDeviceCodePlaceholder')
      : t('scan.scanDestinationFirstPlaceholder')
  }
  if (scanAction.value === 'assign_component') {
    return componentDestinationReady.value
      ? t('scan.scanDeviceCodePlaceholder')
      : t('scan.scanDestinationFirstPlaceholder')
  }
  if ((scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') && !activeJobCode.value) {
    return t('scan.selectScanTypeJobCodeFirst')
  }
  if (scanAction.value === 'job_in' && !globalCheckin.value && !activeJobCode.value) {
    return t('scan.selectScanTypeJobCodeFirst')
  }
  if (scanAction.value === 'rental_job_in' && !activeJobCode.value) {
    return t('scan.selectScanTypeJobCodeFirst')
  }
  if (RENTAL_SCAN_ACTIONS.includes(scanAction.value)) {
    return t('scan.scanRentalSkuOrExternalRef')
  }
  return t('scan.scanDeviceCodePlaceholder')
})

const moveDestinationReady = computed(() => scanAction.value === 'move' && (!!scanZoneId.value || !!scanCaseDeviceId.value))

const moveDestinationLabel = computed(() => {
  if (!moveDestinationReady.value) return t('scan.none')
  if (scanCaseDeviceId.value) {
    const caseDevice = (store.devices || []).find(item => item.id === scanCaseDeviceId.value)
    return caseDevice?.asset_tag ? `${t('scan.case')} ${caseDevice.asset_tag}` : `${t('scan.case')} #${scanCaseDeviceId.value}`
  }
  const zone = zoneById.value.get(scanZoneId.value)
  if (!zone) return `${t('scan.location')} #${scanZoneId.value}`
  return zone.code ? `${zonePathById(zone.id)} (${zone.code})` : zonePathById(zone.id)
})

const componentDestinationReady = computed(() => scanAction.value === 'assign_component' && !!scanComponentDeviceId.value)

const componentDestinationLabel = computed(() => {
  if (!componentDestinationReady.value) return t('scan.none')
  const parent = (store.devices || []).find(item => item.id === scanComponentDeviceId.value)
  return parent?.asset_tag ? `${t('scan.selectParentDevice')}: ${parent.asset_tag}` : `${t('scan.selectParentDevice')} #${scanComponentDeviceId.value}`
})

const maintenanceTargetDeviceId = computed(() => {
  if (scanAction.value === 'lookup') {
    return Number(lastLookupResult.value?.device_id || 0)
  }
  if (scanAction.value === 'job_in') {
    return Number(lastIntakeResult.value?.device_id || 0)
  }
  return 0
})

const componentParentSelectOptions = computed(() => {
  return (store.devices || [])
    .filter((device) => {
      const product = productById.value.get(device.product_id)
      return product && Array.isArray(product.components) && product.components.length > 0
    })
    .sort((a, b) => String(a.asset_tag || '').localeCompare(String(b.asset_tag || '')))
    .map((device) => {
      const product = productById.value.get(device.product_id)
      return {
        label: `${device.asset_tag || `#${device.id}`} · ${product?.name || ''}`,
        value: device.id,
      }
    })
})

const jobSelectOptions = computed(() => {
  return [...jobsStore.jobs]
    .sort((a, b) => {
      const dateA = a.start_date || ''
      const dateB = b.start_date || ''
      return String(dateB).localeCompare(String(dateA))
    })
    .map(job => ({
      label: `${job.job_code}${job.description ? ` · ${job.description}` : ''}`,
      value: job.id,
    }))
})

// Scanning out refuses cancelled and completed jobs, so they are not offered;
// jobs running today come first, then the next ones to start, with dates.
const openJobSelectOptions = computed(() => orderJobsForScanOut(jobsStore.jobs).map(job => ({
  label: [job.job_code, job.description, jobDateRange(job)].filter(Boolean).join(' · '),
  value: job.id,
})))

const pickedByJobId = computed(() => {
  const map = new Map()
  for (const req of jobsStore.requirements) {
    const picked = Number(req.quantity_picked || 0)
    if (picked <= 0) continue
    map.set(req.job_id, Number(map.get(req.job_id) || 0) + picked)
  }
  return map
})

const intakeJobSelectOptions = computed(() => {
  return [...jobsStore.jobs]
    .filter(job => Number(pickedByJobId.value.get(job.id) || 0) > 0)
    .sort((a, b) => {
      const dateA = a.start_date || ''
      const dateB = b.start_date || ''
      return String(dateB).localeCompare(String(dateA))
    })
    .map(job => ({
      label: `${job.job_code} · ${t('scan.pickedCount', { count: pickedByJobId.value.get(job.id) })}`,
      value: job.id,
    }))
})

const zoneByCode = computed(() => {
  const map = new Map()
  for (const zone of store.zones) {
    for (const raw of [zone.code, zone.barcode, zone.qr_code, zone.rfid]) {
      const code = String(raw || '').trim().toUpperCase()
      if (!code) continue
      map.set(code, zone)
    }
  }
  return map
})

const caseDeviceByCode = computed(() => {
  const map = new Map()
  for (const device of store.devices || []) {
    const product = productById.value.get(device.product_id)
    if (!product || product.product_type !== 'case') continue
    for (const raw of [device.asset_tag, device.barcode, device.qr_code, device.rfid, device.serial_number]) {
      const code = String(raw || '').trim().toUpperCase()
      if (!code) continue
      map.set(code, device)
    }
  }
  return map
})

const componentParentByCode = computed(() => {
  const map = new Map()
  for (const device of store.devices || []) {
    const product = productById.value.get(device.product_id)
    if (!product || !Array.isArray(product.components) || !product.components.length) continue
    for (const raw of [device.asset_tag, device.barcode, device.qr_code, device.rfid, device.serial_number]) {
      const code = String(raw || '').trim().toUpperCase()
      if (!code) continue
      map.set(code, device)
    }
  }
  return map
})

const productById = computed(() => {
  const out = new Map()
  for (const product of store.products) out.set(product.id, product)
  return out
})

const zoneById = computed(() => {
  const map = new Map()
  for (const zone of store.zones) map.set(zone.id, zone)
  return map
})

const caseLocationLabel = (assetTag) => t('inventory.infoDialogs.caseLocation', { assetTag })

// Per product: each place its devices or counted units are, with how many are there. When
// scanning out, only devices that can be picked count.
const productLocationsByProduct = computed(() => groupProductLocations(store.devices, {
  pickOnly: scanAction.value === 'job_out',
  pathFor: zonePathById,
  caseLabel: caseLocationLabel,
  stockLevels: store.stockLevels,
}))
useStockLevels()

function productLocations(productId) {
  return productLocationsByProduct.value.get(productId) || []
}

function zonePathById(id) {
  if (!id) return ''
  const zone = zoneById.value.get(id)
  if (!zone) return ''
  const parts = []
  let current = zone
  while (current) {
    parts.unshift(current.name || '')
    current = store.zones.find(z => z.id === current.parent_id)
  }
  return parts.join(' / ')
}

const productLocationMapOpen = ref(false)
const productLocationMapProduct = ref(null)
const lookupMapOpen = ref(false)
const lookupMapDeviceId = ref(null)
const lookupMapDevice = computed(() => store.devices.find(device => device.id === lookupMapDeviceId.value) || null)

const checkedOutLocateOpen = ref(false)
const checkedOutLocateDevice = ref(null)

async function highlightJobBins() {
  if (!activeJobId.value) return
  try {
    const result = await warehouseLedsStore.highlightJob(activeJobId.value)
    $q.notify({ type: 'positive', message: t('warehouseLeds.jobHighlighted', { count: result.bins_highlighted }) })
  } catch (err) {
    $q.notify({ type: 'negative', message: err.response?.data?.detail || err.message })
  }
}

const checkedOutDeviceRows = computed(() => {
  return (store.checkedOutDevices || []).map((device) => ({
    id: device.device_id,
    asset_tag: device.asset_tag,
    serial_number: device.serial_number,
    barcode: device.barcode,
    qr_code: device.qr_code,
    rfid: device.rfid,
    product_id: device.product_id,
    product_name: device.product_name || productById.value.get(device.product_id)?.name || `Product #${device.product_id}`,
    location_name: zonePathById(device.location_zone_id) || device.location_name || zoneById.value.get(device.location_zone_id)?.name || t('scan.unassigned'),
    location_zone_id: device.location_zone_id,
    condition: device.condition || '-',
  }))
})

const activeWorkflowJob = computed(() => {
  if ((scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') && activeJobId.value) {
    return jobsStore.jobs.find(item => item.id === activeJobId.value) || null
  }
  if (scanAction.value === 'job_in' || scanAction.value === 'rental_job_in') {
    if (scanJobId.value) {
      return jobsStore.jobs.find(item => item.id === scanJobId.value) || null
    }
    const normalizedCode = String(scanJobCode.value || '').trim().toUpperCase()
    if (!normalizedCode) return null
    return jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === normalizedCode) || null
  }
  return null
})

let releaseWorkflowPick = null
watch(
  () => (scanAction.value === 'job_out' && activeWorkflowJob.value ? activeWorkflowJob.value.id : null),
  id => {
    releaseWorkflowPick?.()
    releaseWorkflowPick = id ? packing.followPickList(id) : null
  },
  { immediate: true },
)

// A scanned code (serial, barcode, ...) that several devices share: the server
// returns them so the user can say which one it was, and the scan is redone
// with that device's asset tag.
const ambiguousScan = ref(null)
const ambiguousScanOpen = computed({
  get: () => Boolean(ambiguousScan.value),
  set: (open) => { if (!open) ambiguousScan.value = null },
})

function offerScanCandidates(code, candidates) {
  if (!Array.isArray(candidates) || candidates.length < 2) return
  ambiguousScan.value = { code, candidates }
}

async function chooseScanCandidate(candidate) {
  ambiguousScan.value = null
  scanCode.value = candidate.asset_tag
  await runScanAction()
}

const DEVICE_STATUS_LABEL_KEYS = Object.fromEntries(DEVICE_STATUSES.map(item => [item.value, item.labelKey]))

async function loadData() {
  try {
    await Promise.all([
      store.fetchAll(),
      jobsStore.fetchAll(),
      store.fetchAuditLogs(200),
    ])
    await refreshCheckedOutForIntake()
  } catch (error) {
    if (error?.response?.status === 401) {
      scanResultMessage.value = t('scan.sessionExpiredRedirecting')
      scanResultSuccess.value = false
      return
    }
    scanResultMessage.value = t('scan.unableLoadScanData')
    scanResultSuccess.value = false
  }
}

function clearActiveJob() {
  resetActiveJobSelection()
}

function resetActiveJobSelection() {
  activeJobCode.value = ''
  activeJobId.value = null
  scanCode.value = ''
  scanJobCode.value = ''
  scanJobId.value = null
}

function setActiveJob(job, { showMessage = true } = {}) {
  if (!job) return
  const itemLabel = scanAction.value === 'rental_job_out' || scanAction.value === 'rental_job_in'
    ? t('scan.rental').toLowerCase()
    : t('scan.device').toLowerCase()
  activeJobCode.value = job.job_code
  activeJobId.value = job.id
  void caseSuggestionsStore.refreshJob(job.id)
  scanJobId.value = job.id
  scanJobCode.value = job.job_code
  globalCheckin.value = false
  scanCode.value = ''
  workflowDeviceSelections.value = {}
  pendingLocationForDevice.value = null
  if (showMessage) {
    scanResultMessage.value = t('scan.jobSelectedScanCodesNow', { jobCode: job.job_code, item: itemLabel })
    scanResultSuccess.value = true
  }
}

function clearMoveDestination() {
  scanZoneId.value = null
  scanCaseDeviceId.value = null
  scanZoneCode.value = ''
  scanCode.value = ''
  scanResultMessage.value = t('scan.destinationClearedStep1')
  scanResultSuccess.value = true
  focusScanCodeInput()
}

function clearComponentDestination() {
  scanComponentDeviceId.value = null
  scanCode.value = ''
  scanResultMessage.value = t('scan.componentDestinationCleared')
  scanResultSuccess.value = true
  focusScanCodeInput()
}

function focusScanCodeInput() {
  if (inputMode.value !== 'keyboard') return
  nextTick(() => {
    const input = scanCodeInputRef.value
    if (input && typeof input.focus === 'function') {
      input.focus()
    }
  })
}

// ── Tactile feedback ──────────────────────────────────────────────────────────

function haptic(pattern) {
  if (typeof navigator === 'undefined' || typeof navigator.vibrate !== 'function') return
  try {
    navigator.vibrate(pattern === 'success' ? 30 : [40, 30, 40])
  } catch {
    // vibration not supported / blocked — ignore
  }
}

function updateScannerFeedback() {
  const message = scanResultMessage.value
  if (!message) {
    scannerFeedback.value = null
    return
  }
  const ok = scanResultSuccess.value
  const device = lastLookupResult.value?.device_details
  const product = lastLookupResult.value?.product_details
  if (ok && (device || product)) {
    scannerFeedback.value = {
      type: 'success',
      icon: 'check_circle',
      label: device?.asset_tag || product?.name || t('scan.scanSuccess'),
      sublabel: device && product?.name ? product.name : (device?.status || ''),
      thumbnail: lookupProductImageUrl.value || null,
    }
  } else {
    scannerFeedback.value = {
      type: ok ? 'success' : 'error',
      icon: ok ? 'check_circle' : 'error',
      label: ok ? t('scan.scanSuccess') : t('scan.scanFailedShort'),
      sublabel: message,
    }
  }
  haptic(ok ? 'success' : 'error')
}

watch(
  () => [scanResultMessage.value, scanResultSuccess.value, lookupProductImageUrl.value],
  () => updateScannerFeedback(),
)

function firstQueryValue(value) {
  return Array.isArray(value) ? value[0] : value
}

function formatScanTime(value) {
  if (!value) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '-'
  return date.toLocaleTimeString(displayLocale(), { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

function trackRecentMove(response, scannedCode) {
  const assetTag = String(response?.asset_tag || scannedCode || '').trim() || t('scan.unknownDevice')
  const productName = String(response?.product_name || '').trim()
  const message = String(translateScanMessage(response) || t('scan.moved')).trim()
  const destination = moveDestinationLabel.value
  const entry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    moved_at: new Date().toISOString(),
    asset_tag: assetTag,
    product_name: productName,
    destination,
    message,
  }
  recentMovedDevices.value = [entry, ...recentMovedDevices.value].slice(0, 5)
}

function onActionChanged() {
  scanCode.value = ''
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  scannerFeedback.value = null
  workflowDeviceSelections.value = {}
  pendingLocationForDevice.value = null
  scanJobCode.value = ''
  scanJobId.value = null
  globalCheckin.value = false
  scanZoneId.value = null
  scanCaseDeviceId.value = null
  scanComponentDeviceId.value = null
  scanZoneCode.value = ''
  if (scanAction.value !== 'lookup') {
    lastLookupResult.value = null
    clearLookupProductImage()
  }
  if (scanAction.value !== 'job_in') {
    lastIntakeResult.value = null
  }
  if (scanAction.value !== 'job_out' && scanAction.value !== 'rental_job_out' && scanAction.value !== 'job_in' && scanAction.value !== 'rental_job_in') {
    clearActiveJob()
  }
  if (scanAction.value !== 'move' && scanAction.value !== 'assign_component') {
    recentMovedDevices.value = []
  }
  focusScanCodeInput()
}

function onGlobalCheckinChanged(value) {
  if (!value) {
    globalCheckinInitialCount.value = null
    globalCheckinInitialByProduct.value = null
    globalCheckinDeviceSelections.value = {}
    return
  }
  globalCheckinInitialCount.value = null
  globalCheckinInitialByProduct.value = null
  globalCheckinDeviceSelections.value = {} // set by refreshCheckedOutForIntake() watcher after fetch completes
  resetActiveJobSelection()
}

function resolveZoneIdFromCode(value) {
  const normalized = String(value || '').trim().toUpperCase()
  if (!normalized) return null
  return zoneByCode.value.get(normalized)?.id ?? null
}

function resolveCaseDeviceIdFromCode(value) {
  const normalized = String(value || '').trim().toUpperCase()
  if (!normalized) return null
  return caseDeviceByCode.value.get(normalized)?.id ?? null
}

function resolveComponentParentIdFromCode(value) {
  const normalized = String(value || '').trim().toUpperCase()
  if (!normalized) return null
  return componentParentByCode.value.get(normalized)?.id ?? null
}

function selectedOrTypedJob() {
  if (scanJobId.value) {
    return jobsStore.jobs.find(job => job.id === scanJobId.value) || null
  }
  const normalizedCode = String(scanJobCode.value || '').trim().toUpperCase()
  if (!normalizedCode) return null
  return jobsStore.jobs.find(job => String(job.job_code || '').toUpperCase() === normalizedCode) || null
}

function selectedOrTypedJobCode() {
  const job = selectedOrTypedJob()
  return job?.job_code || null
}

async function refreshCheckedOutForIntake() {
  if (scanAction.value === 'job_in') {
    if (globalCheckin.value) {
      await store.fetchCheckedOutDevices()
      // Record initial count on first global check-in fetch so progress can be shown
      if (globalCheckinInitialCount.value === null) {
        globalCheckinInitialCount.value = (store.checkedOutDevices || []).length
        const byProduct = {}
        for (const d of (store.checkedOutDevices || [])) {
          byProduct[d.product_id] = (byProduct[d.product_id] || 0) + 1
        }
        globalCheckinInitialByProduct.value = byProduct
      }
      return
    }
    const jobCode = selectedOrTypedJobCode()
    if (jobCode) {
      await store.fetchCheckedOutDevices(jobCode)
      return
    }
    // In job_in with global check-in disabled and no job selected yet, show all checked-out devices.
    await store.fetchCheckedOutDevices()
    return
  }
  if (scanAction.value === 'rental_job_in') {
    const jobCode = selectedOrTypedJobCode()
    if (jobCode) {
      await store.fetchCheckedOutDevices(jobCode)
    }
    // No jobCode yet and rental_job_in has no useful unscoped list; skip.
    return
  }
  if (scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') {
    const jobCode = activeJobCode.value || selectedOrTypedJobCode()
    if (jobCode) {
      await store.fetchCheckedOutDevices(jobCode)
    }
    // No jobCode known yet: skip unscoped fetch to avoid large response.
    return
  }
  // All other scan actions (lookup, move, assign_component, rental flows, etc.)
  // do not use the checked-out list — return early to avoid unnecessary traffic.
}

function translateScanMessage(response) {
  return translateScanMessageFor(t, response)
}

function translateScanError(error, fallback) {
  return translateScanErrorFor(t, error, fallback)
}

function scanResponseMessage(response, fallbackKey) {
  if (response?.queued) return t('warehouse.packing.savedOffline')
  return translateScanMessage(response) || t(fallbackKey)
}

// Reload the progress of the jobs a scan changed, in the background. The scan
// is already saved; neither the wait nor a failed refresh may hold up the next
// scan or replace its result with an error. Only those jobs' requirements are
// fetched (a case scan-in can return devices from several jobs).
async function refreshJobsQuietly(jobIds = null) {
  try {
    const ids = [...new Set([jobIds].flat().map(Number).filter(id => id > 0))]
    if (!ids.length && activeJobId.value) ids.push(Number(activeJobId.value))
    if (ids.length) await Promise.all(ids.map(id => jobsStore.fetchRequirementsForJob(id)))
    else await jobsStore.fetchAll()
  } catch {
    // realtime jobs.updated or the next load brings progress up to date
  }
}

function maybeSetPendingLocation(response, scanCodeValue, assetTagFallback) {
  if (response.success && scanToLocationMode.value && Number(response.device_id || 0) > 0) {
    pendingLocationForDevice.value = {
      scanCode: scanCodeValue,
      assetTag: assetTagFallback || scanCodeValue,
      deviceId: response.device_id,
    }
  }
}

function readPackingLink() {
  try {
    return JSON.parse(window.localStorage.getItem(PACKING_LINK_KEY) || 'null')
  } catch {
    return null
  }
}

function writePackingLink(value) {
  packingLink.value = value
  if (value) window.localStorage.setItem(PACKING_LINK_KEY, JSON.stringify(value))
  else window.localStorage.removeItem(PACKING_LINK_KEY)
}

function linkPackingSession(session) {
  writePackingLink({ sessionId: session.session_id, jobId: session.job_id, jobCode: session.job_code, mode: session.mode || 'pack' })
  const job = jobsStore.jobs.find(item => item.id === session.job_id)
  if (job) setActiveJob(job, { showMessage: false })
  scanResultMessage.value = t('scan.packingLinked', { jobCode: session.job_code })
  scanResultSuccess.value = true
  followLinkedPickList(packingLink.value)
}

function unlinkPacking() {
  followLinkedPickList(null)
  writePackingLink(null)
  packingCompact.value = false
}

// A packing scan changes devices and job progress on the server, but the
// packing response only carries the packing snapshot. Re-read what this page
// shows, as processScan does for direct scans. A failed refresh must not turn a
// successful pack into an error.
async function refreshAfterPackingScan(jobCode, deviceIds = []) {
  await Promise.allSettled([
    deviceIds.length ? store.refreshDevicesAndProducts(deviceIds) : store.fetchAll(),
    store.fetchCheckedOutDevices(jobCode || null),
    store.fetchNewAuditLogs(100),
    refreshJobsQuietly(packingLink.value?.jobId),
    packing.refreshPickList(packingLink.value?.jobId),
  ])
}

// What the server would answer to a scan without a quantity, from what was last read of the stock.
async function offlineQuantityRequest(product) {
  const stock = await store.fetchProductStock(product.id).catch(() => null)
  const job = (stock?.out_on_jobs || []).find(row => row.job_code === activeJobCode.value)
  return {
    success: false,
    message_code: 'bulk_quantity_required',
    product_id: product.id,
    product_name: product.name,
    ...stockForQuantity(stock || { on_hand: product.on_hand_quantity }, scanAction.value, job),
  }
}

async function submitThroughPacking(code, scanFields = caseScanFields()) {
  const caseFields = { ...vehicleFields(), ...scanFields }
  saving.value = true
  let outcome = null
  // Clear first so an identical result ("Scanned out to job") still shows and vibrates.
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    outcome = await packing.submitScan(packingLink.value.sessionId, code, { caseFields })
    if (!outcome.queued && needsBulkQuantity(outcome.result)) {
      // A bulk product: ask how many and send the same scan again with the quantity.
      const answer = await askBulkQuantity(outcome.result, { action: 'job_out' })
      if (!answer) {
        scanResultMessage.value = t('bulkStock.scanCancelled')
        scanCode.value = ''
        return outcome
      }
      outcome = await packing.submitScan(packingLink.value.sessionId, code, {
        scanId: outcome.result.scan_id,
        quantity: answer.quantity,
        owner: answer.owner_crew_id,
        caseFields,
      })
    }
    if (outcome.queued) {
      scanResultMessage.value = t('warehouse.packing.savedOffline')
      scanResultSuccess.value = true
    } else {
      const result = outcome.result
      if (needsTake(result) && !caseFields.take_prepacked && await askTake(result)) {
        return await submitThroughPacking(code, { ...caseFields, take_prepacked: true })
      }
      if (result.duplicate) scanResultMessage.value = t('scan.packingDuplicate')
      else if (result.result === 'already_packed') scanResultMessage.value = t('scan.packingAlreadyPacked')
      else if (result.result === 'rejected') {
        scanResultMessage.value = translateScanMessage(result)
        offerScanCandidates(code, result.candidates)
      }
      else if (result.warnings.includes('over_pack')) scanResultMessage.value = t('scan.packingOverPack', { message: translateScanMessage(result) })
      else scanResultMessage.value = t('scan.packingPacked', { message: translateScanMessage(result) })
      openCases.noteScanned(result)
      scanResultSuccess.value = result.result === 'packed' && !result.warnings.includes('over_pack')
    }
    scanCode.value = ''
    // In the background, so the next scan doesn't wait for the refresh.
    if (!outcome.queued) void refreshAfterPackingScan(packingLink.value?.jobCode, outcome.result?.device_ids || [])
  } catch (error) {
    const status = error?.response?.status
    const code = error?.response?.data?.message_code
    if (status === 404 || code === 'packing_session_closed' || (status === 409 && /closed/i.test(String(error?.response?.data?.detail || '')))) {
      writePackingLink(null)
      scanResultMessage.value = t('scan.packingSessionEnded')
    } else {
      scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    }
    scanResultSuccess.value = false
  } finally {
    saving.value = false
    focusScanCodeInput()
  }
  return outcome
}

// A packing session takes job-out scans; a check-in (return) session takes job-in scans.
function isPackingJobOut() {
  return Boolean(packingLink.value)
    && scanAction.value === (packingLink.value.mode === 'return' ? 'job_in' : 'job_out')
    && activeJobCode.value === packingLink.value.jobCode
}

// Scans out to the chosen job go in the case that is open on this device.
const packsInCases = computed(() => ['job_out', 'rental_job_out'].includes(scanAction.value) && Number(activeJobId.value) > 0)
// The linked packing session decides if a scan of its job prepacks, loads, or loads at the venue.
const sessionMode = computed(() => (packingLink.value && activeJobCode.value === packingLink.value.jobCode && packingLink.value.mode !== 'return'
  ? packingLink.value.mode || 'pack'
  : 'pack'))
const openCases = useOpenCase(computed(() => (packsInCases.value ? activeJobId.value : null)), { scan: scanToOpenCase, mode: sessionMode })

function sessionModeLabel(mode) {
  if (mode === 'return') return t('returns.checkInTitle')
  return ['prepack', 'load_home'].includes(mode) ? t(`warehouse.prepack.mode.${mode}`) : ''
}

function vehicleFields() {
  return packsInCases.value ? prepacking.vehicleFields(activeJobId.value, sessionMode.value) : {}
}

function caseScanFields() {
  return packsInCases.value ? { ...openCases.scanFields(), ...vehicleFields() } : {}
}

// After a scan out that was sent or saved: show it in its case, and offer to pack in a scanned case.
function noteCaseScan(payload, response) {
  if (!packsInCases.value || !response?.success) return
  openCases.noteScanned(response)
  if (response.queued) {
    void packing.noteQueuedScan(activeJobId.value, payload)
    void prepacking.noteQueuedScan(activeJobId.value, 'pack', payload)
  }
}

// Something that is packed for another job is refused first. After a yes, the scan is sent again.
async function scanOrTake(payload) {
  try {
    return await store.processScan(payload)
  } catch (error) {
    if (!needsTake(error?.response?.data) || !await askTake(error.response.data)) throw error
    return store.processScan({ ...payload, take_prepacked: true })
  }
}

// Opens a case: a normal scan out of the case, that is fine when it is out on the job already.
async function scanToOpenCase(code, caseFields) {
  if (saving.value) return null
  // A linked packing session shows the scan on its other screens too.
  if (packingLink.value && packingLink.value.mode !== 'return' && activeJobCode.value === packingLink.value.jobCode) {
    return submitThroughPacking(code, caseFields)
  }
  saving.value = true
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    const payload = { scan_code: code, action: 'job_out', job_code: activeJobCode.value, ...caseFields, ...vehicleFields() }
    const response = await scanOrTake(payload)
    noteCaseScan(payload, response)
    if (!response.queued) void refreshJobsQuietly(response.affected_job_ids)
    scanResultMessage.value = response.success ? scanResponseMessage(response, 'scan.scanProcessed') : translateScanMessage(response)
    scanResultSuccess.value = !!response.success
    return { queued: Boolean(response.queued), result: response }
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    return null
  } finally {
    saving.value = false
    focusScanCodeInput()
  }
}

async function runScanAction() {
  if (saving.value) return
  const code = String(scanCode.value || '').trim()

  // Intercept: if waiting for a location scan after a job_in check-in, match against zone scan codes
  if (scanToLocationMode.value && pendingLocationForDevice.value && code) {
    const zone = zoneByCode.value.get(String(code).trim().toUpperCase())
    if (!zone) {
      scanResultMessage.value = t('scan.locationScanNotFound')
      scanResultSuccess.value = false
      scanCode.value = ''
      focusScanCodeInput()
      return
    }
    saving.value = true
    scanResultMessage.value = ''
    try {
      await store.processScan({
        scan_code: pendingLocationForDevice.value.scanCode,
        action: 'move',
        zone_id: zone.id,
      })
      const jobCode = activeJobCode.value || selectedOrTypedJobCode()
      // Global check-in refreshes the unscoped list since processScan skips this for move actions.
      // The move is saved already, so a failed refresh is not an error.
      await store.fetchCheckedOutDevices(jobCode || null).catch(() => {})
      scanResultMessage.value = t('scan.deviceMovedToZone', { zone: zonePathById(zone.id) })
      scanResultSuccess.value = true
    } catch (error) {
      scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
      scanResultSuccess.value = false
    } finally {
      pendingLocationForDevice.value = null
      saving.value = false
      scanCode.value = ''
      focusScanCodeInput()
    }
    return
  }

  if (scanAction.value === 'move' && !moveDestinationReady.value) {
    const destinationCode = String(scanZoneCode.value || code || '').trim()
    const resolvedZoneId = resolveZoneIdFromCode(destinationCode)
    const resolvedCaseDeviceId = resolveCaseDeviceIdFromCode(destinationCode)
    if (resolvedCaseDeviceId) {
      scanCaseDeviceId.value = resolvedCaseDeviceId
      scanZoneId.value = null
      scanZoneCode.value = ''
      scanCode.value = ''
      const caseDevice = (store.devices || []).find(item => item.id === resolvedCaseDeviceId)
      scanResultMessage.value = t('scan.destinationSetToCaseStep2', { case: caseDevice?.asset_tag || `#${resolvedCaseDeviceId}` })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
    if (resolvedZoneId) {
      scanZoneId.value = resolvedZoneId
      scanCaseDeviceId.value = null
      scanZoneCode.value = ''
      scanCode.value = ''
      const zone = zoneById.value.get(resolvedZoneId)
      scanResultMessage.value = t('scan.destinationSetToLocationStep2', { location: zonePathById(zone?.id) || `${t('scan.location').toLowerCase()} #${resolvedZoneId}` })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
    scanResultMessage.value = t('scan.step1RequiredSelectDestinationOrScan')
    scanResultSuccess.value = false
    focusScanCodeInput()
    return
  }

  if (scanAction.value === 'assign_component' && !componentDestinationReady.value) {
    const parentId = resolveComponentParentIdFromCode(code)
    if (parentId) {
      scanComponentDeviceId.value = parentId
      scanCode.value = ''
      const parent = (store.devices || []).find(item => item.id === parentId)
      scanResultMessage.value = t('scan.componentDestinationSet', { device: parent?.asset_tag || `#${parentId}` })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
    scanResultMessage.value = t('scan.step1RequiredComponent')
    scanResultSuccess.value = false
    focusScanCodeInput()
    return
  }

  if ((scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') && !activeJobCode.value) {
    let job = selectedOrTypedJob()
    if (!job && code) {
      const normalizedCode = code.toUpperCase()
      job = jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === normalizedCode) || null
    }
    if (!job) {
      scanResultMessage.value = t('scan.selectEnterScanValidJobCodeFirst')
      scanResultSuccess.value = false
      return
    }
    setActiveJob(job, { showMessage: false })
    scanCode.value = ''

    if (!code || code.toUpperCase() === String(job.job_code || '').toUpperCase()) {
      scanResultMessage.value = t('scan.jobSelectedScanCodesNow', { jobCode: job.job_code, item: scanAction.value === 'rental_job_out' ? t('scan.rental').toLowerCase() : t('scan.device').toLowerCase() })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
  }

  if (scanAction.value === 'job_in' && !globalCheckin.value && !activeJobCode.value) {
    let job = selectedOrTypedJob()
    if (!job && code) {
      const normalizedCode = code.toUpperCase()
      job = jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === normalizedCode) || null
    }
    if (!job) {
      scanResultMessage.value = t('scan.selectValidJobForIntakeOrGlobal')
      scanResultSuccess.value = false
      return
    }
    setActiveJob(job, { showMessage: false })
    scanCode.value = ''

    if (!code || code.toUpperCase() === String(job.job_code || '').toUpperCase()) {
      scanResultMessage.value = t('scan.jobSelectedScanCodesNow', { jobCode: job.job_code, item: t('scan.device').toLowerCase() })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
  }

  if (scanAction.value === 'rental_job_in' && !activeJobCode.value) {
    let job = selectedOrTypedJob()
    if (!job && code) {
      const normalizedCode = code.toUpperCase()
      job = jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === normalizedCode) || null
    }
    if (!job) {
      scanResultMessage.value = t('scan.selectValidJobForRentalIntake')
      scanResultSuccess.value = false
      return
    }
    setActiveJob(job, { showMessage: false })
    scanCode.value = ''

    if (!code || code.toUpperCase() === String(job.job_code || '').toUpperCase()) {
      scanResultMessage.value = t('scan.jobSelectedScanCodesNow', { jobCode: job.job_code, item: t('scan.rental').toLowerCase() })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
  }

  if (!code) {
    scanResultMessage.value = RENTAL_SCAN_ACTIONS.includes(scanAction.value)
      ? t('scan.scanOrTypeRentalCodeFirst')
      : t('scan.scanOrTypeDeviceCodeFirst')
    scanResultSuccess.value = false
    focusScanCodeInput()
    return
  }

  if (isPackingJobOut()) {
    await submitThroughPacking(code)
    return
  }

  scanResultMessage.value = ''
  scanResultSuccess.value = false
  saving.value = true
  try {
    const payload = {
      scan_code: code,
      action: scanAction.value,
      zone_id: scanAction.value === 'move' ? scanZoneId.value : null,
      case_device_id: scanAction.value === 'move' ? scanCaseDeviceId.value : null,
      parent_component_device_id: scanAction.value === 'assign_component' ? scanComponentDeviceId.value : null,
      job_code: scanAction.value === 'job_in' && globalCheckin.value
        ? null
        : activeJobCode.value,
      ...caseScanFields(),
    }
    // Offline, the server can't ask how many: ask first for a known bulk product.
    const offlineBulk = !isOnline() && BULK_SCAN_ACTIONS.includes(scanAction.value) ? findBulkProductByCode(store.products, code) : null
    let response = offlineBulk
      ? await offlineQuantityRequest(offlineBulk)
      : await scanOrTake(payload)
    let bulkQuantity = null
    if (needsBulkQuantity(response)) {
      const answer = await askBulkQuantity(response, {
        action: scanAction.value,
        zones: store.zones,
        presetToZoneId: scanAction.value === 'move' ? scanZoneId.value : null,
      })
      if (!answer) {
        scanResultMessage.value = t('bulkStock.scanCancelled')
        scanResultSuccess.value = false
        scanCode.value = ''
        return
      }
      bulkQuantity = answer.quantity
      response = await store.processScan({
        ...payload,
        quantity: answer.quantity,
        from_zone_id: answer.from_zone_id,
        owner_crew_id: answer.owner_crew_id,
        zone_id: answer.zone_id ?? payload.zone_id,
      })
    }
    if (!response.success) offerScanCandidates(code, response.candidates)
    noteCaseScan({ ...payload, quantity: bulkQuantity }, response)
    if (response.success) {
      lastLookupCode.value = response.asset_tag || code
      lastLookupResult.value = response
      if (response.product_details?.id) fetchLookupProductImage(response.product_details.id)
    }
    if (scanAction.value === 'job_in') {
      lastIntakeResult.value = response.success && Number(response.device_id || 0) > 0 ? response : null
      maybeSetPendingLocation(response, code, response.asset_tag)
    }
    if (scanAction.value === 'job_out' || scanAction.value === 'rental_job_out' || scanAction.value === 'job_in' || scanAction.value === 'rental_job_in') {
      void refreshJobsQuietly(response?.affected_job_ids?.length ? response.affected_job_ids : response?.job_id)
    }
    scanResultMessage.value = response.success
      ? scanResponseMessage(response, 'scan.scanProcessed')
      : (translateScanMessage(response) || t('scan.scanFailed'))
    scanResultSuccess.value = !!response.success
    if ((scanAction.value === 'move' || scanAction.value === 'assign_component') && response.success) {
      trackRecentMove(response, code)
    }
    scanCode.value = ''
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    scanResultSuccess.value = false
  } finally {
    saving.value = false
    focusScanCodeInput()
  }
}

function onInputModeChanged() {
  if (inputMode.value === 'camera' && !supportsCamera.value) {
    inputMode.value = 'keyboard'
  }
  if (inputMode.value === 'nfc' && !supportsNfc.value) {
    inputMode.value = 'keyboard'
  }

  if (inputMode.value === 'keyboard') {
    stopCameraScan()
    stopNfcScan()
    focusScanCodeInput()
    return
  }
  if (inputMode.value === 'camera') {
    stopNfcScan()
    startCameraScan()
    return
  }
  stopCameraScan()
  startNfcScan()
}

async function applyRouteContext() {
  const nextAction = String(firstQueryValue(route.query.action) || '').trim()
  const nextJobId = Number(firstQueryValue(route.query.jobId) || 0)
  const nextJobCode = String(firstQueryValue(route.query.jobCode) || '').trim().toUpperCase()
  if (!nextAction && !nextJobId && !nextJobCode) return
  if (applyingRouteContext.value) return

  applyingRouteContext.value = true
  try {
    if (['job_out', 'job_in', 'rental_job_out', 'rental_job_in'].includes(nextAction) && scanAction.value !== nextAction) {
      onScanVariantChanged(nextAction)
    }

    if (['job_out', 'job_in', 'rental_job_out', 'rental_job_in'].includes(scanAction.value)) {
      const job = nextJobId > 0
        ? (jobsStore.jobs.find(item => item.id === nextJobId) || null)
        : jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === nextJobCode) || null
      if (job) {
        setActiveJob(job, { showMessage: false })
      }
    }

    const { action, jobId, jobCode, ...nextQuery } = route.query
    await router.replace({ path: '/scan', query: nextQuery })
  } finally {
    applyingRouteContext.value = false
  }
}

onMounted(async () => {
  if (inputMode.value === 'camera' && !supportsCamera.value) {
    inputMode.value = 'keyboard'
  }
  if (inputMode.value === 'nfc' && !supportsNfc.value) {
    inputMode.value = 'keyboard'
  }
  await loadData()
  await packing.loadActiveSessions()
  // A link to a session that has since closed would fail every job-out scan, so drop it.
  if (packingLink.value && packing.sessionsLoaded && !packing.activeSessions.some(item => item.session_id === packingLink.value.sessionId)) {
    writePackingLink(null)
  }
  const followJobId = Number(firstQueryValue(route.query.packingJob) || 0)
  const followMode = firstQueryValue(route.query.packingMode) || 'pack'
  const session = packing.activeSessions.find(item => item.job_id === followJobId && (item.mode || 'pack') === followMode)
  if (session) linkPackingSession(session)
  else followLinkedPickList(packingLink.value)
  if (typeof window !== 'undefined') {
    window.addEventListener('keydown', onGlobalScanHotkey)
  }
  const linkChoseContext = ['action', 'jobId', 'jobCode'].some(key => firstQueryValue(route.query[key]))
  await applyRouteContext()
  if (!linkChoseContext && !packingLink.value) restoreScanContext()
  scanContextRestored = true
  focusScanCodeInput()
})

// Remember the action and job on this device (see utils/scan-jobs.js). Not
// written until the saved one has been restored, or the initial Lookup would
// overwrite it.
let scanContextRestored = false
function restoreScanContext() {
  const restored = restorableScanContext(readScanContext(), jobsStore.jobs)
  if (!restored) return
  if (restored.action !== scanAction.value) onScanVariantChanged(restored.action)
  if (restored.job) setActiveJob(restored.job, { showMessage: false })
}
watch([scanAction, activeJobId], ([action, jobId]) => {
  if (!scanContextRestored) return
  writeScanContext({ action, jobId: jobId || null })
})

// While Scan follows a packing session, check in like packing mode does so this
// phone shows under "Devices here" on the packing board.
const PACKING_PRESENCE_INTERVAL_MS = 20000
let packingPresenceTimer = null
function stopPackingPresence() {
  if (packingPresenceTimer) clearInterval(packingPresenceTimer)
  packingPresenceTimer = null
}
watch(
  () => packingLink.value?.sessionId || null,
  (sessionId) => {
    stopPackingPresence()
    if (!sessionId) return
    void packing.postPresence(sessionId)
    packingPresenceTimer = setInterval(() => { void packing.postPresence(sessionId) }, PACKING_PRESENCE_INTERVAL_MS)
  },
  { immediate: true },
)

watch([scanAction, globalCheckin, scanJobId, scanJobCode], async () => {
  await refreshCheckedOutForIntake()
})

watch(scanToLocationMode, (enabled) => {
  if (enabled) return
  pendingLocationForDevice.value = null
})

watch(scanZoneId, (value) => {
  if (scanAction.value !== 'move') return
  if (!value) return
  scanCaseDeviceId.value = null
})

watch(scanCaseDeviceId, (value) => {
  if (scanAction.value !== 'move') return
  if (!value) return
  scanZoneId.value = null
})

watch([scanAction, scanJobId], () => {
  if (scanAction.value !== 'job_out' && scanAction.value !== 'rental_job_out' && scanAction.value !== 'job_in' && scanAction.value !== 'rental_job_in') return
  if (activeJobCode.value) return
  if (!scanJobId.value) return
  if (scanAction.value === 'job_in' && globalCheckin.value) return

  const job = jobsStore.jobs.find(item => item.id === scanJobId.value)
  if (!job) return
  setActiveJob(job)
  focusScanCodeInput()
})

watch(
  () => [route.query.action, route.query.jobId, route.query.jobCode],
  async ([nextAction, nextJobId, nextJobCode]) => {
    if (applyingRouteContext.value) return
    if (!nextAction && !nextJobId && !nextJobCode) return
    await applyRouteContext()
  }
)

// The jobs list is fetched asynchronously. A direct /scan?jobId=... link can be
// processed before it arrives, so resolve the active job again once jobs load
// and fetch its case suggestions.
watch(
  () => jobsStore.jobs,
  () => {
    if (activeJobId.value) return
    if (!['job_out', 'job_in', 'rental_job_out', 'rental_job_in'].includes(scanAction.value)) return
    const jobId = Number(firstQueryValue(route.query.jobId) || scanJobId.value || 0)
    const code = String(firstQueryValue(route.query.jobCode) || scanJobCode.value || '').trim().toUpperCase()
    const job = jobsStore.jobs.find(item => (
      jobId > 0 ? item.id === jobId : Boolean(code) && String(item.job_code || '').toUpperCase() === code
    ))
    if (job) setActiveJob(job, { showMessage: false })
  }
)

onBeforeUnmount(() => {
  releaseWorkflowPick?.()
  releaseWorkflowPick = null
  releaseLinkedLights?.()
  releaseLinkedLights = null
  releasePickList?.()
  releasePickList = null
  if (typeof window !== 'undefined') {
    window.removeEventListener('keydown', onGlobalScanHotkey)
  }
  stopCameraScan()
  stopNfcScan()
  stopPackingPresence()
  clearLookupProductImage()
})

// The cards in components/scan/ read and change this page state.
provide(SCAN_PAGE_KEY, {
  DEVICE_STATUS_LABEL_KEYS,
  RENTAL_SCAN_ACTIONS,
  activeJobCode,
  activeJobId,
  activeWorkflowJob,
  caseLocationLabel,
  caseScanFields,
  checkedOutDeviceRows,
  checkedOutLocateDevice,
  checkedOutLocateOpen,
  defectDialogOpen,
  focusScanCodeInput,
  formatScanTime,
  globalCheckin,
  globalCheckinDeviceSelections,
  globalCheckinInitialByProduct,
  globalCheckinInitialCount,
  highlightJobBins,
  isPackingJobOut,
  lastIntakeResult,
  lastLookupCode,
  lastLookupResult,
  lookupMapDeviceId,
  lookupMapOpen,
  lookupProductImageUrl,
  maybeSetPendingLocation,
  noteCaseScan,
  packingCompact,
  pendingLocationForDevice,
  productById,
  productLocationMapOpen,
  productLocationMapProduct,
  productLocations,
  refreshJobsQuietly,
  runScanAction,
  saving,
  scanAction,
  scanCode,
  scanResponseMessage,
  scanResultMessage,
  scanResultSuccess,
  scanToLocationMode,
  selectedOrTypedJobCode,
  submitThroughPacking,
  translateScanError,
  translateScanMessage,
  workflowDeviceSelections,
  zoneById,
  zonePathById,
})
</script>

<style scoped>
.scan-page {
  background: radial-gradient(1100px 420px at 8% -20%, rgba(63, 135, 63, 0.26), transparent),
    radial-gradient(900px 440px at 100% 0%, rgba(24, 34, 40, 0.28), transparent);
}

/* The scanner itself reads best at a moderate width, but the job pick list
   has many columns (and a device picker) that were cut off at 1100px on a
   PC. Let the shell grow and keep only the scanner cards at 1100px. */
.scan-shell {
  max-width: 1600px;
  margin: 0 auto;
}

.scan-shell > .scanner-card,
.scan-shell > .packing-link-card {
  max-width: 1100px;
  margin-left: auto;
  margin-right: auto;
}

.scanner-card {
  border: 1px solid rgba(63, 135, 63, 0.26);
  border-radius: 18px;
}

.step-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
}

.step-item {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.step-dot {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
}

.step-active {
  color: var(--ec-text-brand);
}

.step-active .step-dot {
  background: var(--ec-primary);
  color: #fff;
}

.step-done {
  color: #22c55e;
}

.step-done .step-dot {
  background: #22c55e;
  color: #fff;
}

.step-pending {
  color: var(--ec-text-secondary);
}

.step-pending .step-dot {
  background: #4b5563;
  color: #fff;
}

.step-line {
  width: 56px;
  height: 2px;
  background: rgba(63, 135, 63, 0.4);
}

.camera-wrap {
  position: relative;
  border: 1px solid rgba(63, 135, 63, 0.36);
  border-radius: 12px;
  overflow: hidden;
  background: #000;
}

.camera-video {
  width: 100%;
  height: 260px;
  object-fit: cover;
}

.camera-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.45);
}

.nfc-wrap {
  border: 1px dashed rgba(63, 135, 63, 0.42);
  border-radius: 12px;
  padding: 20px;
  background: rgba(63, 135, 63, 0.07);
}

.recent-moves-card {
  background: var(--scan-panel-bg, rgba(255, 255, 255, 0.96));
  color: var(--scan-panel-text, #111827);
}

.recent-moves-help {
  color: var(--scan-panel-caption, #4b5563);
}

.recent-moves-card :deep(.q-item__label) {
  color: var(--scan-panel-text, #111827);
}

.recent-moves-card :deep(.q-item__label--caption) {
  color: var(--scan-panel-caption, #4b5563);
}

:global(body.body--light) {
  --scan-lookup-bg: rgba(255, 255, 255, 0.95);
  --scan-lookup-label: #4b5563;
  --scan-lookup-value: #111827;
  --scan-panel-bg: rgba(255, 255, 255, 0.96);
  --scan-panel-text: #111827;
  --scan-panel-caption: #4b5563;
}

:global(body.body--dark) {
  --scan-lookup-bg: rgba(15, 21, 26, 0.65);
  --scan-lookup-label: #9ca3af;
  --scan-lookup-value: #e5e7eb;
  --scan-panel-bg: rgba(15, 21, 26, 0.78);
  --scan-panel-text: #e5e7eb;
  --scan-panel-caption: #c7d2df;
}

/* Tactile sizing — touch targets >= 64px for primary actions */
.scan-submit-btn {
  min-height: 64px;
  font-size: 1rem;
}

.scan-shell .q-btn-toggle .q-btn {
  min-height: 64px;
}

.scan-shell .q-toggle {
  min-height: 56px;
}
</style>

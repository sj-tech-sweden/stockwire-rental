<template>
  <q-card class="ec-card">
    <q-card-section class="row items-center justify-between q-col-gutter-sm">
      <div class="col">
        <div class="text-h6">{{ t('quotes.title') }}</div>
      </div>
      <div class="col-auto row items-center q-gutter-sm" v-if="authStore.canEdit">
        <AutoSaveStatus :session-key="quoteKey" />
        <q-btn flat dense round size="sm" icon="undo" color="primary" :disable="!nextUndo" @click="requestUndo">
          <q-tooltip v-if="nextUndo">{{ t('autosave.undo') }}: {{ nextUndo.summary }}</q-tooltip>
        </q-btn>
        <q-btn flat dense round size="sm" icon="redo" color="primary" :disable="!nextRedo" @click="requestRedo">
          <q-tooltip v-if="nextRedo">{{ t('autosave.redo') }}: {{ nextRedo.summary }}</q-tooltip>
        </q-btn>
        <q-btn flat dense round size="sm" icon="history" color="primary" @click="historyOpen = true">
          <q-tooltip>{{ t('autosave.history') }}</q-tooltip>
        </q-btn>
        <!-- Generating a quote moves the job to "quotation", so it is editor-only (#953). -->
        <q-btn
          v-if="authStore.canEdit"
          color="primary"
          unelevated
          icon="description"
          :label="isPhone ? undefined : t('quotes.generate')"
          :loading="generating"
          @click="generateQuote"
        />
      </div>
    </q-card-section>

    <q-card-section class="q-pt-none">
      <div v-if="loading" class="row justify-center q-py-md">
        <q-spinner color="primary" size="32px" />
      </div>

      <template v-else>
        <div class="row items-center q-gutter-sm q-mb-sm">
          <div class="text-subtitle2">{{ t('quotes.items') }}</div>
          <q-space />
          <q-btn
            v-if="authStore.canEdit"
            flat
            dense
            no-caps
            color="primary"
            icon="inventory_2"
            :label="isPhone ? undefined : t('quotes.addRentalItem')"
            @click="openAdd('rental')"
          />
          <q-btn
            v-if="authStore.canEdit"
            flat
            dense
            no-caps
            color="primary"
            icon="shopping_cart"
            :label="isPhone ? undefined : t('quotes.addVendorItem')"
            @click="openAdd('vendor')"
          />
        </div>

        <div v-if="job && (job.start_date || job.company_name || job.venue_name)" class="text-caption text-grey-8 q-mb-sm">
          <template v-if="job.start_date && job.end_date">
            {{ t('quotes.rentalPeriod') }}: {{ job.start_date }} – {{ job.end_date }} ({{ rentalDays }} {{ t('crew.days') }})
          </template>
          <template v-if="job.company_name"> · {{ job.company_name }}</template>
          <template v-if="job.venue_name"> · {{ job.venue_name }}</template>
        </div>

        <div v-if="itemRows.length" class="column q-gutter-sm">
          <q-card v-for="row in itemRows" :key="`item-${row.id}`" flat bordered class="ec-card">
            <q-card-section>
              <div class="row q-col-gutter-sm items-center">
                <div class="col-12 col-md">
                  <div class="text-subtitle2">{{ row.name }}</div>
                  <div class="text-caption text-grey-7">{{ row.sku }}</div>
                  <q-badge
                    class="q-mt-xs"
                    :color="row.source === 'rental' ? 'primary' : 'secondary'"
                    :label="row.source === 'rental' ? t('quotes.rental') : t('quotes.purchase')"
                  />
                  <CaseSuggestionChip :job-id="props.jobId" :product-id="row.product_id" />
                </div>
                <div class="col-6 col-md-2">
                  <q-input
                    :model-value="row.quantity"
                    type="number"
                    min="0"
                    :label="t('quotes.quantity')"
                    outlined
                    dense
                    :disable="!authStore.canEdit"
                    @blur="onRowBlur(row, 'quantity')"
                    @update:model-value="val => updateRow(row, 'quantity', val)"
                  />
                </div>
                <div class="col-6 col-md-2">
                  <q-input
                    :model-value="row.unitPrice"
                    type="number"
                    min="0"
                    step="0.01"
                    :label="row.source === 'rental' ? t('quotes.pricePerDay') : t('quotes.unitPrice')"
                    outlined
                    dense
                    :disable="!authStore.canEdit"
                    @blur="onRowBlur(row, 'unitPrice')"
                    @update:model-value="val => updateRow(row, 'unitPrice', val)"
                  />
                </div>
                <div class="col-12 col-md-2 text-right">
                  <div class="text-caption text-grey-7">{{ t('quotes.lineTotal') }}</div>
                  <div class="text-subtitle2">{{ formatMoney(row.lineTotal) }}</div>
                  <div v-if="row.source === 'rental'" class="text-caption text-grey-7">
                    {{ row.days }} {{ t('crew.days') }} × {{ formatMoney(row.unitPrice) }}
                  </div>
                </div>
                <div class="col-12 col-md-auto" v-if="authStore.canEdit">
                  <q-btn flat dense no-caps color="negative" icon="delete" :label="t('scan.clear')" @click="removeRow(row)" />
                </div>
              </div>
            </q-card-section>
          </q-card>
        </div>
        <div v-else class="ec-empty-state">
          <q-icon name="receipt_long" size="32px" class="ec-empty-state__icon" />
          <div class="ec-empty-state__title">{{ t('quotes.noItems') }}</div>
        </div>

        <div class="text-subtitle2 q-mt-lg q-mb-sm">{{ t('quotes.crew') }}</div>
        <div v-if="crewLineRows.length" class="column q-gutter-sm">
          <q-card v-for="row in crewLineRows" :key="`crew-${row.id}`" flat bordered class="ec-card">
            <q-card-section>
              <div class="row q-col-gutter-sm items-center">
                <div class="col-12 col-md">
                  <div class="text-subtitle2">{{ row.role }}</div>
                </div>
                <div class="col-6 col-md-2">
                  <q-input
                    :model-value="row.quantity"
                    type="number"
                    min="0"
                    :label="t('quotes.quantity')"
                    outlined
                    dense
                    :disable="!authStore.canEdit"
                    @blur="onCrewBlur(row, 'quantity')"
                    @update:model-value="val => updateCrewField(row, 'quantity', val)"
                  />
                </div>
                <div class="col-6 col-md-2">
                  <q-select
                    :model-value="row.rate_basis"
                    :options="basisOptions"
                    :label="t('crew.rateBasis')"
                    outlined
                    dense
                    emit-value
                    map-options
                    :disable="!authStore.canEdit"
                    @blur="onCrewBlur(row, 'rate_basis')"
                    @update:model-value="val => updateCrewField(row, 'rate_basis', val)"
                  />
                </div>
                <template v-if="row.rate_basis === 'daily'">
                  <div class="col-6 col-md-2">
                    <q-input
                      :model-value="row.days"
                      type="number"
                      min="0"
                      step="0.5"
                      :label="t('crew.days')"
                      outlined
                      dense
                      :disable="!authStore.canEdit"
                      @blur="onCrewBlur(row, 'days')"
                      @update:model-value="val => updateCrewField(row, 'days', val)"
                    />
                  </div>
                  <div class="col-6 col-md-2">
                    <q-input
                      :model-value="row.daily_rate"
                      type="number"
                      min="0"
                      step="0.01"
                      :label="t('crew.dailyRate')"
                      outlined
                      dense
                      :disable="!authStore.canEdit"
                      @blur="onCrewBlur(row, 'daily_rate')"
                      @update:model-value="val => updateCrewField(row, 'daily_rate', val)"
                    />
                  </div>
                </template>
                <template v-else>
                  <div class="col-6 col-md-2">
                    <q-input
                      :model-value="row.hours"
                      type="number"
                      min="0"
                      step="0.5"
                      :label="t('quotes.hours')"
                      outlined
                      dense
                      :disable="!authStore.canEdit"
                      @blur="onCrewBlur(row, 'hours')"
                      @update:model-value="val => updateCrewField(row, 'hours', val)"
                    />
                  </div>
                  <div class="col-6 col-md-2">
                    <q-input
                      :model-value="row.hourly_rate"
                      type="number"
                      min="0"
                      step="0.01"
                      :label="t('quotes.rate')"
                      outlined
                      dense
                      :disable="!authStore.canEdit"
                      @blur="onCrewBlur(row, 'hourly_rate')"
                      @update:model-value="val => updateCrewField(row, 'hourly_rate', val)"
                    />
                  </div>
                </template>
                <div class="col-12 col-md-2 text-right">
                  <div class="text-caption text-grey-7">{{ t('quotes.lineTotal') }}</div>
                  <div class="text-subtitle2">{{ formatMoney(row.lineTotal) }}</div>
                </div>
              </div>
            </q-card-section>
          </q-card>
        </div>
        <div v-else class="ec-empty-state q-mt-sm">
          <div class="ec-empty-state__title">{{ t('quotes.noCrew') }}</div>
        </div>

        <q-separator class="q-my-md" />

        <div class="row q-col-gutter-md">
          <div class="col text-right">
            <div class="text-caption text-grey-7">{{ t('quotes.subtotal') }}</div>
            <div class="text-subtitle1">{{ formatMoney(subtotal) }}</div>
          </div>
          <div class="col text-right">
            <div class="text-caption text-grey-7">{{ t('quotes.vat') }} ({{ Math.round(vatRate * 100) }}%)</div>
            <div class="text-subtitle1">{{ formatMoney(vatAmount) }}</div>
          </div>
          <div class="col text-right">
            <div class="text-caption text-grey-7">{{ t('quotes.total') }}</div>
            <div class="text-h6">{{ formatMoney(total) }}</div>
          </div>
        </div>
      </template>
    </q-card-section>

    <q-dialog v-model="addDialogOpen" persistent>
      <q-card style="min-width: 320px" class="ec-card">
        <q-card-section>
          <div class="text-h6">{{ addMode === 'rental' ? t('quotes.addRentalItem') : t('quotes.addVendorItem') }}</div>
        </q-card-section>
        <q-card-section class="q-pt-none column q-gutter-sm">
          <template v-if="addMode === 'rental'">
            <q-select
              v-model="addSelection"
              :options="addOptions"
              :label="t('quotes.selectProduct')"
              outlined
              dense
              use-input
              emit-value
              map-options
              :option-label="opt => opt.label"
              :option-value="opt => opt.value"
              @filter="filterAddOptions"
            />
          </template>
          <template v-else>
            <q-btn
              color="primary"
              outline
              no-caps
              :label="t('vendorCatalog.selectVendorItem')"
              icon="search"
              @click="pickerOpen = true"
            />
            <div v-if="addSelection" class="text-subtitle2">
              {{ addSelection.label || addSelection.name }}
            </div>
          </template>
          <q-input v-model.number="addQty" type="number" min="1" :label="t('quotes.quantity')" outlined dense />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('app.actions.cancel')" @click="addDialogOpen = false" />
          <q-btn color="primary" unelevated :label="t('app.actions.add')" :disable="!addSelection" @click="addItem" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <VendorProductPicker v-model="pickerOpen" :title="t('vendorCatalog.selectVendorItem')" @select="onPickVendorProduct" />

    <HistoryPanel v-model="historyOpen" :session-key="quoteKey" @undo="requestUndo" @redo="requestRedo" />
    <UndoConfirmDialog v-model="undoDialogOpen" :entry="pendingUndoEntry" direction="undo" @cancel="pendingUndoEntry = null" @confirm="confirmUndo" />
    <UndoConfirmDialog v-model="redoDialogOpen" :entry="pendingRedoEntry" direction="redo" @cancel="pendingRedoEntry = null" @confirm="confirmRedo" />
  </q-card>
</template>

<script setup>
import { ref, computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../boot/axios'
import { useJobsStore } from '../stores/jobs'
import { useInventoryStore } from '../stores/inventory'
import { useCrewStore } from '../stores/crew'
import { useAuthStore } from '../stores/auth'
import { useQuotesStore } from '../stores/quotes'
import VendorProductPicker from './VendorProductPicker.vue'
import { Notify } from 'quasar'
import { autoSaveKey, useAutoSaveStore } from '../stores/autoSave'
import { changeSummary } from '../services/autosave/meta'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'
import CaseSuggestionChip from '../components/CaseSuggestionChip.vue'
import { useCaseSuggestionsStore } from '../stores/caseSuggestions'

const props = defineProps({
  jobId: { type: Number, required: true },
  jobCode: { type: String, default: '' },
})

const { t } = useI18n()
const jobsStore = useJobsStore()
const inventoryStore = useInventoryStore()
const crewStore = useCrewStore()
const authStore = useAuthStore()
const quotesStore = useQuotesStore()
const autoSaveStore = useAutoSaveStore()
const caseSuggestionsStore = useCaseSuggestionsStore()

const quoteKey = computed(() => `quote:${props.jobId}`)
const lineKeys = new Map()
const crewKeys = new Map()
const historyOpen = ref(false)
const undoDialogOpen = ref(false)
const redoDialogOpen = ref(false)
const pendingUndoEntry = ref(null)
const pendingRedoEntry = ref(null)

function requirementFor(row) {
  return (jobsStore.requirements || []).find(r => r.id === row.id) || null
}

function ensureLineSession(row) {
  const id = Number(row.id)
  if (!id || id <= 0) return null
  if (lineKeys.has(id)) return lineKeys.get(id)
  const key = autoSaveKey('job_requirement', id)
  lineKeys.set(id, key)
  autoSaveStore.register({
    entityType: 'job_requirement',
    entityId: id,
    baseline: () => {
      const req = requirementFor(row)
      return {
        quantity_required: Number(req?.quantity_required ?? 0),
        unit_price: req?.unit_price == null ? null : Number(req.unit_price),
      }
    },
    summary: (patch) => changeSummary(t, patch),
    sideEffects: () => [],
    save: (patch, meta) => jobsStore.updateRequirement(id, patch, { meta }),
    accept: () => {},
    applyPatch: (patch) => {
      jobsStore.requirements = jobsStore.requirements.map(r => (r.id === id ? { ...r, ...patch } : r))
    },
  })
  return key
}

function ensureCrewSession(crewRow) {
  const id = Number(crewRow.id)
  if (!id || id <= 0) return null
  if (crewKeys.has(id)) return crewKeys.get(id)
  const key = autoSaveKey('job_crew_requirement', id)
  crewKeys.set(id, key)
  autoSaveStore.register({
    entityType: 'job_crew_requirement',
    entityId: id,
    baseline: () => {
      const row = (crewRows.value || []).find(c => c.id === id) || crewRow
      return {
        quantity: Number(row?.quantity ?? 0),
        days: Number(row?.days ?? 1),
        hours: Number(row?.hours ?? 8),
        hourly_rate: Number(row?.hourly_rate ?? 0),
        daily_rate: Number(row?.daily_rate ?? 0),
        rate_basis: row?.rate_basis ?? 'hourly',
      }
    },
    summary: (patch) => changeSummary(t, patch),
    sideEffects: () => [],
    url: (crewId) => `/api/v1/crew/jobs/${props.jobId}/crew-requirements/${crewId}`,
    save: (patch, meta) => crewStore.updateJobCrewRequirement(props.jobId, id, patch, { meta }),
    accept: () => {},
    applyPatch: (patch) => {
      crewRows.value = crewRows.value.map(c => (c.id === id ? { ...c, ...patch } : c))
    },
  })
  return key
}

const quoteSessions = computed(() => [...lineKeys.values(), ...crewKeys.values()]
  .map(key => autoSaveStore.getSession(key))
  .filter(session => session))

const quoteStatus = computed(() => {
  const sessions = quoteSessions.value
  if (sessions.some(s => s.status === 'error')) return 'error'
  if (sessions.some(s => Object.keys(s.pending || {}).length)) return 'unsaved'
  if (sessions.some(s => s.status === 'saving')) return 'saving'
  return 'saved'
})
const quoteEntries = computed(() => [...lineKeys.values(), ...crewKeys.values()].flatMap((key) => {
  const session = autoSaveStore.getSession(key)
  return (session?.history || []).map(entry => ({ ...entry, _sessionKey: key }))
}))

const nextUndo = computed(() => quoteEntries.value
  .filter(entry => entry.state === 'applied' && entry.can_undo)
  .sort((a, b) => new Date(b.created_at) - new Date(a.created_at))[0] || null)
const nextRedo = computed(() => quoteEntries.value
  .filter(entry => entry.state === 'undone')
  .sort((a, b) => new Date(b.created_at) - new Date(a.created_at))[0] || null)

function ensureQuoteSession() {
  if (!autoSaveStore.getSession(quoteKey.value)) {
    autoSaveStore.sessions[quoteKey.value] = {
      status: 'saved', pending: {}, history: [], revision: 0,
      busy: false, error: null, active: true, loaded: true,
    }
  }
}
ensureQuoteSession()
watch(quoteKey, ensureQuoteSession)
watch(quoteEntries, (entries) => {
  const session = autoSaveStore.getSession(quoteKey.value)
  if (session) session.history = [...entries].sort((a, b) => new Date(b.created_at) - new Date(a.created_at))
})
watch(quoteStatus, (status) => {
  const session = autoSaveStore.getSession(quoteKey.value)
  if (session) session.status = status
})

function requestUndo() {
  if (!nextUndo.value) return
  pendingUndoEntry.value = nextUndo.value
  undoDialogOpen.value = true
}

function requestRedo() {
  if (!nextRedo.value) return
  pendingRedoEntry.value = nextRedo.value
  redoDialogOpen.value = true
}

async function confirmUndo() {
  const entry = pendingUndoEntry.value
  undoDialogOpen.value = false
  pendingUndoEntry.value = null
  if (!entry) return
  const result = await autoSaveStore.undo(entry._sessionKey, entry)
  if (!result.ok) Notify.create({ type: 'negative', message: result.conflict ? t('autosave.conflict') : result.error })
}

async function confirmRedo() {
  const entry = pendingRedoEntry.value
  redoDialogOpen.value = false
  pendingRedoEntry.value = null
  if (!entry) return
  const result = await autoSaveStore.redo(entry._sessionKey, entry)
  if (!result.ok) Notify.create({ type: 'negative', message: result.conflict ? t('autosave.conflict') : result.error })
}

const loading = ref(false)
const generating = ref(false)
const vendorProductMap = ref({})
const pickerOpen = ref(false)
const quotesSettings = ref({ default_markup_pct: 30, vat_rate: 0.25 })
const crewRows = ref([])
const job = ref(null)

// Number of days the equipment is rented for (derived from the job's start/end
// dates). Rental lines are priced per day x days x quantity.
const rentalDays = computed(() => {
  const s = job.value?.start_date
  const e = job.value?.end_date
  if (s && e) {
    const start = new Date(s)
    const end = new Date(e)
    const days = Math.round((end - start) / 86400000) + 1
    return days > 0 ? days : 1
  }
  return 1
})

const addDialogOpen = ref(false)
const addMode = ref('rental')
const addSelection = ref(null)
const addQty = ref(1)

const markupFactor = computed(() => 1 + (Number(quotesSettings.value.default_markup_pct) || 0) / 100)
const vatRate = computed(() => Number(quotesSettings.value.vat_rate) || 0)

const isPhone = computed(() => window.innerWidth < 600)

const addOptions = ref([])

const itemRows = computed(() => {
  const reqs = (jobsStore.requirements || []).filter(r => r.job_id === props.jobId)
  return reqs.map(r => {
    if (r.vendor_product_id) {
      const vp = vendorProductMap.value[r.vendor_product_id]
      const cost = Number(vp?.unit_cost ?? 0)
      const unitPrice = r.unit_price != null ? Number(r.unit_price) : cost * markupFactor.value
      return {
        id: r.id,
        product_id: r.product_id,
        source: 'purchase',
        name: vp?.name || `${t('quotes.vendor')} #${r.vendor_product_id}`,
        sku: vp?.sku || '—',
        quantity: Number(r.quantity_required || 0),
        unitPrice,
        lineTotal: unitPrice * Number(r.quantity_required || 0),
      }
    }
    const p = (inventoryStore.products || []).find(p => p.id === r.product_id)
    const defaultPrice = p ? Number(p.rental_price ?? p.daily_rate ?? 0) : 0
    const unitPrice = r.unit_price != null ? Number(r.unit_price) : defaultPrice
    const quantity = Number(r.quantity_required || 0)
    return {
      id: r.id,
      product_id: r.product_id,
      source: 'rental',
      name: p?.name || `${t('quotes.product')} #${r.product_id}`,
      sku: p?.sku || '—',
      quantity,
      days: rentalDays.value,
      unitPrice,
      lineTotal: unitPrice * rentalDays.value * quantity,
    }
  })
})

const basisOptions = [
  { label: t('crew.hourly'), value: 'hourly' },
  { label: t('crew.daily'), value: 'daily' },
]

const crewLineRows = computed(() =>
  (crewRows.value || []).map(c => {
    const qty = Number(c.quantity || 0)
    const basis = c.rate_basis || 'hourly'
    let rate, lineTotal
    if (basis === 'daily') {
      const days = c.days != null ? Number(c.days) : 1
      const dailyRate = c.daily_rate != null ? Number(c.daily_rate) : 0
      rate = dailyRate
      lineTotal = dailyRate * qty * days
      return {
        id: c.id,
        role: c.crew_role_name || c.custom_role_name || t('crew.unknownRole'),
        quantity: qty,
        rate_basis: basis,
        hours: c.hours != null ? Number(c.hours) : 8,
        daily_rate: dailyRate,
        days,
        hourly_rate: c.hourly_rate != null ? Number(c.hourly_rate) : 0,
        rate,
        lineTotal,
      }
    }
    const hours = c.hours != null ? Number(c.hours) : 8
    const hourlyRate = c.hourly_rate != null ? Number(c.hourly_rate) : 0
    rate = hourlyRate
    lineTotal = hourlyRate * qty * hours
    return {
      id: c.id,
      role: c.crew_role_name || c.custom_role_name || t('crew.unknownRole'),
      quantity: qty,
      rate_basis: basis,
      hours,
      daily_rate: c.daily_rate != null ? Number(c.daily_rate) : 0,
      days: c.days != null ? Number(c.days) : 1,
      hourly_rate: hourlyRate,
      rate,
      lineTotal,
    }
  }),
)

const subtotal = computed(
  () =>
    itemRows.value.reduce((s, r) => s + r.lineTotal, 0) +
    crewLineRows.value.reduce((s, r) => s + r.lineTotal, 0),
)
const vatAmount = computed(() => subtotal.value * vatRate.value)
const total = computed(() => subtotal.value + vatAmount.value)

function formatMoney(value) {
  const n = Number(value || 0)
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

async function load() {
  if (!props.jobId) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const [qsRes, crewRes, jobRes] = await Promise.all([
      quotesStore.fetchSettings(),
      crewStore.fetchJobCrewRequirements(props.jobId),
      api.get(`/api/v1/jobs/${props.jobId}`).catch(() => null),
    ])
    if (qsRes) quotesSettings.value = qsRes
    crewRows.value = crewRes || []
    job.value = jobRes?.data || null
    void caseSuggestionsStore.refreshJob(props.jobId)
    await loadReferencedVendorProducts()
    if (!inventoryStore.products || !inventoryStore.products.length) {
      try {
        await inventoryStore.fetchAll()
      } catch (e) {
        /* non-fatal: rental prices simply unavailable */
      }
    }
  } catch (e) {
    Notify.create({ type: 'negative', message: t('quotes.failedToLoad') })
  } finally {
    loading.value = false
  }
}

// Fetch only the supplier products actually referenced by this job's
// requirements, so we never load the full 16k+ item catalog into the browser.
async function loadReferencedVendorProducts() {
  const ids = (jobsStore.requirements || [])
    .filter((r) => r.job_id === props.jobId && r.vendor_product_id)
    .map((r) => r.vendor_product_id)
  if (!ids.length) {
    vendorProductMap.value = {}
    return
  }
  try {
    const { data } = await api.get('/api/v1/vendor-products', {
      params: { ids: ids.join(','), limit: ids.length, active_only: false },
    })
    const map = {}
    for (const v of data || []) map[v.id] = v
    vendorProductMap.value = map
  } catch {
    vendorProductMap.value = {}
  }
}

async function loadCrewRows() {
  if (!props.jobId) return
  try {
    crewRows.value = (await crewStore.fetchJobCrewRequirements(props.jobId)) || []
  } catch {
    /* keep current rows on transient error */
  }
}

// Keep the quote's crew lines in sync with edits made elsewhere on the job.
// Note: Pinia unwraps store refs, so read `crewStore.crewRevision` (not `.value`).
watch(() => crewStore.crewRevision, loadCrewRows)

function openAdd(mode) {
  addMode.value = mode
  addSelection.value = null
  addQty.value = 1
  addOptions.value =
    mode === 'rental'
      ? (inventoryStore.products || []).map(p => ({
          label: `${p.name}${p.sku ? ' (' + p.sku + ')' : ''}`,
          value: p.id,
          rentalPrice: Number(p.rental_price ?? p.daily_rate ?? 0),
        }))
      : []
  addDialogOpen.value = true
}

function onPickVendorProduct(product) {
  addSelection.value = { value: product.id, label: product.name, cost: Number(product.unit_cost ?? 0) }
}

async function addItem() {
  // addSelection is the option object (no emit-value) or the id (with emit-value);
  // normalise to a numeric id and reject free-text input that has no match.
  const raw = addSelection.value
  const selectedId = raw && typeof raw === 'object' ? (raw.value ?? raw.id) : raw
  const id = Number(selectedId)
  if (!Number.isFinite(id) || id <= 0) {
    Notify.create({ type: 'negative', message: t('quotes.failedToAdd') })
    return
  }
  const payload = { job_id: props.jobId, quantity_required: Number(addQty.value) || 1 }
  if (addMode.value === 'rental') payload.product_id = id
  else payload.vendor_product_id = id
  try {
    const meta = {
      clientEditId: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
      action: 'create', fields: Object.keys(payload), summary: t('autosave.lineAdded'),
      reversible: true, sideEffects: [],
    }
    const created = await jobsStore.createRequirement(payload, { meta })
    if (created?.id > 0) ensureLineSession({ id: created.id })
    addDialogOpen.value = false
    await loadReferencedVendorProducts()
    Notify.create({ type: 'positive', message: t('quotes.itemAdded') })
  } catch (e) {
    Notify.create({ type: 'negative', message: e?.response?.data?.detail || t('quotes.failedToAdd') })
  }
}

function updateRow(row, field, value) {
  const key = ensureLineSession(row)
  if (!key) return
  const mappedField = field === 'quantity' ? 'quantity_required' : 'unit_price'
  const normalized = field === 'quantity'
    ? Number(value) || 0
    : (value === '' || value == null ? null : Number(value))
  autoSaveStore.markDirty(key, mappedField, normalized, field === 'quantity' ? 'discrete' : 'typed', mappedField)
}

function onRowBlur(row, field) {
  const key = lineKeys.get(Number(row.id))
  if (key) autoSaveStore.markBlur(key, field === 'quantity' ? 'quantity_required' : 'unit_price')
}

async function removeRow(row) {
  const key = lineKeys.get(Number(row.id))
  const meta = {
    clientEditId: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
    action: 'delete', fields: [], summary: t('autosave.lineRemoved'), reversible: true, sideEffects: [],
  }
  try {
    await jobsStore.deleteRequirement(row.id, { meta })
    if (key) {
      autoSaveStore.unregister(key)
      lineKeys.delete(Number(row.id))
    }
  } catch (e) {
    Notify.create({ type: 'negative', message: e?.response?.data?.detail || t('quotes.failedToRemove') })
  }
}

function updateCrewField(crewRow, field, value) {
  const key = ensureCrewSession(crewRow)
  if (!key) return
  const isStr = field === 'rate_basis'
  const num = value === '' || value == null ? null : Number(value)
  const storeVal = isStr ? value : (field === 'quantity' && num == null ? 0 : num)
  autoSaveStore.markDirty(key, field, storeVal, field === 'quantity' ? 'discrete' : 'typed', field)
}

function onCrewBlur(crewRow, field) {
  const key = crewKeys.get(Number(crewRow.id))
  if (key) autoSaveStore.markBlur(key, field)
}

function filterAddOptions(val, update, abort) {
  const needle = (val || '').toLowerCase()
  const source =
    addMode.value === 'rental'
      ? (inventoryStore.products || [])
      : Object.values(vendorProductMap.value || {})
  const mapped = source.map(item =>
    addMode.value === 'rental'
      ? {
          label: `${item.name}${item.sku ? ' (' + item.sku + ')' : ''}`,
          value: item.id,
          rentalPrice: Number(item.rental_price ?? item.daily_rate ?? 0),
        }
      : {
          label: `${item.name}${item.sku ? ' (' + item.sku + ')' : ''}`,
          value: item.id,
          cost: Number(item.unit_cost ?? 0),
        },
  )
  update(() => {
    addOptions.value = needle
      ? mapped.filter(o => o.label.toLowerCase().includes(needle))
      : mapped
  })
}

async function generateQuote() {
  generating.value = true
  try {
    const resp = await quotesStore.generateQuote(props.jobId)
    const blobUrl = URL.createObjectURL(new Blob([resp.data], { type: 'application/pdf' }))
    const a = document.createElement('a')
    a.href = blobUrl
    a.download = `quote_${props.jobCode || props.jobId}.pdf`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(blobUrl)
    Notify.create({ type: 'positive', message: t('quotes.generated') })
  } catch (e) {
    Notify.create({ type: 'negative', message: t('quotes.failedToGenerate') })
  } finally {
    generating.value = false
  }
}

onMounted(() => {
  autoSaveStore.setActiveKey(quoteKey.value)
  void load()
})

onBeforeUnmount(() => {
  if (autoSaveStore.activeKey === quoteKey.value) autoSaveStore.setActiveKey(null)
  for (const [id, key] of lineKeys.entries()) {
    void autoSaveStore.flush(key, 'unmount')
    autoSaveStore.unregister(key)
    lineKeys.delete(id)
  }
  for (const [id, key] of crewKeys.entries()) {
    void autoSaveStore.flush(key, 'unmount')
    autoSaveStore.unregister(key)
    crewKeys.delete(id)
  }
  autoSaveStore.unregister(quoteKey.value)
})
</script>

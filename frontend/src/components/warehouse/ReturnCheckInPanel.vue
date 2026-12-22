<template>
  <div class="return-check-in">
    <div class="row items-center q-mb-sm q-col-gutter-sm">
      <div class="col text-subtitle1">{{ t('returns.checkInTitle') }}</div>
      <div v-if="view" class="col-auto row q-gutter-xs">
        <q-badge color="positive" :label="t('returns.returnedCount', { returned: view.returned_units, expected: view.expected_units })" />
        <q-badge v-if="view.accounted_units" color="grey-7" :label="t('returns.accountedCount', { count: view.accounted_units })" />
        <q-badge v-if="view.outstanding_units" color="warning" text-color="black" :label="t('returns.outstandingCount', { count: view.outstanding_units })" />
      </div>
    </div>

    <q-inner-loading :showing="loading && !view" />
    <div v-if="view && !view.groups.length && !view.product_lines.length" class="ec-empty-state__text">
      {{ t('returns.nothingWentOut') }}
    </div>

    <div v-for="group in view?.groups || []" :key="group.case_device_id ?? 'loose'" class="q-mb-md">
      <div class="return-check-in__group">{{ group.label || t('returns.looseItems') }}</div>
      <q-list dense separator bordered class="rounded-borders">
        <q-item v-for="line in group.lines" :key="line.device_id">
          <q-item-section avatar>
            <q-icon :name="stateIcon(line)" :color="stateColor(line)" />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ line.product_name }} · {{ line.label }}</q-item-label>
            <q-item-label caption>
              {{ stateLabel(line) }}
              <span v-if="line.status === 'quarantine'"> · {{ t('returns.inQuarantine') }}</span>
              <span v-if="line.damaged"> · {{ t('returns.damaged') }}</span>
              <span v-if="line.expected_later"> · {{ t('returns.expectedLater') }}</span>
            </q-item-label>
          </q-item-section>
          <q-item-section v-if="canCheckIn" side>
            <div class="row q-gutter-xs no-wrap">
              <q-btn
                v-if="line.state === 'out'"
                dense flat no-caps color="negative" icon="help_outline"
                :label="t('returns.markMissing')"
                @click="markDeviceMissing(line)"
              />
              <q-btn
                v-if="line.state !== 'missing' && !line.damaged"
                dense flat no-caps color="warning" icon="report_problem"
                :label="t('returns.markDamaged')"
                @click="openDamaged(line)"
              />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
    </div>

    <div v-if="view?.product_lines?.length" class="q-mb-md">
      <div class="return-check-in__group">{{ t('returns.countedItems') }}</div>
      <q-list dense separator bordered class="rounded-borders">
        <q-item v-for="line in view.product_lines" :key="line.product_id">
          <q-item-section avatar>
            <q-icon :name="line.outstanding_quantity ? 'schedule' : 'check_circle'" :color="line.outstanding_quantity ? 'warning' : 'positive'" />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ line.product_name }}</q-item-label>
            <q-item-label caption>
              {{ t('returns.productLineSummary', { out: line.out_quantity, returned: line.returned_quantity, outstanding: line.outstanding_quantity }) }}
              <span v-if="line.consumed_quantity"> · {{ t('returns.consumedQuantity', { count: line.consumed_quantity }) }}</span>
              <span v-if="line.missing_quantity"> · {{ t('returns.missingQuantity', { count: line.missing_quantity }) }}</span>
              <span v-if="line.partner_returned_quantity"> · {{ t('returns.partnerReturnedQuantity', { count: line.partner_returned_quantity }) }}</span>
              <span v-if="line.expected_later"> · {{ t('returns.expectedLater') }}</span>
            </q-item-label>
          </q-item-section>
          <q-item-section v-if="canCheckIn && line.outstanding_quantity > 0" side>
            <div class="row q-gutter-xs no-wrap">
              <q-btn
                v-if="line.kind === 'consumable'"
                dense flat no-caps color="primary" icon="local_fire_department"
                :label="t('returns.markConsumed')"
                @click="productException(line, 'consumed')"
              />
              <q-btn
                v-if="line.kind === 'subrental'"
                dense flat no-caps color="primary" icon="assignment_return"
                :label="t('returns.markPartnerReturned')"
                @click="productException(line, 'partner_return')"
              />
              <q-btn
                dense flat no-caps color="negative" icon="help_outline"
                :label="t('returns.markMissing')"
                @click="productException(line, 'missing')"
              />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
    </div>

    <div v-if="chargeableExceptions.length" class="q-mb-md">
      <div class="return-check-in__group">{{ t('returns.lostAndDamaged') }}</div>
      <q-list dense separator bordered class="rounded-borders">
        <q-item v-for="row in chargeableExceptions" :key="row.id">
          <q-item-section avatar>
            <q-icon :name="row.kind === 'missing' ? 'help' : 'report_problem'" :color="row.kind === 'missing' ? 'negative' : 'warning'" />
          </q-item-section>
          <q-item-section>
            <q-item-label>
              <span v-if="!row.device_label">{{ row.quantity }} × </span>{{ row.product_name }}<span v-if="row.device_label"> · {{ row.device_label }}</span>
            </q-item-label>
            <q-item-label caption>
              {{ t(`returns.state.${row.kind === 'missing' ? 'missing' : 'returned'}`) }}<span v-if="row.kind === 'damaged'"> · {{ t('returns.damaged') }}</span>
              <span v-if="row.resolution === 'found'"> · {{ t('returns.foundBack') }}</span>
              <span v-if="row.charge_amount && row.charge_status !== 'cancelled'"> · {{ t('returns.chargedAmount', { amount: formatMoney(row.charge_amount, row.charge_currency || 'SEK') }) }}</span>
            </q-item-label>
          </q-item-section>
          <q-item-section v-if="authStore.canEdit && canCharge(row)" side>
            <q-btn dense flat no-caps color="primary" icon="request_quote" :label="t('returns.chargeBack')" @click="askChargeBack(row)" />
          </q-item-section>
        </q-item>
      </q-list>
    </div>

    <q-dialog v-model="damaged.open">
      <q-card style="min-width: 320px">
        <q-card-section class="text-h6">{{ t('returns.damagedTitle', { device: damaged.line?.label || '' }) }}</q-card-section>
        <q-card-section class="q-gutter-sm">
          <q-input v-model="damaged.title" outlined dense autofocus :label="t('returns.damageSummary')" />
          <q-input v-model="damaged.description" outlined dense type="textarea" autogrow :label="t('returns.damageDetails')" />
          <q-select v-model="damaged.severity" :options="severityOptions" outlined dense emit-value map-options :label="t('returns.damageSeverity')" />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('app.actions.cancel')" v-close-popup />
          <q-btn unelevated color="warning" text-color="black" :label="t('returns.reportDamage')" :disable="!damaged.title.trim()" :loading="saving" @click="submitDamaged" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useChargeBackPrompt } from '../../composables/useChargeBackPrompt'
import { subscribeRealtime } from '../../services/realtime/client'
import { useAuthStore } from '../../stores/auth'
import { useReturnsStore } from '../../stores/returns'
import { formatMoney } from '../../utils/inventory-helpers'
import { translateScanError } from '../../utils/scan-messages'

const props = defineProps({
  jobId: { type: Number, required: true },
  // Bumped by the page after each return scan, so the lines refresh at once.
  refreshKey: { type: Number, default: 0 },
})

const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const returns = useReturnsStore()

const loading = ref(false)
const saving = ref(false)
const view = computed(() => returns.checkIns[props.jobId] || null)
const canCheckIn = computed(() => authStore.canScan)
const damaged = reactive({ open: false, line: null, title: '', description: '', severity: 'medium' })
const { askChargeBack } = useChargeBackPrompt()
const chargeableExceptions = computed(() => (view.value?.exceptions || []).filter(row => row.chargeable))

// Not found again, and not already charged (a cancelled charge can be made again).
function canCharge(row) {
  return row.resolution !== 'found' && (!row.charge_transaction_id || row.charge_status === 'cancelled')
}

const severityOptions = computed(() => ['low', 'medium', 'high', 'critical'].map(value => ({
  value,
  label: t(`returns.severity.${value}`),
})))

let unsubscribe = null
let refreshTimer = null

async function load() {
  loading.value = true
  try {
    await returns.fetchCheckIn(props.jobId)
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('returns.loadFailed')) })
  } finally {
    loading.value = false
  }
}

function scheduleRefresh() {
  clearTimeout(refreshTimer)
  refreshTimer = setTimeout(() => { void load() }, 300)
}

function stateIcon(line) {
  if (line.state === 'returned') return 'check_circle'
  if (line.state === 'missing') return 'help'
  return 'schedule'
}

function stateColor(line) {
  if (line.state === 'returned') return line.damaged || line.status === 'quarantine' ? 'warning' : 'positive'
  if (line.state === 'missing') return 'negative'
  return 'grey-6'
}

function stateLabel(line) {
  return t(`returns.state.${line.state}`)
}

async function apply(payload) {
  saving.value = true
  try {
    const result = await returns.recordException(props.jobId, payload)
    $q.notify({
      type: result.queued ? 'info' : 'positive',
      message: result.queued ? t('warehouse.packing.savedOffline') : t(`returns.recorded.${payload.kind}`),
      position: 'top',
    })
    return true
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, error.message), position: 'top' })
    return false
  } finally {
    saving.value = false
  }
}

function markDeviceMissing(line) {
  $q.dialog({
    title: t('returns.markMissing'),
    message: t('returns.missingConfirm', { device: `${line.product_name} ${line.label}` }),
    prompt: { model: '', type: 'text', label: t('returns.notes'), outlined: true, dense: true },
    cancel: t('app.actions.cancel'),
    ok: { label: t('returns.markMissing'), color: 'negative' },
    persistent: true,
  }).onOk(notes => apply({ kind: 'missing', device_id: line.device_id, notes: notes || null }))
}

function productException(line, kind) {
  $q.dialog({
    title: t(`returns.quantityTitle.${kind}`, { product: line.product_name }),
    prompt: {
      model: String(line.outstanding_quantity),
      type: 'number',
      label: t('returns.quantity'),
      outlined: true,
      dense: true,
      isValid: value => Number(value) >= 1 && Number(value) <= line.outstanding_quantity,
    },
    cancel: t('app.actions.cancel'),
    persistent: true,
  }).onOk(value => apply({ kind, product_id: line.product_id, quantity: Number(value) }))
}

function openDamaged(line) {
  Object.assign(damaged, { open: true, line, title: '', description: '', severity: 'medium' })
}

async function submitDamaged() {
  const ok = await apply({
    kind: 'damaged',
    device_id: damaged.line.device_id,
    defect_title: damaged.title.trim(),
    defect_description: damaged.description.trim() || null,
    defect_severity: damaged.severity,
  })
  if (ok) damaged.open = false
}

watch(() => props.refreshKey, scheduleRefresh)
watch(() => props.jobId, load)

onMounted(() => {
  void load()
  unsubscribe = subscribeRealtime((event) => {
    const id = Number(event.payload?.id ?? event.payload?.job_id)
    if ((event.topic === 'jobs.updated' || event.topic === 'packing.updated') && (id === props.jobId || Number(event.payload?.job_id) === props.jobId)) {
      scheduleRefresh()
    }
  })
})

onBeforeUnmount(() => {
  if (unsubscribe) unsubscribe()
  clearTimeout(refreshTimer)
})
</script>

<style scoped>
.return-check-in__group {
  font-weight: 600;
  margin-bottom: 4px;
}
</style>

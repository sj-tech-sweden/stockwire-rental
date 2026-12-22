<template>
  <q-dialog :model-value="modelValue" persistent style="width: 500px; max-width: 95vw" @update:model-value="(v) => emit('update:modelValue', v)">
    <q-card style="width: 500px; max-width: 95vw">
      <q-card-section class="row items-center">
        <div class="text-h6 q-mr-auto">{{ t('purchasing.editLine') }}</div>
        <AutoSaveStatus :session-key="autoForm.key.value" />
        <UndoRedoBar :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" @history="historyOpen = true" />
        <q-btn flat round icon="close" :aria-label="t('app.actions.close')" @click="close" />
      </q-card-section>

      <q-card-section class="q-gutter-md">
        <div class="row q-col-gutter-sm">
          <div class="col-8">
            <q-input v-model="form.name" v-on="autoForm.typed('name')" :label="t('purchasing.name')" dense outlined />
          </div>
          <div class="col-4">
            <q-input v-model="form.sku" v-on="autoForm.typed('sku')" :label="t('purchasing.sku')" dense outlined />
          </div>
        </div>
        <div class="row q-col-gutter-sm">
          <div class="col-4">
            <CalcInput live integer v-model="form.qty" v-on="autoForm.discrete('qty')" :min="1" :label="t('purchasing.qty')" dense outlined />
          </div>
          <div class="col-4">
            <CalcInput live nullable v-model="form.unit_cost" v-on="autoForm.typed('unit_cost')" :label="t('purchasing.unitCost')" dense outlined />
          </div>
          <div class="col-4">
            <q-select
              v-model="form.currency"
              v-on="autoForm.discrete('currency')"
              :options="currencyOptions"
              :label="t('purchasing.currency')"
              dense
              outlined
              emit-value
              map-options
            />
          </div>
        </div>
        <div v-if="line && line.received_qty" class="text-caption text-negative">
          {{ t('purchasing.lineReceivedLocked') }}
        </div>
      </q-card-section>

      <q-card-actions align="right">
        <q-btn flat color="negative" icon="delete" :label="t('purchasing.deleteLine')" @click="remove" />
        <q-btn flat :label="t('app.actions.cancel')" @click="close" />
        <q-btn color="primary" :label="t('app.actions.save')" :loading="saving" :disable="!!(line && line.received_qty)" @click="save" />
      </q-card-actions>
    </q-card>
  </q-dialog>

  <HistoryPanel v-model="historyOpen" :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" />
  <UndoConfirmDialog v-model="undoDialogOpen" :entry="pendingUndo" direction="undo" @cancel="pendingUndo = null" @confirm="confirmUndo" />
  <UndoConfirmDialog v-model="redoDialogOpen" :entry="pendingRedo" direction="redo" @cancel="pendingRedo = null" @confirm="confirmRedo" />
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { usePurchasingStore } from '../stores/purchasing'
import { useAutoSaveForm } from '../composables/useAutoSaveForm'
import { changeSummary } from '../services/autosave/meta'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoRedoBar from '../components/UndoRedoBar.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'

const { t } = useI18n()
const $q = useQuasar()
const purchasingStore = usePurchasingStore()

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  poId: { type: Number, required: true },
  line: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue', 'saved', 'deleted'])

const form = ref({ name: '', sku: '', qty: 1, unit_cost: null, currency: null })
const saving = ref(false)

const autoBaseline = ref({})
const historyOpen = ref(false)
const undoDialogOpen = ref(false)
const redoDialogOpen = ref(false)
const pendingUndo = ref(null)
const pendingRedo = ref(null)

const autoForm = useAutoSaveForm({
  entityType: 'purchase_order_line',
  entityId: () => props.line?.id || 0,
  baseline: () => autoBaseline.value,
  summary: (patch) => changeSummary(t, patch),
  sideEffects: () => [],
  url: (lineId) => `/api/v1/purchasing/purchase-orders/${props.poId}/lines/${lineId}`,
  save: (patch, meta) => {
    if (!props.line?.id) return Promise.resolve(null)
    return purchasingStore.updatePurchaseOrderLine(props.poId, props.line.id, patch, { meta })
  },
  accept: (patch) => {
    autoBaseline.value = { ...autoBaseline.value, ...patch }
    form.value = { ...form.value, ...patch }
  },
  applyPatch: (patch) => { form.value = { ...form.value, ...patch } },
})

function requestUndo(entry) {
  if (!entry) return
  pendingUndo.value = entry
  undoDialogOpen.value = true
}

function requestRedo(entry) {
  if (!entry) return
  pendingRedo.value = entry
  redoDialogOpen.value = true
}

async function confirmUndo() {
  const entry = pendingUndo.value
  undoDialogOpen.value = false
  pendingUndo.value = null
  if (!entry) return
  const result = await autoForm.undo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.error })
}

async function confirmRedo() {
  const entry = pendingRedo.value
  redoDialogOpen.value = false
  pendingRedo.value = null
  if (!entry) return
  const result = await autoForm.redo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.error })
}
const currencyOptions = [
  'SEK', 'EUR', 'USD', 'GBP', 'NOK', 'DKK', 'CHF', 'PLN', 'CZK', 'HUF',
].map((c) => ({ label: c, value: c }))

watch(
  () => props.line,
  (line) => {
    if (line) {
      form.value = {
        name: line.name || '',
        sku: line.sku || '',
        qty: line.qty,
        unit_cost: line.unit_cost,
        currency: line.currency,
      }
      autoBaseline.value = { ...form.value }
    }
  },
  { immediate: true },
)

function close() {
  emit('update:modelValue', false)
}

async function save() {
  saving.value = true
  try {
    const result = await autoForm.flush('manual-save')
    if (!result.ok) throw new Error(result.error)
    $q.notify({ type: 'positive', message: t('purchasing.lineSaved') })
    emit('saved')
    close()
  } catch {
    $q.notify({ type: 'negative', message: t('purchasing.lineUpdateFailed') })
  } finally {
    saving.value = false
  }
}

async function remove() {
  try {
    await purchasingStore.deletePurchaseOrderLine(props.poId, props.line.id, {
      meta: {
        clientEditId: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
        action: 'delete',
        fields: [],
        summary: t('autosave.lineRemoved'),
        reversible: true,
        sideEffects: [],
      },
    })
    $q.notify({ type: 'positive', message: t('purchasing.lineDeleted') })
    emit('deleted')
    close()
  } catch {
    $q.notify({ type: 'negative', message: t('purchasing.lineUpdateFailed') })
  }
}
</script>

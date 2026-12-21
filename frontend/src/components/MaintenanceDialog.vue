<template>
  <q-dialog :model-value="modelValue" persistent>
    <q-card style="width: 720px; max-width: 95vw" class="ec-card">
      <q-card-section class="row items-center q-gutter-sm">
        <div class="text-h6">{{ dialogTitle }}</div>
        <q-space />
        <template v-if="canAutoSave">
          <AutoSaveStatus :session-key="autoForm.key.value" />
          <UndoRedoBar :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" @history="historyOpen = true" />
        </template>
      </q-card-section>
      <q-card-section class="q-pt-none">
        <q-form ref="formRef" @submit.prevent="save">
          <div class="row q-col-gutter-sm">
            <div class="col-12" v-if="!task && mode === 'schedule'">
              <q-expansion-item v-model="targetsExpanded" icon="tune" :label="t('inventory.targetsProductsDevices')" dense>
                <div class="q-pt-sm">
                  <q-banner dense class="bg-info text-white rounded-borders q-mb-sm">
                    {{ t('inventory.productSchedulesBanner') }}
                  </q-banner>
                  <div class="row q-col-gutter-sm">
                    <div class="col-12 col-md-6">
                      <q-select
                        v-model="form.product_ids"
                        :options="productOptions"
                        :label="t('inventory.products')"
                        outlined
                        dense
                        multiple
                        use-chips
                        emit-value
                        map-options
                      />
                    </div>
                    <div class="col-12 col-md-6">
                      <q-select
                        v-model="form.device_ids"
                        :options="filteredDeviceOptions"
                        :label="t('inventory.additionalSpecificDevicesOptional')"
                        outlined
                        dense
                        multiple
                        use-chips
                        use-input
                        fill-input
                        input-debounce="0"
                        emit-value
                        map-options
                        @filter="filterDeviceOptions"
                      />
                    </div>
                  </div>
                </div>
              </q-expansion-item>
            </div>
            <div class="col-12" v-if="!task && mode === 'task'">
              <q-banner dense class="bg-info text-white rounded-borders q-mb-sm">
                {{ t('inventory.directMaintenanceTaskBanner') }}
              </q-banner>
              <q-select
                v-model="form.device_ids"
                :options="filteredDeviceOptions"
                :label="t('inventory.device')"
                outlined
                dense
                multiple
                use-chips
                use-input
                fill-input
                input-debounce="0"
                emit-value
                map-options
                @filter="filterDeviceOptions"
              />
            </div>
            <div class="col-12 col-md-6" v-if="task">
              <q-select
                v-model="form.device_ids"
                :options="filteredDeviceOptions"
                :label="t('inventory.device')"
                outlined
                dense
                multiple
                use-chips
                use-input
                fill-input
                input-debounce="0"
                emit-value
                map-options
                @filter="filterDeviceOptions"
              />
            </div>
            <div class="col-12 col-md-6"><q-select v-model="form.maintenance_type" v-on="autoForm.discrete('maintenance_type')" :options="maintenanceTypeOptions" :label="t('inventory.type')" outlined dense emit-value map-options /></div>
            <div class="col-12 col-md-4" v-if="task || mode === 'task'"><q-select v-model="form.status" v-on="autoForm.discrete('status')" :options="maintenanceStatusOptions" :label="t('inventory.status')" outlined dense emit-value map-options /></div>
            <div class="col-12 col-md-4" v-if="task || mode === 'schedule'"><q-select v-model="form.interval_mode" v-on="autoForm.discrete('interval_mode')" :options="maintenanceIntervalModeOptions" :label="t('inventory.intervalMode')" outlined dense emit-value map-options /></div>
            <div class="col-12 col-md-4" v-if="task || mode === 'schedule'"><CalcInput live integer v-model="form.interval_value" v-on="autoForm.typed('interval_value')" :min="1" :label="form.interval_mode === 'runtime' ? t('inventory.hoursInterval') : t('inventory.daysInterval')" outlined dense /></div>
            <div class="col-12 col-md-4"><q-input v-model="form.scheduled_date" v-on="autoForm.typed('scheduled_date')" type="date" :label="t('inventory.scheduledDate')" outlined dense /></div>
            <div class="col-12 col-md-4" v-if="task || mode === 'task'"><q-input v-model="form.completed_date" v-on="autoForm.typed('completed_date')" type="date" :label="t('inventory.completedDate')" outlined dense /></div>
            <div class="col-12 col-md-4" v-if="task || mode === 'task'"><CalcInput live nullable v-model="form.cost" v-on="autoForm.typed('cost')" :min="0" :label="t('inventory.maintenanceCost')" :hint="t('inventory.maintenanceCostHint')" outlined dense /></div>
            <div class="col-12"><q-input v-model="form.notes" v-on="autoForm.textarea('notes')" type="textarea" autogrow :label="t('inventory.notes')" outlined dense /></div>
          </div>
          <q-banner v-if="error" class="bg-negative text-white q-mt-sm rounded-borders" dense>{{ error }}</q-banner>
        </q-form>
      </q-card-section>
      <EntityAttachmentsPanel
        entity-type="maintenance"
        :entity-id="task?.id || null"
        :title="t('inventory.maintenanceDocuments')"
        default-category="maintenance-document"
      />
      <q-card-actions align="right">
        <q-btn flat :label="t('app.actions.cancel')" @click="emit('update:modelValue', false)" />
        <q-btn color="primary" unelevated :label="task ? t('app.actions.save') : t('users.create')" :loading="saving" @click="save" />
      </q-card-actions>
    </q-card>
  </q-dialog>

  <template v-if="canAutoSave">
    <HistoryPanel v-model="historyOpen" :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" />
    <UndoConfirmDialog v-model="undoDialogOpen" :entry="pendingUndo" direction="undo" @cancel="pendingUndo = null" @confirm="confirmUndo" />
    <UndoConfirmDialog v-model="redoDialogOpen" :entry="pendingRedo" direction="redo" @cancel="pendingRedo = null" @confirm="confirmRedo" />
  </template>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useInventoryStore } from '../stores/inventory'
import EntityAttachmentsPanel from './EntityAttachmentsPanel.vue'
import { useAutoSaveForm } from '../composables/useAutoSaveForm'
import { changeSummary } from '../services/autosave/meta'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoRedoBar from '../components/UndoRedoBar.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'

const props = defineProps({
  modelValue: { type: Boolean, required: true },
  task: { type: Object, default: null },
  mode: { type: String, default: 'task' },
  initialDeviceId: { type: Number, default: null },
})

const emit = defineEmits(['update:modelValue', 'saved'])

const $q = useQuasar()
const { t } = useI18n()
const store = useInventoryStore()

const formRef = ref(null)
const targetsExpanded = ref(true)
const saving = ref(false)
const error = ref('')

const emptyForm = () => ({
  product_ids: [],
  device_ids: [],
  maintenance_type: 'inspection',
  status: 'scheduled',
  interval_mode: 'calendar',
  interval_value: null,
  scheduled_date: new Date().toISOString().slice(0, 10),
  completed_date: '',
  cost: null,
  notes: '',
})

const form = ref(emptyForm())

const canAutoSave = computed(() => Boolean(props.task && props.mode === 'task'))
const autoBaseline = ref({})
const historyOpen = ref(false)
const undoDialogOpen = ref(false)
const redoDialogOpen = ref(false)
const pendingUndo = ref(null)
const pendingRedo = ref(null)

const autoForm = useAutoSaveForm({
  entityType: 'maintenance',
  entityId: () => (canAutoSave.value ? props.task.id : 0),
  baseline: () => autoBaseline.value,
  toPatch: (collection) => {
    const patch = Object.fromEntries(Object.entries(collection).map(([field, entry]) => [field, entry.value]))
    if ('scheduled_date' in patch) patch.scheduled_date = normalizeOptionalDate(patch.scheduled_date)
    if ('completed_date' in patch) patch.completed_date = normalizeOptionalDate(patch.completed_date)
    if ('cost' in patch) patch.cost = normalizeCost(patch.cost)
    return patch
  },
  summary: (patch) => changeSummary(t, patch),
  sideEffects: () => [],
  save: (patch, meta) => {
    if (!canAutoSave.value) return Promise.resolve(null)
    return store.updateMaintenance(props.task.id, patch, { meta })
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

const dialogTitle = computed(() => {
  if (props.task) return 'Edit maintenance'
  return props.mode === 'task' ? 'Create maintenance task' : 'Create maintenance schedule'
})

const maintenanceTypeOptions = [
  { label: t('inventory.maintenanceTypeInspection'), value: 'inspection' },
  { label: t('inventory.maintenanceTypeCleaning'), value: 'cleaning' },
  { label: t('inventory.maintenanceTypeRepair'), value: 'repair' },
  { label: t('inventory.maintenanceTypeCalibration'), value: 'calibration' },
  { label: t('inventory.maintenanceTypePatTest'), value: 'pat_test' },
  { label: t('inventory.maintenanceTypeScheduled'), value: 'scheduled' },
  { label: t('inventory.maintenanceTypeModification'), value: 'modification' },
]

const maintenanceStatusOptions = [
  { label: t('inventory.maintenanceStatusScheduled'), value: 'scheduled' },
  { label: t('inventory.maintenanceStatusInProgress'), value: 'in_progress' },
  { label: t('inventory.maintenanceStatusCompleted'), value: 'completed' },
  { label: t('inventory.maintenanceStatusCanceled'), value: 'canceled' },
]

const maintenanceIntervalModeOptions = [
  { label: t('inventory.calendarTime'), value: 'calendar' },
  { label: t('inventory.runtimeHours'), value: 'runtime' },
]

const productOptions = computed(() =>
  store.products.filter(p => p.product_type !== 'rental' && !p.is_rental_product)
    .map(p => ({ label: `${p.sku} - ${p.name}`, value: p.id }))
)

const zoneById = computed(() => new Map(store.zones.map(zone => [zone.id, zone])))
const productById = computed(() => new Map(store.products.map(product => [product.id, product])))

const deviceSelectOptions = computed(() =>
  store.devices.filter(d => {
    const product = productById.value.get(d.product_id)
    return product?.product_type !== 'rental' && !product?.is_rental_product
  }).map(d => {
    const zone = zoneById.value.get(d.location_zone_id)
    const zoneName = zone?.name || 'Unassigned'
    const product = productById.value.get(d.product_id)
    const productName = product?.name || ''
    return { label: productName ? `${d.asset_tag} · ${productName} (${zoneName})` : `${d.asset_tag} (${zoneName})`, value: d.id }
  })
)

const deviceFilter = ref('')
const filteredDeviceOptions = computed(() => {
  const needle = deviceFilter.value.trim().toLowerCase()
  if (!needle) {
    return deviceSelectOptions.value
  }
  return deviceSelectOptions.value.filter(option =>
    option.label.toLowerCase().includes(needle)
  )
})

function filterDeviceOptions(val, update) {
  update(() => {
    deviceFilter.value = val
  })
}

// A cost left empty is unknown (null), not zero.
function normalizeCost(value) {
  if (value === null || value === undefined || value === '') return null
  const amount = Number(value)
  return Number.isFinite(amount) && amount >= 0 ? amount : null
}

function normalizeOptionalDate(value) {
  return value || null
}

watch(() => props.modelValue, (open) => {
  if (!open) return
  error.value = ''
  targetsExpanded.value = true
  deviceFilter.value = ''
  if (props.task) {
    form.value = {
      product_ids: props.task.product_id ? [props.task.product_id] : [],
      device_ids: props.task.device_id ? [props.task.device_id] : [],
      maintenance_type: props.task.maintenance_type || 'inspection',
      status: props.task.status || 'scheduled',
      interval_mode: props.task.interval_mode || 'calendar',
      interval_value: props.task.interval_value ?? null,
      scheduled_date: props.task.scheduled_date || '',
      completed_date: props.task.completed_date || '',
      cost: props.task.cost ?? null,
      notes: props.task.notes || '',
    }
    autoBaseline.value = { ...form.value }
  } else {
    const base = emptyForm()
    if (props.initialDeviceId) {
      base.device_ids = [props.initialDeviceId]
    }
    form.value = base
  }
})

async function save() {
  const valid = await formRef.value?.validate()
  if (!valid) return

  if (!props.task && props.mode === 'schedule' && form.value.product_ids.length === 0 && form.value.device_ids.length === 0) {
    error.value = 'Select at least one product or device'
    return
  }

  if (!props.task && props.mode === 'task' && form.value.device_ids.length === 0) {
    error.value = 'Select one device for the task'
    return
  }

  if (props.task && form.value.device_ids.length === 0) {
    error.value = 'Device is required when editing'
    return
  }

  if (canAutoSave.value) await autoForm.flush('manual-save')
  saving.value = true
  error.value = ''
  try {
    const payload = {
      device_id: form.value.device_ids[0],
      maintenance_type: form.value.maintenance_type || 'inspection',
      status: (props.task || props.mode === 'task')
        ? (form.value.status || 'scheduled')
        : 'scheduled',
      scheduled_date: normalizeOptionalDate(form.value.scheduled_date),
      completed_date: normalizeOptionalDate(form.value.completed_date),
      notes: form.value.notes || null,
    }
    if (props.task || props.mode === 'task') payload.cost = normalizeCost(form.value.cost)

    if (props.task || props.mode === 'schedule') {
      payload.interval_mode = form.value.interval_mode || 'calendar'
      payload.interval_value = form.value.interval_value
    }

    if (props.task) {
      await store.updateMaintenance(props.task.id, payload)
      $q.notify({ type: 'positive', message: 'Maintenance updated' })
    } else if (props.mode === 'task') {
      await store.createMaintenance(payload)
      $q.notify({ type: 'positive', message: 'Maintenance task created' })
    } else {
      const records = await store.bulkScheduleMaintenance({
        device_ids: form.value.device_ids,
        product_ids: form.value.product_ids,
        maintenance_type: payload.maintenance_type,
        interval_mode: payload.interval_mode,
        interval_value: payload.interval_value,
        scheduled_date: payload.scheduled_date,
        notes: payload.notes,
      })
      $q.notify({ type: 'positive', message: `${records.length} maintenance items scheduled` })
    }
    emit('saved')
    emit('update:modelValue', false)
  } catch (err) {
    error.value = err?.response?.data?.detail || 'Failed to save maintenance'
  } finally {
    saving.value = false
  }
}
</script>

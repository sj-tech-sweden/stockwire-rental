<template>
  <EcDialog
    :model-value="modelValue"
    persistent
    :title="t('inventory.completeMaintenanceTask')"
    :subtitle="task ? `${task.asset_tag || t('inventory.noAssetTag')} · ${task.maintenance_type || t('inventory.maintenance')}` : ''"
  >
    <div class="row q-col-gutter-sm">
      <div class="col-12 col-md-6"><DateField v-model="form.completed_date" :label="t('inventory.completedDate')" /></div>
      <div class="col-12 col-md-6"><CalcInput live nullable v-model="form.cost" :min="0" :label="t('inventory.maintenanceCost')" :hint="t('inventory.maintenanceCostHint')" outlined dense /></div>
      <div class="col-12"><q-input v-model="form.notes" type="textarea" autogrow :label="t('inventory.completionNotes')" outlined dense /></div>
    </div>
    <EcBanner v-if="error" tone="danger" :text="error" class="q-mt-sm" />
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" @click="emit('update:modelValue', false)" />
      <q-btn color="positive" unelevated :label="t('inventory.complete')" :loading="saving" @click="save" />
    </template>
  </EcDialog>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import DateField from './DateField.vue'
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import { useInventoryStore } from '../stores/inventory'

const props = defineProps({
  modelValue: { type: Boolean, required: true },
  task: { type: Object, default: null },
})

const emit = defineEmits(['update:modelValue', 'saved'])

const $q = useQuasar()
const { t } = useI18n()
const store = useInventoryStore()

const saving = ref(false)
const error = ref('')

const emptyForm = () => ({
  completed_date: new Date().toISOString().slice(0, 10),
  cost: null,
  notes: '',
})

const form = ref(emptyForm())

watch(() => props.modelValue, (open) => {
  if (!open) return
  error.value = ''
  form.value = {
    completed_date: props.task?.completed_date || new Date().toISOString().slice(0, 10),
    cost: props.task?.cost ?? null,
    notes: props.task?.notes || '',
  }
})

async function save() {
  const item = props.task
  if (!item?.id) return

  saving.value = true
  error.value = ''
  try {
    const completedDate = (form.value.completed_date) || new Date().toISOString().slice(0, 10)
    const notes = String(form.value.notes || '').trim() || null
    const cost = form.value.cost === null || form.value.cost === '' ? null : Number(form.value.cost)
    await store.completeMaintenance(item.id, {
      completed_date: completedDate,
      notes,
      ...(Number.isFinite(cost) && cost >= 0 ? { cost } : {}),
    })
    emit('saved')
    emit('update:modelValue', false)
    form.value = emptyForm()
    $q.notify({ type: 'positive', message: 'Maintenance completed' })
  } catch (err) {
    error.value = err?.response?.data?.detail || 'Failed to complete maintenance'
  } finally {
    saving.value = false
  }
}
</script>

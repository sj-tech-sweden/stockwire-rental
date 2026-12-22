<template>
  <q-dialog :model-value="modelValue" :maximized="isPhone" @update:model-value="emit('update:modelValue', $event)">
    <q-card :style="isPhone ? '' : 'min-width: 500px; max-width: 95vw'" class="ec-card">
      <q-card-section class="row items-center q-pb-none">
        <div class="text-h6">{{ title }}</div>
        <q-space />
        <q-btn flat round dense icon="close" :aria-label="t('app.actions.close')" @click="emit('update:modelValue', false)" />
      </q-card-section>

      <q-card-section>
        <q-linear-progress v-if="loading" indeterminate />
        <div v-else-if="!fieldRows.length" class="text-caption text-grey-7">
          {{ emptyText }}
        </div>
        <div v-for="field in fieldRows" :key="field.field_definition_id" class="q-mb-sm">
          <q-input
            v-if="field.value_type === 'text'"
            v-model="field.value"
            :label="customFieldLabel(field.label)"
            outlined
            dense
          />
          <q-input
            v-else-if="field.value_type === 'number'"
            v-model="field.value"
            :label="customFieldLabel(field.label)"
            type="number"
            outlined
            dense
          />
          <q-select
            v-else-if="field.value_type === 'boolean'"
            v-model="field.value"
            :label="customFieldLabel(field.label)"
            :options="booleanOptions"
            outlined
            dense
            emit-value
            map-options
          />
          <q-input
            v-else-if="field.value_type === 'date'"
            v-model="field.value"
            :label="customFieldLabel(field.label)"
            type="date"
            outlined
            dense
          />
          <q-select
            v-else-if="field.value_type === 'select'"
            v-model="field.value"
            :label="customFieldLabel(field.label)"
            :options="(field.options || []).map(opt => ({ label: customFieldOption(opt), value: opt }))"
            outlined
            dense
            emit-value
            map-options
            clearable
          />
        </div>
      </q-card-section>

      <q-card-actions align="right">
        <q-btn flat :label="t('app.actions.cancel')" @click="emit('update:modelValue', false)" />
        <q-btn color="primary" unelevated :label="t('app.actions.save')" :loading="saving" :disable="loading" @click="saveValues" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useCustomFieldsStore } from '../stores/customFields'
import { translateMaybePrefillCustomFieldLabel, translateMaybePrefillCustomFieldOption } from '../i18n/prefillContent'

const props = defineProps({
  modelValue: Boolean,
  // One of CUSTOM_FIELD_ENTITY_TYPES.
  entityType: { type: String, required: true },
  entityId: { type: Number, default: null },
  title: { type: String, required: true },
  emptyText: { type: String, required: true },
})

const emit = defineEmits(['update:modelValue', 'saved'])

const $q = useQuasar()
const { t } = useI18n()
const customFieldsStore = useCustomFieldsStore()
const isPhone = computed(() => $q.screen.lt.md)

const fieldRows = ref([])
const loading = ref(false)
const saving = ref(false)

const booleanOptions = computed(() => [
  { label: t('common.true'), value: 'true' },
  { label: t('common.false'), value: 'false' },
])

function customFieldLabel(label) {
  return translateMaybePrefillCustomFieldLabel(label, t)
}

function customFieldOption(option) {
  return translateMaybePrefillCustomFieldOption(option, t)
}

function showError(error) {
  $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.errorOccurred') })
}

// Counts the openings, to ignore an answer that arrives after another record was opened.
let opening = 0

async function loadFieldRows() {
  const current = ++opening
  fieldRows.value = []
  loading.value = true
  try {
    const data = await customFieldsStore.fetchEntityValues(props.entityType, props.entityId)
    if (current === opening) fieldRows.value = data.values.map(row => ({ ...row }))
  } catch (error) {
    if (current !== opening) return
    // Never show empty fields instead: saving them would delete the stored values.
    showError(error)
    emit('update:modelValue', false)
  } finally {
    if (current === opening) loading.value = false
  }
}

async function saveValues() {
  saving.value = true
  try {
    await customFieldsStore.saveEntityValues(props.entityType, props.entityId, fieldRows.value)
    emit('saved')
    emit('update:modelValue', false)
  } catch (error) {
    showError(error)
  } finally {
    saving.value = false
  }
}

watch(() => props.modelValue, (open) => {
  if (open) loadFieldRows()
  else opening += 1
})
</script>

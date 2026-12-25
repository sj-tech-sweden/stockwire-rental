<template>
  <q-card class="ec-card q-pa-md">
    <div class="row items-center q-mb-sm">
      <div class="text-subtitle1 col">{{ t('settings.customFields.title') }}</div>
      <q-btn color="primary" icon="add" :label="t('settings.customFields.newField')" unelevated @click="openCreateField" />
    </div>

    <div class="row q-col-gutter-sm q-mb-sm">
      <div class="col-12 col-md-4">
        <q-select
          v-model="activeEntityType"
          :options="entityTypeOptions"
          :label="t('settings.customFields.entityType')"
          outlined
          dense
          emit-value
          map-options
        />
      </div>
    </div>

    <DataTable
      name="custom-fields"
      :rows="filteredDefinitions"
      :columns="definitionColumns"
      row-key="id"
      :grid="compactGrid"
      :hide-header="compactGrid"
      flat
      bordered
      dense
      :loading="customFieldsStore.loading"
      :pagination="{ rowsPerPage: 50 }"
      :rows-per-page-options="[25, 50, 100, 0]"
      class="q-mb-sm"
    >
      <template #body-cell-value_type="props">
        <q-td :props="props">
          <EcStatusChip :label="props.value" tone="info" />
        </q-td>
      </template>
      <template #body-cell-is_required="props">
        <q-td :props="props">
          <EcStatusChip :label="props.value ? t('settings.customFields.required') : t('settings.customFields.optional')" :tone="props.value ? 'danger' : 'neutral'" />
        </q-td>
      </template>
      <template #body-cell-options="props">
        <q-td :props="props">{{ formatCustomFieldOptions(props.row.options) || '—' }}</q-td>
      </template>
      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" class="q-mr-xs" @click="openEditField(props.row)" />
          <q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="deleteField(props.row)" />
        </q-td>
      </template>
      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered>
            <q-card-section class="q-pb-sm">
              <div class="row items-center justify-between">
                <div class="text-subtitle2">{{ customFieldLabel(props.row.label) }}</div>
                <EcStatusChip :label="props.row.value_type" tone="info" />
              </div>
              <div class="text-caption ec-text-muted">{{ props.row.key }}</div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <div class="text-caption">{{ props.row.is_required ? t('settings.customFields.required') : t('settings.customFields.optional') }}</div>
              <div class="text-caption" v-if="(props.row.options || []).length">{{ t('settings.customFields.options') }}: {{ formatCustomFieldOptions(props.row.options) }}</div>
            </q-card-section>
            <q-card-actions align="right">
              <q-btn flat dense icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="openEditField(props.row)" />
              <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="deleteField(props.row)" />
            </q-card-actions>
          </q-card>
        </div>
      </template>
    </DataTable>
  </q-card>
  <FieldDialog
    v-model="fieldDialogOpen"
    :field="fieldDialogEditing"
    :entity-type="fieldDialogEntityType"
    @saved="onFieldSaved"
  />
</template>

<script setup>
// Settings > Custom fields.
import { computed, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { useCustomFieldsStore, CUSTOM_FIELD_ENTITY_TYPES } from '../../stores/customFields'
import { useCompactGrid } from '../../composables/useCompactGrid'
import { translateMaybePrefillCustomFieldLabel, translateMaybePrefillCustomFieldOption } from '../../i18n/prefillContent'
import FieldDialog from '../FieldDialog.vue'
import DataTable from '../DataTable.vue'

const $q = useQuasar()
const { t } = useI18n()
const compactGrid = useCompactGrid(1024)

const customFieldsStore = useCustomFieldsStore()

const entityTypeOptions = computed(() => CUSTOM_FIELD_ENTITY_TYPES.map(option => ({
  ...option,
  label: t(`settings.customFields.entityType_${option.value}`),
})))

const activeEntityType = ref('product')

const definitionColumns = computed(() => [
  { name: 'label', label: t('settings.customFields.label'), field: 'label', sortable: true, align: 'left' },
  { name: 'key', label: t('settings.customFields.key'), field: 'key', sortable: true, align: 'left' },
  { name: 'value_type', label: t('settings.customFields.type'), field: 'value_type', sortable: true, align: 'left' },
  { name: 'is_required', label: t('settings.customFields.required'), field: 'is_required', sortable: true, align: 'left' },
  { name: 'options', label: t('settings.customFields.options'), field: 'options', sortable: false, align: 'left' },
  { name: 'actions', buttons: 2, label: '', field: 'actions', align: 'right' },
])

const filteredDefinitions = computed(() =>
  customFieldsStore.definitions.filter(definition => definition.entity_type === activeEntityType.value)
)

function customFieldLabel(label) {
  return translateMaybePrefillCustomFieldLabel(label, t)
}

function customFieldOption(option) {
  return translateMaybePrefillCustomFieldOption(option, t)
}

function formatCustomFieldOptions(options) {
  return (options || []).map(option => customFieldOption(option)).join(', ')
}

const fieldDialogOpen = ref(false)
const fieldDialogEditing = ref(null)
const fieldDialogEntityType = ref(null)

function openCreateField() {
  fieldDialogEditing.value = null
  fieldDialogEntityType.value = activeEntityType.value
  fieldDialogOpen.value = true
}

function openEditField(definition) {
  fieldDialogEditing.value = definition
  fieldDialogEntityType.value = definition.entity_type
  fieldDialogOpen.value = true
}

function onFieldSaved() {
  fieldDialogOpen.value = false
  fieldDialogEditing.value = null
  fieldDialogEntityType.value = null
}

async function deleteField(definition) {
  try {
    await customFieldsStore.deleteDefinition(definition.id)
    $q.notify({ type: 'positive', message: t('settings.customFields.fieldDeleted') })
    await loadDefinitions()
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.deleteFailed') })
  }
}

async function loadDefinitions() {
  await customFieldsStore.fetchDefinitions()
}

onMounted(() => loadDefinitions())
</script>

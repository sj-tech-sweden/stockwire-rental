<template>
  <div>
    <div class="row items-center q-mb-sm">
      <div class="text-subtitle1 col">{{ t('warehouse.displays.presets') }}</div>
      <q-btn v-if="authStore.canEdit" flat color="primary" icon="add" :label="t('warehouse.displays.newPreset')" @click="openEditor(null)" />
    </div>
    <EcEmptyState v-if="!store.presets.length" :text="t('warehouse.displays.noPresets')" dense />
    <q-list v-else separator>
      <q-item v-for="preset in store.presets" :key="preset.id" class="q-px-none">
        <q-item-section>
          <q-item-label class="text-weight-medium">{{ preset.name }}</q-item-label>
          <q-item-label v-if="showUsage" caption>
            {{ t('warehouse.displays.presetUsage', { count: preset.assigned_displays, widgets: preset.layout.length }) }}
          </q-item-label>
          <q-item-label v-else caption>{{ t('warehouse.displays.presetWidgets', { widgets: preset.layout.length }) }}</q-item-label>
        </q-item-section>
        <q-item-section side>
          <div class="row no-wrap q-gutter-xs">
            <q-btn v-if="authStore.canEdit" flat dense color="primary" icon="edit" :label="t('warehouse.displays.editPreset')" @click="openEditor(preset)" />
            <q-btn
              v-if="authStore.canEdit"
              flat
              dense
              color="negative"
              icon="delete"
              :aria-label="t('warehouse.displays.deletePreset')"
              :disable="showUsage && preset.assigned_displays > 0"
              @click="confirmDelete(preset)"
            />
          </div>
        </q-item-section>
      </q-item>
    </q-list>

    <EcDialog
      v-model="editorOpen"
      persistent
      :title="editingId ? t('warehouse.displays.editPresetTitle') : t('warehouse.displays.newPresetTitle')"
      :close-label="t('app.actions.close')"
    >
      <div class="q-gutter-md">
        <q-input
          v-model="draftName"
          outlined
          dense
          :label="t('warehouse.displays.presetName')"
          :rules="[value => !!String(value || '').trim() || t('warehouse.displays.presetNameRule')]"
        />
        <div class="text-caption text-grey-7">{{ t('warehouse.displays.presetWidgetsSummary', { count: visibleCount }) }}</div>
        <q-btn flat color="primary" icon="dashboard_customize" :label="t('warehouse.displays.chooseWidgets')" @click="widgetsOpen = true" />
      </div>
      <template #actions>
        <q-btn flat :label="t('warehouse.layout.cancel')" @click="editorOpen = false" />
        <q-btn unelevated color="primary" :label="t('warehouse.displays.save')" :loading="saving" :disable="!draftName.trim()" @click="save" />
      </template>
    </EcDialog>

    <WarehouseLayoutDialog v-model="widgetsOpen" :layout="draftLayout" @save="draftLayout = $event" />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import { useAuthStore } from '../../stores/auth'
import { useDashboardPresetsStore } from '../../stores/dashboardPresets'
import { layoutFromPreset, PRESET_WIDGET_IDS, presetFromLayout } from '../../utils/warehouse-dashboard'
import WarehouseLayoutDialog from './WarehouseLayoutDialog.vue'
import { confirm } from '../../utils/confirm'

defineProps({
  showUsage: { type: Boolean, default: true },
})

const emit = defineEmits(['saved'])
const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const store = useDashboardPresetsStore()

const editorOpen = ref(false)
const editingId = ref(null)
const draftName = ref('')
const draftLayout = ref([])
const widgetsOpen = ref(false)
const saving = ref(false)

const visibleCount = computed(() => draftLayout.value.filter(item => item.visible).length)

function notifyError(error) {
  $q.notify({ type: 'negative', message: error?.response?.data?.detail || error.message, position: 'top' })
}

// New presets start from the warehouse default: the job widgets visible, the rest hidden.
const STARTER_LAYOUT = [
  { id: 'packing_today', visible: true, span: 'full' },
  { id: 'this_week', visible: true, span: 'wide' },
  { id: 'case_alerts', visible: true, span: 'compact' },
  { id: 'returns_due', visible: true, span: 'compact' },
  { id: 'shortages', visible: true, span: 'compact' },
  { id: 'live_activity', visible: true, span: 'wide' },
]

function openEditor(preset) {
  editingId.value = preset?.id ?? null
  draftName.value = preset?.name ?? ''
  draftLayout.value = layoutFromPreset(preset ? preset.layout : STARTER_LAYOUT, PRESET_WIDGET_IDS)
  editorOpen.value = true
}

async function save() {
  saving.value = true
  const payload = { name: draftName.value.trim(), layout: presetFromLayout(draftLayout.value) }
  try {
    if (editingId.value) await store.updatePreset(editingId.value, payload)
    else await store.createPreset(payload)
    editorOpen.value = false
    $q.notify({ type: 'positive', message: t('warehouse.displays.presetSaved'), position: 'top' })
    emit('saved')
  } catch (error) {
    notifyError(error)
  } finally {
    saving.value = false
  }
}

function confirmDelete(preset) {
  confirm($q, t, {
    title: t('warehouse.displays.deletePreset'),
    message: t('warehouse.displays.deletePresetConfirm', { name: preset.name }),
    okLabel: t('app.actions.delete'),
    danger: true,
  }).onOk(async () => {
    try {
      await store.deletePreset(preset.id)
      $q.notify({ type: 'positive', message: t('warehouse.displays.presetDeleted'), position: 'top' })
    } catch (error) {
      notifyError(error)
    }
  })
}

defineExpose({ openEditor })
</script>

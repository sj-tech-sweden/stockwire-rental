<template>
  <q-dialog :model-value="modelValue" @update:model-value="$emit('update:modelValue', $event)">
    <q-card style="min-width: 320px; max-width: 520px">
      <q-card-section class="row items-center q-gutter-sm">
        <q-icon name="undo" color="primary" size="24px" />
        <div class="text-h6">{{ direction === 'undo' ? t('autosave.undoTitle') : t('autosave.redoTitle') }}</div>
      </q-card-section>
      <q-separator />
      <q-card-section>
        <div class="text-subtitle2 q-mb-xs">{{ entry?.summary }}</div>
        <div class="text-caption text-grey q-mb-md">
          {{ t('autosave.changeBy') }} {{ entry?.actor_name }} · {{ formatDate(entry?.created_at) }}
        </div>

        <div class="text-overline">{{ t('autosave.willUndo') }}</div>
        <q-list dense>
          <q-item v-for="field in changedFields" :key="field">
            <q-item-section avatar><q-icon name="arrow_back" size="16px" color="positive" /></q-item-section>
            <q-item-section>
              <q-item-label>{{ field }}</q-item-label>
              <q-item-label caption>{{ displayValue(entry?.changes?.[field]?.[direction === 'undo' ? 'after' : 'before']) }} → {{ displayValue(entry?.changes?.[field]?.[direction === 'undo' ? 'before' : 'after']) }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-item v-if="!changedFields.length">
            <q-item-section class="text-caption text-grey">{{ entry?.summary }}</q-item-section>
          </q-item>
        </q-list>

        <div class="text-overline q-mt-md">{{ t('autosave.willNotUndo') }}</div>
        <q-list dense v-if="sideEffects.length">
          <q-item v-for="effect in sideEffects" :key="effect">
            <q-item-section avatar><q-icon name="block" size="16px" color="warning" /></q-item-section>
            <q-item-section>
              <q-item-label>{{ effect }}</q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
        <div v-else class="text-caption text-grey">{{ t('autosave.noSideEffects') }}</div>
        <div class="text-caption text-grey q-mt-sm">{{ t('autosave.sideEffectNote') }}</div>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn flat :label="t('common.cancel')" color="primary" v-close-popup @click="$emit('cancel')" />
        <q-btn unelevated :label="t('autosave.continue')" color="primary" @click="$emit('confirm')" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  entry: { type: Object, default: null },
  direction: { type: String, default: 'undo' },
})
defineEmits(['update:modelValue', 'confirm', 'cancel'])

const { t } = useI18n()
const changedFields = computed(() => Object.keys(props.entry?.changes || {}))
const sideEffects = computed(() => props.entry?.side_effects || [])

function formatDate(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString(displayLocale())
}

function displayValue(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
</script>

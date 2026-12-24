<template>
  <q-dialog :model-value="modelValue" @update:model-value="$emit('update:modelValue', $event)" position="right">
    <q-card style="width: 420px; max-width: 90vw; height: 100vh">
      <q-card-section class="row items-center">
        <div class="text-h6">{{ t('autosave.historyTitle') }}</div>
        <q-space />
        <q-btn flat round dense icon="close" :aria-label="t('app.actions.close')" v-close-popup />
      </q-card-section>
      <q-separator />
      <q-card-section class="q-pa-none scroll">
        <div v-if="!history.length" class="q-pa-lg text-center text-grey">
          {{ t('autosave.historyEmpty') }}
        </div>
        <q-list v-else separator>
          <q-item v-for="entry in history" :key="entry.id">
            <q-item-section avatar top>
              <q-icon :name="entry.state === 'undone' ? 'undo' : (entry.source === 'undo' ? 'undo' : 'edit')"
                      :color="entry.state === 'undone' ? 'warning' : 'primary'" />
            </q-item-section>
            <q-item-section>
              <q-item-label :class="{ 'text-strike': entry.state === 'undone' }">{{ entry.summary }}</q-item-label>
              <q-item-label caption>{{ entry.actor_name }} · {{ formatDate(entry.created_at) }}</q-item-label>
              <q-item-label v-if="Object.keys(entry.changes || {}).length" caption>
                {{ t('autosave.changedFields') }}: {{ Object.keys(entry.changes).join(', ') }}
              </q-item-label>
              <div class="q-mt-xs row q-gutter-x-sm">
                <q-btn
                  v-if="entry.can_undo"
                  flat dense no-caps size="sm"
                  :label="t('autosave.undo')"
                  @click="$emit('undo', entry)"
                />
                <q-btn
                  v-if="entry.state === 'undone'"
                  flat dense no-caps size="sm"
                  :label="t('autosave.redo')"
                  @click="$emit('redo', entry)"
                />
              </div>
            </q-item-section>
          </q-item>
        </q-list>
      </q-card-section>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'

import { useAutoSaveStore } from '../stores/autoSave'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  sessionKey: { type: String, required: true },
})
defineEmits(['update:modelValue', 'undo', 'redo'])

const { t } = useI18n()
const autoSaveStore = useAutoSaveStore()
const history = computed(() => autoSaveStore.getSession(props.sessionKey)?.history || [])

function formatDate(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString(displayLocale())
}
</script>

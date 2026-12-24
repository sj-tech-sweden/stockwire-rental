<template>
  <EcDialog
    :model-value="modelValue"
    position="right"
    :maximized="$q.screen.lt.sm"
    size="sm"
    fill
    :title="t('autosave.historyTitle')"
    :close-label="t('app.actions.close')"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <EcEmptyState v-if="!history.length" :text="t('autosave.historyEmpty')" dense />
    <q-list v-else separator class="col scroll">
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
  </EcDialog>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'

import { useAutoSaveStore } from '../stores/autoSave'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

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

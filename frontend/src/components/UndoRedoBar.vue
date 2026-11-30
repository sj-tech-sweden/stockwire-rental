<template>
  <div class="row items-center no-wrap q-gutter-x-xs">
    <q-btn
      flat
      dense
      round
      size="sm"
      icon="undo"
      color="primary"
      :disable="!undoable || busy"
      :aria-label="t('autosave.undo')"
      @click="$emit('undo', undoable)"
    >
      <q-tooltip v-if="undoable">{{ t('autosave.undo') }}: {{ undoable.summary }}</q-tooltip>
    </q-btn>
    <q-btn
      flat
      dense
      round
      size="sm"
      icon="redo"
      color="primary"
      :disable="!redoable || busy"
      :aria-label="t('autosave.redo')"
      @click="$emit('redo', redoable)"
    >
      <q-tooltip v-if="redoable">{{ t('autosave.redo') }}: {{ redoable.summary }}</q-tooltip>
    </q-btn>
    <q-btn
      flat
      dense
      round
      size="sm"
      icon="history"
      color="primary"
      :aria-label="t('autosave.history')"
      @click="$emit('history')"
    >
      <q-tooltip>{{ t('autosave.history') }}</q-tooltip>
    </q-btn>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useAutoSaveStore } from '../stores/autoSave'

const props = defineProps({
  sessionKey: { type: String, required: true },
})
defineEmits(['undo', 'redo', 'history'])

const { t } = useI18n()
const autoSaveStore = useAutoSaveStore()
const session = computed(() => autoSaveStore.getSession(props.sessionKey))
const undoable = computed(() => (session.value?.history || []).find(entry => entry.state === 'applied' && entry.can_undo) || null)
const redoable = computed(() => (session.value?.history || []).find(entry => entry.state === 'undone' && entry.can_undo) || null)
const busy = computed(() => Boolean(session.value?.busy))
</script>

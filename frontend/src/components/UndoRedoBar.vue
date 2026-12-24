<template>
  <EcUndoRedo
    :can-undo="Boolean(undoable)"
    :can-redo="Boolean(redoable)"
    :busy="busy"
    :undo-tip="undoable ? `${t('autosave.undo')}: ${undoable.summary}` : ''"
    :redo-tip="redoable ? `${t('autosave.redo')}: ${redoable.summary}` : ''"
    :labels="{ undo: t('autosave.undo'), redo: t('autosave.redo'), history: t('autosave.history') }"
    @undo="$emit('undo', undoable)"
    @redo="$emit('redo', redoable)"
    @history="$emit('history')"
  />
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcUndoRedo from '@sj-tech-sweden/ui/vue/EcUndoRedo.vue'

import { useAutoSaveStore } from '../stores/autoSave'

const props = defineProps({
  sessionKey: { type: String, required: true },
})
defineEmits(['undo', 'redo', 'history'])

const { t } = useI18n()
const autoSaveStore = useAutoSaveStore()
const session = computed(() => autoSaveStore.getSession(props.sessionKey))
const undoable = computed(() => (session.value?.history || []).find(entry => entry.state === 'applied' && entry.can_undo) || null)
const redoable = computed(() => (session.value?.history || []).find(entry => entry.state === 'undone') || null)
const busy = computed(() => Boolean(session.value?.busy))
</script>

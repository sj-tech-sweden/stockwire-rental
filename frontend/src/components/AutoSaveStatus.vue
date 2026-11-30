<template>
  <div class="row items-center no-wrap q-gutter-x-xs" :data-status="session?.status || 'saved'">
    <q-spinner v-if="session?.status === 'saving'" size="14px" color="primary" />
    <q-icon v-else :name="icon" :color="color" size="16px" />
    <span class="text-caption gt-xs" :class="textClass">{{ label }}</span>
    <q-btn
      v-if="session?.status === 'error'"
      flat
      dense
      no-caps
      size="sm"
      color="negative"
      :label="t('autosave.retry')"
      @click="retry"
    />
    <q-tooltip v-if="session?.error" class="bg-negative text-white">{{ session.error }}</q-tooltip>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useAutoSaveStore } from '../stores/autoSave'

const props = defineProps({
  sessionKey: { type: String, required: true },
})

const { t } = useI18n()
const autoSaveStore = useAutoSaveStore()
const session = computed(() => autoSaveStore.getSession(props.sessionKey))

const icon = computed(() => ({
  unsaved: 'edit_note',
  saving: 'sync',
  saved: 'cloud_done',
  error: 'cloud_off',
}[session.value?.status] || 'cloud_done'))
const color = computed(() => ({
  unsaved: 'warning',
  saving: 'primary',
  saved: 'positive',
  error: 'negative',
}[session.value?.status] || 'positive'))
const textClass = computed(() => `text-${color.value}`)
const label = computed(() => {
  const status = session.value?.status || 'saved'
  if (status === 'error') return t('autosave.error')
  if (status === 'unsaved') return t('autosave.unsaved')
  if (status === 'saving') return t('autosave.saving')
  return t('autosave.saved')
})

function retry() {
  void autoSaveStore.flush(props.sessionKey, 'retry')
}
</script>

<template>
  <div v-if="restoreState.closed" class="restore-overlay column flex-center text-center q-pa-lg" role="alert">
    <q-spinner color="primary" size="48px" class="q-mb-lg" />
    <div class="text-h6 q-mb-sm">{{ t('backup.closed.title') }}</div>
    <div class="text-body2 ec-text-muted q-mb-md">{{ t('backup.closed.text') }}</div>
    <div v-if="stepText" class="text-body2">{{ stepText }}</div>
  </div>
</template>

<script setup>
// Covers the whole app while a backup is being restored.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { restoreState } from '../services/restore'
import { stepLabel } from '../utils/backup-text'

const { t, te } = useI18n()
const stepText = computed(() => stepLabel({ t, te }, restoreState.step))
</script>

<style scoped>
.restore-overlay {
  position: fixed;
  inset: 0;
  z-index: 10000;
  background: var(--ec-bg);
  color: var(--ec-text);
}
</style>

<template>
  <div class="text-center">
    <EcBanner v-if="error" tone="danger" :text="error" class="q-mb-sm" />
    <div class="text-caption ec-text-muted">{{ t('backup.setup.text') }}</div>
    <BackupUploadButton @uploaded="open" />
    <q-list v-if="store.backups.length" bordered separator dense class="text-left rounded-borders q-mt-sm">
      <q-item v-for="backup in store.backups.slice(0, 5)" :key="backup.name" clickable @click="open(backup.name)">
        <q-item-section>
          <q-item-label>{{ new Date(backup.created_at).toLocaleString(displayLocale()) }}</q-item-label>
          <q-item-label caption>{{ t(`backup.kinds.${backup.kind}`) }}</q-item-label>
        </q-item-section>
        <q-item-section side>{{ t('backup.restore.action') }}</q-item-section>
      </q-item>
    </q-list>
    <BackupRestoreDialog v-model="dialogOpen" :name="chosen" setup />
  </div>
</template>

<script setup>
// On a new server: start from a backup instead of an empty install.
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import { displayLocale } from '../utils/display-locale'

import { takeRestoreFailure } from '../services/restore'
import { useBackupsStore } from '../stores/backups'
import { backupErrorText } from '../utils/backup-text'
import BackupRestoreDialog from './BackupRestoreDialog.vue'
import BackupUploadButton from './BackupUploadButton.vue'

const i18n = useI18n()
const { t } = i18n
const store = useBackupsStore()
const dialogOpen = ref(false)
const chosen = ref('')
const error = ref('')

function open(name) {
  chosen.value = name
  dialogOpen.value = true
}

onMounted(async () => {
  store.fetchList().catch(() => {})
  const code = await takeRestoreFailure().catch(() => null)
  if (code) error.value = backupErrorText(i18n, code)
})
</script>

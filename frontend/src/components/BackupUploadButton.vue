<template>
  <div>
    <input ref="input" type="file" accept=".tar,.age" hidden data-test="backup-file" @change="send">
    <q-btn
      flat
      no-caps
      color="primary"
      icon="upload_file"
      :label="t('backup.upload')"
      :loading="progress !== null"
      :disable="disable"
      @click="input.click()"
    >
      <template #loading>{{ t('backup.uploading', { percent: Math.round((progress || 0) * 100) }) }}</template>
    </q-btn>
  </div>
</template>

<script setup>
// Sends a backup file from this computer to the server's list.
import { ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'

import { useBackupsStore } from '../stores/backups'
import { requestErrorText } from '../utils/backup-text'

defineProps({ disable: Boolean })
const emit = defineEmits(['uploaded'])

const $q = useQuasar()
const i18n = useI18n()
const { t } = i18n
const store = useBackupsStore()
const input = ref(null)
const progress = ref(null)

async function send(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  progress.value = 0
  try {
    emit('uploaded', await store.upload(file, (value) => { progress.value = value }))
  } catch (error) {
    $q.notify({ type: 'negative', message: requestErrorText(i18n, error) })
  } finally {
    progress.value = null
  }
}
</script>

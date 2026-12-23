<template>
  <q-dialog :model-value="Boolean(backupKey)" persistent>
    <q-card class="ec-card" style="width: 520px; max-width: 95vw">
      <q-card-section>
        <div class="text-h6">{{ t('backup.key.title', { place }) }}</div>
      </q-card-section>
      <q-card-section class="q-pt-none">
        <div class="text-body2 q-mb-md">{{ t('backup.key.text') }}</div>
        <div class="row items-center no-wrap q-pa-sm q-mb-md backup-key">
          <code class="col" data-test="backup-key">{{ backupKey }}</code>
          <q-btn flat round dense icon="content_copy" color="primary" :aria-label="t('app.actions.copy')" @click="copy" />
        </div>
        <q-checkbox v-if="isNew" v-model="saved" :label="t('backup.key.saved')" data-test="key-saved" />
      </q-card-section>
      <q-card-actions align="right">
        <q-btn v-if="isNew" flat :label="t('app.actions.cancel')" @click="emit('cancel')" />
        <q-btn
          color="primary"
          unelevated
          :disable="isNew && !saved"
          :label="isNew ? t('backup.key.use') : t('app.actions.close')"
          data-test="use-key"
          @click="emit('done')"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
// Shows the key of an encrypted backup place, to copy into a password manager.
import { ref, watch } from 'vue'
import { copyToClipboard, useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  // Empty: closed.
  backupKey: { type: String, default: '' },
  place: { type: String, default: '' },
  isNew: Boolean,
})
const emit = defineEmits(['done', 'cancel'])

const $q = useQuasar()
const { t } = useI18n()
const saved = ref(false)

watch(() => props.backupKey, () => { saved.value = false })

async function copy() {
  try {
    await copyToClipboard(props.backupKey)
    $q.notify({ type: 'positive', message: t('backup.key.copied') })
  } catch {
    $q.notify({ type: 'negative', message: t('backup.key.copyFailed') })
  }
}
</script>

<style scoped>
.backup-key {
  border: 1px solid var(--ec-border, rgba(128, 128, 128, 0.4));
  border-radius: 6px;
}
.backup-key code {
  overflow-wrap: anywhere;
  font-size: 1rem;
}
</style>

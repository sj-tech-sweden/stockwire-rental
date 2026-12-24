<template>
  <EcDialog :model-value="Boolean(backupKey)" persistent :title="t('backup.key.title', { place })">
    <div class="text-body2 q-mb-md">{{ t('backup.key.text') }}</div>
    <CopyField :value="backupKey" :label="t('backup.key.label')" type="textarea" autogrow input-style="font-family: monospace" class="q-mb-md" data-test="backup-key" />
    <q-checkbox v-if="isNew" v-model="saved" :label="t('backup.key.saved')" data-test="key-saved" />
    <template #actions>
      <q-btn v-if="isNew" flat :label="t('app.actions.cancel')" @click="emit('cancel')" />
      <q-btn
        color="primary"
        unelevated
        :disable="isNew && !saved"
        :label="isNew ? t('backup.key.use') : t('app.actions.close')"
        data-test="use-key"
        @click="emit('done')"
      />
    </template>
  </EcDialog>
</template>

<script setup>
// Shows the key of an encrypted backup place, to copy into a password manager.
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import CopyField from './CopyField.vue'

const props = defineProps({
  // Empty: closed.
  backupKey: { type: String, default: '' },
  place: { type: String, default: '' },
  isNew: Boolean,
})
const emit = defineEmits(['done', 'cancel'])

const { t } = useI18n()
const saved = ref(false)

watch(() => props.backupKey, () => { saved.value = false })
</script>

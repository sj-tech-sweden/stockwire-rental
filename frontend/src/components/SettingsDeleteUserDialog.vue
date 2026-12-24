<template>
  <EcDialog :model-value="modelValue" persistent @update:model-value="emit('update:modelValue', $event)" :title="t('app.actions.delete')" size="sm">
    {{ t('settings.auth.deleteUserPrompt', { name: user?.full_name }) }}
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" @click="emit('update:modelValue', false)" />
      <q-btn color="negative" unelevated :loading="saving" :label="t('users.delete')" @click="doDelete" />
    </template>
  </EcDialog>
</template>

<script setup>
import { ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import { useAuthStore } from '../stores/auth'

const props = defineProps({
  modelValue: Boolean,
  user: { type: Object, default: null },
})

const emit = defineEmits([
  'update:modelValue',
  'deleted',
])

const $q = useQuasar()
const { t } = useI18n()
const authStore = useAuthStore()

const saving = ref(false)

async function doDelete() {
  if (!props.user) return
  saving.value = true
  try {
    await authStore.deleteUser(props.user.id)
    emit('update:modelValue', false)
    $q.notify({ type: 'positive', message: t('settings.auth.userDeleted') })
    emit('deleted')
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.deleteFailed') })
  } finally {
    saving.value = false
  }
}
</script>

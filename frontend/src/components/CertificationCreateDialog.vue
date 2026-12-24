<template>
  <EcDialog :model-value="modelValue" persistent @update:model-value="emit('update:modelValue', $event)" :title="t('crew.createCertification')" size="sm">
    <q-form ref="formRef" @submit.prevent="saveCertification">
      <q-input
        v-model="form.name"
        :label="t('crew.certificationName')"
        outlined
        dense
        class="q-mb-sm"
        :rules="[v => !!v || t('common.required')]"
      />
      <q-input
        v-model="form.category"
        :label="t('crew.certificationCategory')"
        outlined
        dense
      />

      <EcBanner v-if="dialogError" tone="danger" :text="dialogError" class="q-mt-sm" />
    </q-form>
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" @click="emit('update:modelValue', false)" />
      <q-btn color="primary" unelevated :label="t('app.actions.create')" :loading="saving" @click="saveCertification" />
    </template>
  </EcDialog>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import { useCrewStore } from '../stores/crew'

const props = defineProps({
  modelValue: Boolean,
})

const emit = defineEmits(['update:modelValue', 'saved'])

const $q = useQuasar()
const { t } = useI18n()
const store = useCrewStore()

const saving = ref(false)
const dialogError = ref('')
const formRef = ref(null)

const emptyForm = () => ({ name: '', category: '' })
const form = ref(emptyForm())

async function saveCertification() {
  const valid = await formRef.value?.validate()
  if (!valid) return

  saving.value = true
  dialogError.value = ''
  try {
    const saved = await store.createCertification({
      name: form.value.name.trim(),
      category: form.value.category?.trim() || null,
    })
    emit('update:modelValue', false)
    $q.notify({ type: 'positive', message: t('crew.certificationCreated') })
    emit('saved', saved)
  } catch (error) {
    dialogError.value = error?.response?.data?.detail || t('crew.failedSaveCertification') || t('common.errorOccurred')
  } finally {
    saving.value = false
  }
}

watch(() => props.modelValue, (open) => {
  if (open) {
    form.value = emptyForm()
    dialogError.value = ''
  }
})
</script>

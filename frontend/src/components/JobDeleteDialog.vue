<template>
  <EcDialog :model-value="modelValue" persistent @update:model-value="emit('update:modelValue', $event)" :title="t('app.actions.delete')" size="sm">
    {{ t('jobs.deletePrompt', { code: job?.job_code || '' }) }}
    <div v-if="unitsOut" class="q-mt-sm text-negative">{{ t('jobs.itemsStillOut', { count: unitsOut }) }}</div>
    <div v-else-if="prepacked" class="q-mt-sm">{{ t('warehouse.prepack.closeLeftToLoad', { count: prepacked }, prepacked) }} {{ t('warehouse.prepack.closeHint') }}</div>
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" @click="emit('update:modelValue', false)" />
      <q-btn v-if="authStore.canEdit" color="negative" unelevated :label="t('jobs.delete')" :loading="saving" :disable="unitsOut > 0" @click="doDelete" />
    </template>
  </EcDialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import { useJobsStore } from '../stores/jobs'
import { useAuthStore } from '../stores/auth'
import { usePrepackingStore } from '../stores/prepacking'
import { countUnits } from '../utils/job-cases'
import { unitsOutOnJob } from '../utils/job-requirements'

const props = defineProps({
  modelValue: Boolean,
  job: { type: Object, default: null },
})

const emit = defineEmits([
  'update:modelValue',
  'deleted',
])

const $q = useQuasar()
const { t } = useI18n()
const jobsStore = useJobsStore()
const authStore = useAuthStore()
const prepacking = usePrepackingStore()

const saving = ref(false)
// The server refuses to delete a job with anything still out; say so up front.
const unitsOut = computed(() => (props.job?.id ? unitsOutOnJob(jobsStore.requirements, props.job.id) : 0))
const prepacked = computed(() => countUnits(prepacking.prepacked[props.job?.id]?.lines || []))

watch(() => props.modelValue, open => {
  if (open && props.job?.id) void prepacking.refresh('prepacked', props.job.id)
}, { immediate: true })

async function doDelete() {
  saving.value = true
  try {
    await jobsStore.deleteJob(props.job.id)
    emit('update:modelValue', false)
    $q.notify({ type: 'positive', message: t('jobs.jobDeleted') })
    emit('deleted')
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.deleteFailed') })
  } finally {
    saving.value = false
  }
}
</script>

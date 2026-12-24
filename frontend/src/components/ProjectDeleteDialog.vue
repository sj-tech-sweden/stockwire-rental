<template>
  <EcDialog v-model="dialogOpen" persistent :title="t('app.actions.delete')" size="sm">
    {{ t('projects.deletePrompt', { name: project?.name || '' }) }}
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" v-close-popup />
      <q-btn color="negative" :label="t('projects.delete')" :loading="deleting" unelevated @click="confirmDelete" />
    </template>
  </EcDialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'

import { useProjectsStore } from '../stores/projects'

const props = defineProps({
  modelValue: Boolean,
  project: { type: Object, default: null },
})

const emit = defineEmits(['update:modelValue', 'deleted'])

const $q = useQuasar()
const { t } = useI18n()
const projectsStore = useProjectsStore()

const dialogOpen = computed({ get: () => props.modelValue, set: v => emit('update:modelValue', v) })
const deleting = ref(false)

async function confirmDelete() {
  deleting.value = true
  try {
    await projectsStore.deleteProject(props.project.id)
    emit('deleted')
    dialogOpen.value = false
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.errorOccurred') })
  } finally {
    deleting.value = false
  }
}
</script>

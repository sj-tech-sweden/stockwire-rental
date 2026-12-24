<template>
  <SearchSelect
    :model-value="modelValue"
    :options="options"
    :label="t('jobs.jobOwner')"
    :hint="t('jobs.jobOwnerHint')"
    clearable
    :disable="disable"
    data-test="job-owner"
    @update:model-value="value => emit('update:modelValue', value)"
  />
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'

import { useAuthStore } from '../stores/auth'
import SearchSelect from './SearchSelect.vue'

// The person responsible for a job. Notifications about the job go to the owner.
const props = defineProps({
  modelValue: { type: Number, default: null },
  disable: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const authStore = useAuthStore()

const options = computed(() => (authStore.users || [])
  // Someone who has left can't be chosen, but still shows on the jobs they own.
  .filter(user => user.is_active || user.id === props.modelValue)
  .map(user => ({ label: user.full_name || user.email, value: user.id }))
  .sort((a, b) => a.label.localeCompare(b.label)))

onMounted(() => {
  // Without the list the field only lacks its names, so the job page must still open.
  if (!authStore.users?.length) authStore.fetchUsers().catch(() => {})
})
</script>

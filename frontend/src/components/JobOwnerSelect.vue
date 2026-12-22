<template>
  <q-select
    :model-value="modelValue"
    :options="filteredOptions"
    :label="t('jobs.jobOwner')"
    :hint="t('jobs.jobOwnerHint')"
    outlined
    dense
    clearable
    use-input
    fill-input
    hide-selected
    input-debounce="0"
    emit-value
    map-options
    :disable="disable"
    data-test="job-owner"
    @filter="filterOptions"
    @update:model-value="value => emit('update:modelValue', value)"
  />
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useAuthStore } from '../stores/auth'

// The person responsible for a job. Notifications about the job go to the owner.
const props = defineProps({
  modelValue: { type: Number, default: null },
  disable: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const authStore = useAuthStore()
const needle = ref('')

const options = computed(() => (authStore.users || [])
  // Someone who has left can't be chosen, but still shows on the jobs they own.
  .filter(user => user.is_active || user.id === props.modelValue)
  .map(user => ({ label: user.full_name || user.email, value: user.id }))
  .sort((a, b) => a.label.localeCompare(b.label)))

const filteredOptions = computed(() => options.value.filter(option => option.label.toLowerCase().includes(needle.value)))

function filterOptions(value, update) {
  update(() => { needle.value = value.trim().toLowerCase() })
}

onMounted(() => {
  // Without the list the field only lacks its names, so the job page must still open.
  if (!authStore.users?.length) authStore.fetchUsers().catch(() => {})
})
</script>

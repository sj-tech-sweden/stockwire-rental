<template>
  <!-- A change that the assistant wants to make. Nothing is saved before Allow. -->
  <div class="assistant-change q-pa-sm q-mb-xs" data-test="assistant-change">
    <div class="text-subtitle2">{{ title }}</div>
    <ul v-if="call.subject?.length" class="q-pl-md q-my-xs">
      <li v-for="(name, index) in call.subject" :key="index">{{ name }}</li>
    </ul>
    <div v-for="field in fields" :key="field.label" class="text-body2">
      <span class="ec-text-muted">{{ field.label }}:</span> {{ field.value }}
    </div>
    <div v-if="call.status === 'waiting'" class="row justify-end q-gutter-sm q-mt-xs">
      <q-btn flat dense no-caps :label="t('assistant.decline')" @click="emit('answer', false)" />
      <q-btn unelevated dense no-caps color="primary" class="q-px-sm" :label="t('assistant.allow')" @click="emit('answer', true)" />
    </div>
    <div v-else class="text-caption ec-text-muted">{{ call.approved ? t('assistant.allowed') : t('assistant.declined') }}</div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { changeTitle } from '../utils/assistant-changes'

const props = defineProps({ call: { type: Object, required: true } })
const emit = defineEmits(['answer'])
const { t } = useI18n()

// The other arguments, such as the id of a line, are in the subject by name.
const LABELS = {
  job_code: 'jobs.jobCode',
  customer: 'jobs.customer',
  name: 'customers.name',
  manufacturer: 'inventory.manufacturer',
  category: 'inventory.category',
  quantity: 'inventory.quantity',
  start_date: 'jobs.startDate',
  end_date: 'jobs.endDate',
  venue: 'jobs.venue',
  email: 'persons.email',
  phone: 'customers.phone',
  address: 'customers.address',
  postal_code: 'customers.postalCode',
  city: 'customers.city',
  country: 'customers.country',
  title: 'defects.columnTitle',
  description: 'jobs.description',
  severity: 'defects.columnSeverity',
  status: 'defects.columnStatus',
  label: 'reports.label',
  notes: 'jobs.notes',
}

const title = computed(() => changeTitle(t, props.call))
const fields = computed(() => Object.entries(LABELS)
  .filter(([name]) => name in (props.call.args || {}))
  // An empty value empties the field, so it is shown too.
  .map(([name, key]) => ({ label: t(key), value: props.call.args[name] || '–' })))
</script>

<style scoped>
.assistant-change {
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius-sm);
}
</style>

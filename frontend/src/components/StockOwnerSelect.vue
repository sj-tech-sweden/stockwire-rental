<template>
  <SearchSelect
    v-if="owners.length > 1"
    :model-value="modelValue"
    :options="ownerOptions(t, owners)"
    :label="label || t('bulkStock.whoseUnits')"
    data-test="stock-owner"
    @update:model-value="value => emit('update:modelValue', value ?? null)"
  />
</template>

<script setup>
import { useI18n } from 'vue-i18n'

import SearchSelect from './SearchSelect.vue'
import { ownerOptions } from '../utils/bulk-stock'

// Whose units of a product counted by quantity. Only shown when several owners have some.
defineProps({
  modelValue: { type: Number, default: null },
  // [{ owner_crew_id, owner_name, quantity }], as the server lists them.
  owners: { type: Array, default: () => [] },
  label: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue'])
const { t } = useI18n()
</script>

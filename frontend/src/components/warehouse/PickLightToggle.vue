<template>
  <q-btn-toggle
    :model-value="modelValue"
    dense
    unelevated
    toggle-color="primary"
    :options="options"
    :aria-label="t('warehouse.packing.lightsLabel')"
    @update:model-value="value => emit('update:modelValue', value)"
  />
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

defineProps({
  modelValue: { type: Number, default: 0 },
})
const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const options = computed(() => [
  { label: t('warehouse.packing.lightsOff'), value: 0 },
  { label: '1', value: 1 },
  { label: '3', value: 3 },
  { label: '5', value: 5 },
])
</script>

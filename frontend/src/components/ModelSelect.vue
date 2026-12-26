<template>
  <EcSelect
    :model-value="modelValue === INHERIT ? NOTHING_HERE : modelValue" :options="choices" :empty-label="t('inventory.models.noMatch')"
    @update:model-value="value => $emit('update:modelValue', value === NOTHING_HERE ? INHERIT : value)"
  >
    <template v-for="(_, name) in $slots" :key="name" #[name]><slot :name="name" /></template>
  </EcSelect>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcSelect from '@sj-tech-sweden/ui/vue/EcSelect.vue'
import { groupOfModel } from '@sj-tech-sweden/3d-models'
import { groupName } from '@sj-tech-sweden/3d-models/names'
import { INHERIT } from '../composables/useModelChoice'

// The list of 3D models to choose from. Typing finds a model by its name or its group.
const props = defineProps({
  modelValue: { type: String, default: null },
  options: { type: Array, required: true }, // { value, label }
})
defineEmits(['update:modelValue'])
const { t, locale } = useI18n()

// EcSelect takes an empty text for no choice at all, but here it is an option with a name.
const NOTHING_HERE = ':inherit'
const choices = computed(() => props.options.map(({ value, label }) => {
  const group = groupOfModel(value)
  return { value: value === INHERIT ? NOTHING_HERE : value, label, caption: group ? groupName(group, locale.value) : '' }
}))
</script>

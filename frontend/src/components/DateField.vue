<template>
  <EcDateField ref="field" :labels="labels" @update:model-value="onUpdate" @blur="emit('blur')" />
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import EcDateField from '@sj-tech-sweden/ui/vue/EcDateField.vue'

// The date field of the app: the shared field from @sj-tech-sweden/ui with the texts of this app. Use it for
// every date, and add `time` for a date with a time. All other props pass through.
const emit = defineEmits(['update:modelValue', 'blur'])
const { t } = useI18n()

const field = ref(null)
const labels = computed(() => ({
  pick: t('common.pickDate'),
  invalid: t('common.invalidDate'),
  done: t('app.actions.done'),
  clear: t('app.actions.remove'),
}))

function onUpdate(value) {
  emit('update:modelValue', value)
  // Auto-save waits until the field is left. A date from the calendar is finished at once.
  if (!field.value?.$el.contains(document.activeElement)) emit('blur')
}
</script>

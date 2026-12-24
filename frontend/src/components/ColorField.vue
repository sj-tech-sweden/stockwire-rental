<template>
  <EcColorField :labels="labels" :presets="DEFAULT_PALETTE" @update:model-value="onUpdate" />
</template>

<script setup>
import { computed, useAttrs } from 'vue'
import { useI18n } from 'vue-i18n'
import EcColorField from '@sj-tech-sweden/ui/vue/EcColorField.vue'
import { DEFAULT_PALETTE } from '../utils/color'

// The colour field of the app: the shared field from @sj-tech-sweden/ui with the texts and the palette of this
// app. Emits `#rrggbb` (lowercase), or null when it is emptied and `clearable`. Other props pass through.
const emit = defineEmits(['update:modelValue'])
const attrs = useAttrs()
const { t } = useI18n()

const labels = computed(() => ({ pick: t('common.pickColor'), invalid: t('common.invalidColor') }))

function onUpdate(value) {
  const clearable = attrs.clearable === '' || Boolean(attrs.clearable)
  if (value !== null || clearable) emit('update:modelValue', value)
}
</script>

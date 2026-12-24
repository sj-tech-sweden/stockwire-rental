<template>
  <EcNumberField :labels="labels" :min="min ?? undefined" :max="max ?? undefined">
    <template v-for="(_, name) in $slots" :key="name" #[name]>
      <slot :name="name" />
    </template>
  </EcNumberField>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcNumberField from '@sj-tech-sweden/ui/vue/EcNumberField.vue'

// The number field of the app: the shared field from @sj-tech-sweden/ui with the texts of this app. Use it
// wherever a plain number input would do: <CalcInput v-model="qty" integer :label="…" />. It also takes a sum
// (120+30), and all other props pass through.
defineProps({
  min: { type: Number, default: null }, // the lowest value accepted
  max: { type: Number, default: null }, // the highest value accepted
})
const { t } = useI18n()

const labels = computed(() => ({
  help: t('common.calculatorHint'),
  invalid: t('common.notANumber'),
  range: ({ min, max }) => t('common.numberBetween', { min: min === -Infinity ? '−∞' : min, max: max === Infinity ? '∞' : max }),
}))
</script>

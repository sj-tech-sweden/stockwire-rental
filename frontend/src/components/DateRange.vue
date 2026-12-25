<template>
  <div :class="$attrs.class">
    <EcDateRange v-bind="{ ...$attrs, class: undefined }" :labels="labels" />
  </div>
</template>

<script setup>
// Two dates that belong together, such as a filter from one day to another: the shared range from @sj-tech-sweden/ui
// with the texts of this app. Use it with v-model:from and v-model:to. The end can't be before the start. All
// other props pass through to both fields.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcDateRange from '@sj-tech-sweden/ui/vue/EcDateRange.vue'

defineOptions({ inheritAttrs: false })
const props = defineProps({
  fromLabel: { type: String, required: true },
  toLabel: { type: String, required: true },
})
const { t } = useI18n()

const labels = computed(() => ({
  from: props.fromLabel,
  to: props.toLabel,
  pick: t('common.pickDate'),
  invalid: t('common.invalidDate'),
  invalidTo: t('common.invalidEndDate'),
  done: t('app.actions.done'),
  clear: t('app.actions.remove'),
}))
</script>

<template>
  <EcTimeField :labels="labels" />
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcTimeField from '@sj-tech-sweden/ui/vue/EcTimeField.vue'

// The field of the app for a time of day, 'HH:mm': the shared field from @sj-tech-sweden/ui with the texts of
// this app. A date with a time is a DateField with `time`. All other props pass through.
const { t } = useI18n()

const labels = computed(() => ({
  pick: t('common.pickTime'),
  invalid: t('common.invalidTime'),
  done: t('app.actions.done'),
  clear: t('app.actions.remove'),
}))
</script>

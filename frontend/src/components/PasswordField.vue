<template>
  <EcPasswordField autocomplete="new-password" :labels="labels">
    <template v-if="$slots.append" #append><slot name="append" /></template>
  </EcPasswordField>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcPasswordField from '@sj-tech-sweden/ui/vue/EcPasswordField.vue'
import { passwordLabels } from '../utils/field-labels'

// The field of the app for a password, an API key or another secret: the shared field from @sj-tech-sweden/ui with
// the texts of this app. Browsers don't fill it in, unless you set autocomplete="current-password".
const { t } = useI18n()

const labels = computed(() => passwordLabels(t))
</script>

<template>
  <EcFileField :labels="labels">
    <template v-if="$slots.append" #append><slot name="append" /></template>
  </EcFileField>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcFileField from '@sj-tech-sweden/ui/vue/EcFileField.vue'

// The file field of the app: the shared field from @sj-tech-sweden/ui with the texts of this app. All props pass
// through, such as `accept`, `multiple`, `icon` and `max-size` (bytes).
const { t } = useI18n()

const labels = computed(() => ({ type: t('common.wrongFileType'), size: t('common.fileTooLarge') }))
</script>

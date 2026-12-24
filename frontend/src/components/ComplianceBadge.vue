<template>
  <EcStatusChip :label="badgeLabel" :tone="badgeTone" class="cursor-pointer">
    <q-tooltip v-if="warnings.length">
      <div class="text-caption" style="max-width: 300px">
        <div v-for="(w, i) in warnings" :key="i" class="q-py-xs">
          <q-icon :name="w.severity === 'error' ? 'error' : 'warning'" :color="w.severity === 'error' ? 'negative' : 'warning'" class="q-mr-xs" />
          {{ w.message }}
        </div>
      </div>
    </q-tooltip>
  </EcStatusChip>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

const { t } = useI18n()

const props = defineProps({
  warnings: { type: Array, default: () => [] },
  isCompliant: { type: Boolean, default: true },
})

const hasErrors = computed(() => props.warnings.some(w => w.severity === 'error'))
const hasWarnings = computed(() => props.warnings.some(w => w.severity === 'warning'))

const badgeTone = computed(() => {
  if (hasErrors.value) return 'danger'
  if (hasWarnings.value) return 'warning'
  return 'success'
})

const badgeLabel = computed(() => {
  if (hasErrors.value) return t('crew.complianceMissing')
  if (hasWarnings.value) return t('crew.complianceExpiringSoon')
  return t('crew.complianceValid')
})
</script>

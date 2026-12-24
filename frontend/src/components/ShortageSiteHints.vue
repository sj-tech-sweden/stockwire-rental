<template>
  <q-card-section v-if="hints?.length" class="q-pt-none" data-test="shortage-other-sites">
    <div class="text-caption text-grey-7 q-mb-xs">{{ t('sites.availableElsewhere') }}</div>
    <EcStatusChip
      v-for="hint in hints"
      :key="hint.site_id"
      icon="warehouse"
      data-test="shortage-site-chip"
      :label="t('sites.availableAtSite', { site: hint.site_name, count: hint.available_quantity })"
      tone="success"
    />
  </q-card-section>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

// The other sites that have some of a short product free, with how many.
defineProps({
  hints: { type: Array, default: () => [] },
})

const { t } = useI18n()
</script>

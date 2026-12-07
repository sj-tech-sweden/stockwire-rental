<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.systemHealth.title')" :count="null">
    <div class="ec-metric-label">{{ t('home.backendHealth') }}</div>
    <div class="ec-metric-value">{{ status }}</div>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  status: { type: String, default: 'unknown' },
})

const { t } = useI18n()
</script>

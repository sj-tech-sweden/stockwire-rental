<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.offlineQueue.title')" :count="null">
    <div class="row items-center q-mb-sm">
      <EcStatusChip :label="online ? t('home.online') : t('home.offline')" :tone="online ? 'success' : 'warning'" />
    </div>
    <div class="ec-metric-value">{{ pendingCount }}</div>
    <div class="ec-metric-label">{{ t('home.pendingOperations') }}</div>
    <div v-if="!online" class="text-caption ec-text-warning q-mt-sm">{{ t('home.offlineQueueHint') }}</div>
    <q-btn flat dense color="primary" class="q-mt-sm" icon="sync" :label="t('warehouse.widgets.offlineQueue.title')" @click="openQueue" />
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  online: { type: Boolean, default: true },
  pendingCount: { type: Number, default: 0 },
})

const { t } = useI18n()
const router = useRouter()

async function openQueue() {
  await router.push({ path: '/settings', query: { tab: 'offline-queue' } })
}
</script>

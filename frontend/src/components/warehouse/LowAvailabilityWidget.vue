<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.lowAvailability.title')" :count="items.length">
    <EcEmptyState v-if="!items.length" :text="t('home.noLowAvailability')" dense />
    <q-list v-else dense separator>
      <q-item v-for="item in items" :key="item.id" clickable class="q-px-none" @click="openProduct(item.id)">
        <q-item-section>
          <q-item-label>{{ item.sku || `Product #${item.id}` }} · {{ item.name || '-' }}</q-item-label>
          <q-item-label caption>
            {{ t('home.availableOfTotal', { available: item.available, total: item.operationalTotal, threshold: item.threshold }) }}
          </q-item-label>
        </q-item-section>
      </q-item>
    </q-list>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import { dashboardProductRoute } from '../../utils/dashboard-links'
import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  items: { type: Array, default: () => [] },
})

const { t } = useI18n()
const router = useRouter()

async function openProduct(productId) {
  const route = dashboardProductRoute(productId)
  if (route) await router.push(route)
}
</script>

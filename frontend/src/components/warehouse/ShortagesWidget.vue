<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.shortages.title')" :count="items.length">
    <EcEmptyState v-if="!items.length" :text="t('warehouse.widgets.shortages.empty')" dense />
    <q-list v-else separator>
      <q-item v-for="item in items" :key="`${item.job_id}-${item.product_id}`" clickable class="q-px-none" @click="openJob(item.job_id)">
        <q-item-section>
          <q-item-label class="text-weight-medium">{{ item.product_name }}</q-item-label>
          <q-item-label caption>
            {{ t('warehouse.widgets.shortages.forJob', { job: item.job_code, date: formatDay(item.start_date) }) }}
          </q-item-label>
          <q-item-label caption>
            {{ t('warehouse.widgets.shortages.needed', { needed: item.needed, available: item.available }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side top>
          <EcStatusChip :label="t('warehouse.widgets.shortages.short', { units: item.shortfall })" tone="danger" />
        </q-item-section>
      </q-item>
    </q-list>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import { dashboardJobRoute } from '../../utils/dashboard-links'
import { formatDay } from '../../utils/warehouse-dashboard'
import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  items: { type: Array, default: () => [] },
})

const { t } = useI18n()
const router = useRouter()

async function openJob(jobId) {
  const route = dashboardJobRoute(jobId)
  if (route) await router.push(route)
}
</script>

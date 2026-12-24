<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.caseAlerts.title')" :count="alerts.length">
    <EcEmptyState v-if="!alerts.length" :text="t('warehouse.widgets.caseAlerts.empty')" dense />
    <q-list v-else separator>
      <q-item v-for="alert in alerts" :key="`${alert.job_id}-${alert.product_id}`" clickable class="q-px-none" @click="openJob(alert.job_id)">
        <q-item-section>
          <q-item-label class="text-weight-medium">
            {{ alert.product_name }}
            <EcStatusChip :label="t('warehouse.widgets.caseAlerts.excess', { units: alert.excess_units })" tone="warning" class="q-ml-xs" />
          </q-item-label>
          <q-item-label caption>{{ t('warehouse.widgets.caseAlerts.fromJob', { job: alert.job_code }) }}</q-item-label>
          <q-item-label v-for="overlap in alert.overlapping_jobs" :key="overlap.job_id" caption>
            {{ t('warehouse.widgets.caseAlerts.reclaim', { units: overlap.reclaimable_units, job: overlap.job_code, needed: overlap.needed }) }}
          </q-item-label>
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
import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  alerts: { type: Array, default: () => [] },
})

const { t } = useI18n()
const router = useRouter()

async function openJob(jobId) {
  const route = dashboardJobRoute(jobId)
  if (route) await router.push(route)
}
</script>

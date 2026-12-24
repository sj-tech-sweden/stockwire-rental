<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.returnsDue.title')" :count="jobs.length">
    <EcEmptyState v-if="!jobs.length" :text="t('warehouse.widgets.returnsDue.empty')" dense />
    <q-list v-else separator>
      <q-item v-for="job in jobs" :key="job.job_id" clickable class="q-px-none" @click="openJob(job.job_id)">
        <q-item-section>
          <q-item-label class="text-weight-medium">{{ job.job_code }}</q-item-label>
          <q-item-label caption>
            {{ t('warehouse.widgets.returnsDue.returnsOn', { date: formatDay(job.end_date), until: formatDay(job.buffered_end) }) }}
          </q-item-label>
          <q-item-label caption>
            {{ t('warehouse.widgets.returnsDue.outUnits', { units: job.units_out, lines: job.lines_out }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side top>
          <EcStatusChip
            :label="job.units_out > 0 ? t('warehouse.widgets.returnsDue.checkIn') : t('warehouse.widgets.returnsDue.clear')"
            :tone="job.units_out > 0 ? 'warning' : 'success'"
          />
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
  jobs: { type: Array, default: () => [] },
})

const { t } = useI18n()
const router = useRouter()

async function openJob(jobId) {
  const route = dashboardJobRoute(jobId)
  if (route) await router.push(route)
}
</script>

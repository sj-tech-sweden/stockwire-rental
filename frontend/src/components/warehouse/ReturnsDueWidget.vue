<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.returnsDue.title')" :count="jobs.length">
    <div v-if="!jobs.length" class="ec-empty-state__text">{{ t('warehouse.widgets.returnsDue.empty') }}</div>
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
          <q-badge
            :color="job.units_out > 0 ? 'warning' : 'positive'"
            :text-color="job.units_out > 0 ? 'black' : 'white'"
            :label="job.units_out > 0 ? t('warehouse.widgets.returnsDue.checkIn') : t('warehouse.widgets.returnsDue.clear')"
          />
        </q-item-section>
      </q-item>
    </q-list>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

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

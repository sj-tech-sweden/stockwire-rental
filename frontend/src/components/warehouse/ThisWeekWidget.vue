<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.thisWeek.title')" :count="jobs.length">
    <div v-if="!jobs.length" class="ec-empty-state__text">{{ t('warehouse.widgets.thisWeek.empty') }}</div>
    <q-list v-else separator>
      <q-item v-for="job in jobs" :key="job.job_id" clickable class="q-px-none" @click="openJob(job.job_id)">
        <q-item-section>
          <q-item-label class="text-weight-medium">{{ job.job_code }}</q-item-label>
          <q-item-label caption>
            {{ t('warehouse.widgets.thisWeek.active', { start: formatDay(job.start_date), end: formatDay(job.end_date) }) }}
          </q-item-label>
          <q-item-label caption>
            {{ t('warehouse.widgets.thisWeek.buffered', { start: formatDay(job.buffered_start), end: formatDay(job.buffered_end) }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side top>
          <q-badge :color="statusColor(job.status)" text-color="white" :label="statusLabel(job.status)" />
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

const STATUS_COLORS = { draft: 'grey', confirmed: 'info', in_progress: 'warning', completed: 'positive', cancelled: 'negative' }

function statusColor(value) {
  return STATUS_COLORS[value] || 'grey'
}

function statusLabel(value) {
  return t(`warehouse.statuses.${value}`, value)
}

async function openJob(jobId) {
  const route = dashboardJobRoute(jobId)
  if (route) await router.push(route)
}
</script>

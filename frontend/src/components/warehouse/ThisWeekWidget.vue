<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.thisWeek.title')" :count="jobs.length">
    <EcEmptyState v-if="!jobs.length" :text="t('warehouse.widgets.thisWeek.empty')" dense />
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
          <EcStatusChip :label="statusLabel(job.status)" :tone="statusTone(job.status)" />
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

const STATUS_TONES = { draft: 'neutral', confirmed: 'info', in_progress: 'warning', completed: 'success', cancelled: 'danger' }

function statusTone(value) {
  return STATUS_TONES[value] || 'neutral'
}

function statusLabel(value) {
  return t(`warehouse.statuses.${value}`, value)
}

async function openJob(jobId) {
  const route = dashboardJobRoute(jobId)
  if (route) await router.push(route)
}
</script>

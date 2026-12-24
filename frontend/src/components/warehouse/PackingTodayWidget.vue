<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.packingToday.title')" :count="jobs.length">
    <EcEmptyState v-if="!jobs.length" :text="t('warehouse.widgets.packingToday.empty')" dense />
    <q-list v-else separator>
      <q-item v-for="job in jobs" :key="job.job_id" class="q-px-none">
        <q-item-section>
          <q-item-label class="text-weight-medium">
            {{ job.job_code }}
            <span v-if="job.venue_name" class="text-caption text-grey-7"> · {{ job.venue_name }}</span>
          </q-item-label>
          <q-linear-progress
            :value="progressRatio(job.units_packed, job.units_needed)"
            color="positive"
            rounded
            size="8px"
            class="q-mt-xs"
          />
          <q-item-label caption>
            {{ t('warehouse.widgets.packingToday.units', { packed: job.units_packed, needed: job.units_needed }) }}
            · {{ t('warehouse.widgets.packingToday.lines', { complete: job.lines_complete, total: job.lines_total }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-btn
            flat
            dense
            color="primary"
            icon="inventory_2"
            :label="t('warehouse.widgets.packingToday.openPacking')"
            @click="openPacking(job.job_id)"
          />
        </q-item-section>
      </q-item>
    </q-list>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import { progressRatio } from '../../utils/warehouse-dashboard'
import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  jobs: { type: Array, default: () => [] },
})

const { t } = useI18n()
const router = useRouter()

async function openPacking(jobId) {
  await router.push({ path: `/packing/${jobId}` })
}
</script>

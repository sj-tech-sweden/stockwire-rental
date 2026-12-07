<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.jobsOverview.title')" :count="counts.active">
    <div class="row q-gutter-xs">
      <q-badge class="cursor-pointer" color="grey-7" text-color="white" :label="t('home.jobStateDraft', { count: counts.draft })" @click="openJobs('draft')" />
      <q-badge class="cursor-pointer" color="info" text-color="white" :label="t('home.jobStateConfirmed', { count: counts.confirmed })" @click="openJobs('confirmed')" />
      <q-badge class="cursor-pointer" color="warning" text-color="black" :label="t('home.jobStateInProgress', { count: counts.inProgress })" @click="openJobs('in_progress')" />
      <q-badge class="cursor-pointer" color="positive" text-color="white" :label="t('home.jobStateCompleted', { count: counts.completed })" @click="openJobs('completed')" />
    </div>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  counts: { type: Object, default: () => ({}) },
})

const { t } = useI18n()
const router = useRouter()

async function openJobs(status) {
  await router.push({ path: '/jobs', query: { status } })
}
</script>

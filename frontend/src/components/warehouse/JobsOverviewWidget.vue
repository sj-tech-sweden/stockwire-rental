<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.jobsOverview.title')" :count="counts.active">
    <div class="row q-gutter-xs">
      <EcStatusChip :label="t('home.jobStateDraft', { count: counts.draft })" @click="openJobs('draft')" class="cursor-pointer" />
      <EcStatusChip :label="t('home.jobStateConfirmed', { count: counts.confirmed })" tone="info" @click="openJobs('confirmed')" class="cursor-pointer" />
      <EcStatusChip :label="t('home.jobStateInProgress', { count: counts.inProgress })" tone="warning" @click="openJobs('in_progress')" class="cursor-pointer" />
      <EcStatusChip :label="t('home.jobStateCompleted', { count: counts.completed })" tone="success" @click="openJobs('completed')" class="cursor-pointer" />
    </div>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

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

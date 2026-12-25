<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.inventoryCounts.title')" :count="null">
    <div class="row q-col-gutter-sm">
      <div v-for="metric in metrics" :key="metric.key" class="col-6 col-sm-4">
        <EcMetricCard clickable :label="t(metric.label)" :value="counts[metric.key]" :tone="metric.tone" @click="openInventory(metric.route)" />
      </div>
    </div>
  </WarehouseWidgetCard>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import EcMetricCard from '@sj-tech-sweden/ui/vue/EcMetricCard.vue'
import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  counts: { type: Object, default: () => ({}) },
})

const { t } = useI18n()
const router = useRouter()

const metrics = computed(() => [
  { key: 'products', label: 'home.products', route: { tab: 'products' } },
  { key: 'devices', label: 'home.devices', route: { tab: 'devices' } },
  { key: 'checkedOut', label: 'home.checkedOutDevices', route: { tab: 'devices', deviceStatus: 'in_use' } },
  { key: 'available', label: 'home.availableDevices', tone: 'success', route: { tab: 'devices', deviceStatus: 'available' } },
  { key: 'inUse', label: 'home.inUseDevices', tone: 'info', route: { tab: 'devices', deviceStatus: 'in_use' } },
  { key: 'maintenance', label: 'home.maintenanceDevices', tone: 'danger', route: { tab: 'devices', deviceStatus: 'maintenance' } },
])

async function openInventory(query) {
  await router.push({ path: '/inventory', query })
}
</script>

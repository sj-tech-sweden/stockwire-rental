<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.inventoryCounts.title')" :count="null">
    <div class="row q-col-gutter-sm">
      <div v-for="metric in metrics" :key="metric.key" class="col-6 col-sm-4">
        <q-card flat bordered class="q-pa-sm cursor-pointer" clickable @click="openInventory(metric.route)">
          <div class="ec-metric-label">{{ t(metric.label) }}</div>
          <div class="ec-metric-value" :class="metric.className">{{ counts[metric.key] }}</div>
        </q-card>
      </div>
    </div>
  </WarehouseWidgetCard>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

const props = defineProps({
  counts: { type: Object, default: () => ({}) },
})

const { t } = useI18n()
const router = useRouter()

const metrics = computed(() => [
  { key: 'products', label: 'home.products', route: { tab: 'products' } },
  { key: 'devices', label: 'home.devices', route: { tab: 'devices' } },
  { key: 'checkedOut', label: 'home.checkedOutDevices', route: { tab: 'devices', deviceStatus: 'in_use' } },
  { key: 'available', label: 'home.availableDevices', className: 'ec-text-success', route: { tab: 'devices', deviceStatus: 'available' } },
  { key: 'inUse', label: 'home.inUseDevices', className: 'ec-text-info', route: { tab: 'devices', deviceStatus: 'in_use' } },
  { key: 'maintenance', label: 'home.maintenanceDevices', className: 'ec-text-danger', route: { tab: 'devices', deviceStatus: 'maintenance' } },
])

async function openInventory(query) {
  await router.push({ path: '/inventory', query })
}
</script>

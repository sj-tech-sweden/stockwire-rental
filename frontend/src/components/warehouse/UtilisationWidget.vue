<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.utilisation.title')">
    <div v-if="!data" class="ec-empty-state__text">{{ t('warehouse.widgets.utilisation.loading') }}</div>
    <template v-else>
      <div class="row items-baseline q-gutter-sm q-mb-sm">
        <div class="text-h5">{{ formatPercent(data.utilisation) }}</div>
        <div class="text-caption text-grey-7">{{ t('warehouse.widgets.utilisation.window', { days: 90 }) }}</div>
      </div>
      <EcEmptyState v-if="!data.top?.length" :text="t('warehouse.widgets.utilisation.empty')" dense />
      <template v-else>
        <div class="text-caption text-weight-medium">{{ t('warehouse.widgets.utilisation.busiest') }}</div>
        <q-list dense>
          <q-item v-for="row in data.top" :key="`top-${row.product_id}`" class="q-px-none">
            <q-item-section>{{ row.product_name || row.sku }}</q-item-section>
            <q-item-section side>{{ formatPercent(row.utilisation) }}</q-item-section>
          </q-item>
        </q-list>
        <template v-if="data.bottom?.length">
          <div class="text-caption text-weight-medium q-mt-sm">{{ t('warehouse.widgets.utilisation.quietest') }}</div>
          <q-list dense>
            <q-item v-for="row in data.bottom" :key="`bottom-${row.product_id}`" class="q-px-none">
              <q-item-section>{{ row.product_name || row.sku }}</q-item-section>
              <q-item-section side>{{ formatPercent(row.utilisation) }}</q-item-section>
            </q-item>
          </q-list>
        </template>
      </template>
      <q-btn flat dense no-caps color="primary" class="q-mt-sm" :label="t('warehouse.widgets.openReport')" :to="{ path: '/reports', query: { tab: 'warehouse', report: 'utilisation' } }" />
    </template>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import { formatPercent } from '../../utils/warehouse-reports'
import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  data: { type: Object, default: null },
})

const { t } = useI18n()
</script>

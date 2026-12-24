<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.shrinkage.title')">
    <div v-if="!data" class="ec-empty-state__text">{{ t('warehouse.widgets.utilisation.loading') }}</div>
    <template v-else>
      <div class="row items-baseline q-gutter-sm q-mb-sm">
        <div v-if="authStore.canSeeFinances" class="text-h5" :class="Number(data.totals?.net_value || 0) < 0 ? 'text-negative' : ''">{{ formatMoney(data.totals?.net_value) }}</div>
        <div class="text-caption text-grey-7">{{ t('warehouse.widgets.shrinkage.year', { year: data.year }) }}</div>
      </div>
      <div class="text-caption text-grey-7 q-mb-sm">
        {{ t('warehouse.widgets.shrinkage.lostFound', { lost: data.totals?.lost || 0, found: data.totals?.found || 0 }) }}
      </div>
      <EcEmptyState v-if="!data.products?.length" :text="t('warehouse.widgets.shrinkage.empty')" dense />
      <q-list v-else dense>
        <q-item v-for="row in data.products" :key="row.product_id" class="q-px-none">
          <q-item-section>{{ row.product_name || row.sku }}</q-item-section>
          <q-item-section v-if="authStore.canSeeFinances" side class="text-negative">{{ formatMoney(row.net_value) }}</q-item-section>
        </q-item>
      </q-list>
      <q-btn flat dense no-caps color="primary" class="q-mt-sm" :label="t('warehouse.widgets.openReport')" :to="{ path: '/reports', query: { tab: 'warehouse', report: 'shrinkage' } }" />
    </template>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import { formatMoney } from '../../utils/inventory-helpers'
import WarehouseWidgetCard from './WarehouseWidgetCard.vue'
import { useAuthStore } from '../../stores/auth'

const authStore = useAuthStore()

defineProps({
  data: { type: Object, default: null },
})

const { t } = useI18n()
</script>

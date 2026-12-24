<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.idleStock.title')" :count="data ? data.device_count + data.bulk_count : null">
    <div v-if="!data" class="ec-empty-state__text">{{ t('warehouse.widgets.utilisation.loading') }}</div>
    <template v-else>
      <div class="text-caption text-grey-7 q-mb-sm">
        {{ authStore.canSeeFinances
          ? t('warehouse.widgets.idleStock.summary', { months: data.months, value: formatMoney(data.value) })
          : t('warehouse.widgets.idleStock.summaryNoValue', { months: data.months }) }}
      </div>
      <EcEmptyState v-if="!data.items?.length" :text="t('warehouse.widgets.idleStock.empty')" dense />
      <q-list v-else dense separator>
        <q-item v-for="row in data.items" :key="row.device_id" class="q-px-none">
          <q-item-section>
            <q-item-label>{{ row.asset_tag }}</q-item-label>
            <q-item-label caption>{{ row.product_name }}</q-item-label>
          </q-item-section>
          <q-item-section side>{{ t('warehouse.widgets.idleStock.days', { days: row.idle_days }) }}</q-item-section>
        </q-item>
      </q-list>
      <q-btn flat dense no-caps color="primary" class="q-mt-sm" :label="t('warehouse.widgets.openReport')" :to="{ path: '/reports', query: { tab: 'warehouse', report: 'idle' } }" />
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

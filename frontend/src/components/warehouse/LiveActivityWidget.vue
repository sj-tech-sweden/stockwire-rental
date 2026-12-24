<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.liveActivity.title')" :count="null">
    <div v-if="!items.length" class="ec-empty-state__text">{{ t('warehouse.widgets.liveActivity.empty') }}</div>
    <q-list v-else dense separator>
      <q-item v-for="item in items" :key="item.id">
        <q-item-section>
          <q-item-label>
            {{ translateScanMessage(t, item) }}
            <span v-if="item.job_code" class="text-caption text-grey-7"> · {{ item.job_code }}</span>
          </q-item-label>
          <q-item-label caption>
            {{ item.action }}<span v-if="item.scan_code"> · {{ item.scan_code }}</span> · {{ formatDateTime(item.created_at) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side top>
          <q-badge :color="item.success ? 'positive' : 'negative'" :label="item.success ? t('warehouse.widgets.liveActivity.ok') : t('warehouse.widgets.liveActivity.failed')" />
        </q-item-section>
      </q-item>
    </q-list>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../../utils/display-locale'

import { translateScanMessage } from '../../utils/scan-messages'
import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  items: { type: Array, default: () => [] },
})

const { t } = useI18n()

function formatDateTime(value) {
  if (!value) return '-'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return String(value)
  return parsed.toLocaleString(displayLocale())
}
</script>

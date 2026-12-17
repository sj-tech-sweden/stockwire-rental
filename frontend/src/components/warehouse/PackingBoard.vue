<template>
  <div class="packing-board" :class="{ 'packing-board--large': largeType, 'packing-board--contrast': highContrast }">
    <div v-if="snapshot" class="row items-center q-col-gutter-md q-mb-md">
      <div class="col">
        <div class="packing-board__job">{{ snapshot.session.job_code }}</div>
        <div class="packing-board__meta">
          <span v-if="snapshot.venue_name">{{ snapshot.venue_name }}</span>
          <span v-if="snapshot.start_date"> · {{ formatDay(snapshot.start_date) }} – {{ formatDay(snapshot.end_date) }}</span>
        </div>
      </div>
      <div class="col-auto row items-center q-gutter-sm">
        <q-badge :color="connected ? 'positive' : 'warning'" :label="connected ? t('warehouse.packing.live') : t('warehouse.packing.reconnecting')" />
        <q-badge v-if="pendingCount > 0" color="info" :label="t('warehouse.packing.pendingSync', { count: pendingCount })" />
        <q-badge v-if="snapshot.session.status === 'closed'" color="grey-7" :label="t('warehouse.packing.closed')" />
      </div>
    </div>

    <div v-if="snapshot" class="packing-board__totals q-mb-md">
      <div class="packing-board__total">
        <span class="packing-board__total-value">{{ snapshot.units_packed }}</span>
        <span class="packing-board__total-label">/ {{ snapshot.units_needed }} {{ snapshot.session?.mode === 'return' ? t('returns.unitsBack') : t('warehouse.packing.unitsPacked') }}</span>
      </div>
      <div class="packing-board__total">
        <span class="packing-board__total-value">{{ snapshot.lines_complete }}</span>
        <span class="packing-board__total-label">/ {{ snapshot.lines_total }} {{ t('warehouse.packing.linesComplete') }}</span>
      </div>
    </div>

    <div v-if="snapshot" class="q-mb-md">
      <div
        v-for="line in snapshot.lines"
        :key="line.requirement_id"
        class="packing-board__line"
        :class="{ 'packing-board__line--highlight': highlightProductId && line.product_id === highlightProductId, 'packing-board__line--done': line.complete }"
      >
        <div class="row items-center no-wrap">
          <div class="col">
            <div class="packing-board__line-name">{{ line.product_name }}</div>
            <div class="packing-board__line-sku">{{ line.sku || '' }}</div>
          </div>
          <div class="packing-board__line-count">{{ line.packed }} / {{ line.needed }}</div>
        </div>
        <q-linear-progress :value="linePercent(line)" :color="line.complete ? 'positive' : 'primary'" rounded size="12px" class="q-mt-xs" />
        <div class="row items-center q-gutter-xs q-mt-xs">
          <q-badge v-if="line.remaining > 0" color="warning" text-color="black" :label="t('warehouse.packing.remaining', { count: line.remaining })" />
          <q-badge v-else color="positive" :label="t('warehouse.packing.done')" />
          <q-badge v-if="line.over > 0" color="negative" :label="t('warehouse.packing.overPacked', { count: line.over })" />
        </div>
      </div>
      <div v-if="!snapshot.lines.length" class="ec-empty-state__text">{{ snapshot.session?.mode === 'return' ? t('returns.nothingWentOut') : t('warehouse.packing.noLines') }}</div>
    </div>

    <div v-if="snapshot && snapshot.suggestions.length" class="q-mb-md">
      <div class="packing-board__section">{{ t('warehouse.packing.suggestedCases') }}</div>
      <div v-for="(item, index) in snapshot.suggestions" :key="index" class="packing-board__note">
        {{ item.case_product_name }}: {{ item.reason }}
      </div>
    </div>

    <div v-if="snapshot && snapshot.reclaimable.length" class="q-mb-md">
      <div class="packing-board__section">{{ t('warehouse.packing.reclaimTitle') }}</div>
      <div v-for="item in snapshot.reclaimable" :key="item.product_id" class="packing-board__note">
        {{ t('warehouse.packing.reclaimInstruction', { units: item.excess_units, product: item.product_name, jobs: item.overlapping_jobs.map(job => job.job_code).join(', ') }) }}
      </div>
    </div>

    <div v-if="snapshot" class="row items-center q-gutter-xs">
      <span class="packing-board__section q-mr-sm">{{ t('warehouse.packing.devicesHere') }}</span>
      <q-chip v-for="client in snapshot.presence" :key="client" dense square color="grey-8" text-color="white" icon="devices">{{ client }}</q-chip>
      <span v-if="!snapshot.presence.length" class="text-caption text-grey-7">{{ t('warehouse.packing.noDevices') }}</span>
    </div>
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

import { formatDay } from '../../utils/warehouse-dashboard'
import { linePercent } from '../../utils/packing'

defineProps({
  snapshot: { type: Object, default: null },
  connected: { type: Boolean, default: true },
  pendingCount: { type: Number, default: 0 },
  highlightProductId: { type: Number, default: null },
  largeType: { type: Boolean, default: false },
  highContrast: { type: Boolean, default: false },
})

const { t } = useI18n()
</script>

<style scoped>
.packing-board__job {
  font-size: 1.6rem;
  font-weight: 700;
}
.packing-board__meta {
  opacity: 0.8;
}
.packing-board__total {
  display: inline-block;
  margin-right: 32px;
}
.packing-board__total-value {
  font-size: 2.4rem;
  font-weight: 700;
  margin-right: 8px;
}
.packing-board__total-label {
  font-size: 1.1rem;
  opacity: 0.8;
}
.packing-board__line {
  padding: 12px 14px;
  border-radius: 10px;
  margin-bottom: 10px;
  background: rgba(127, 127, 127, 0.12);
}
.packing-board__line--highlight {
  outline: 3px solid #f2c037;
}
.packing-board__line--done {
  opacity: 0.7;
}
.packing-board__line-name {
  font-size: 1.3rem;
  font-weight: 600;
}
.packing-board__line-sku {
  font-size: 0.95rem;
  opacity: 0.7;
}
.packing-board__line-count {
  font-size: 1.8rem;
  font-weight: 700;
}
.packing-board__section {
  font-weight: 600;
  margin-bottom: 4px;
}
.packing-board__note {
  font-size: 1rem;
  margin-bottom: 4px;
}
.packing-board--large .packing-board__job { font-size: 3rem; }
.packing-board--large .packing-board__total-value { font-size: 4rem; }
.packing-board--large .packing-board__total-label { font-size: 1.6rem; }
.packing-board--large .packing-board__line-name { font-size: 2.2rem; }
.packing-board--large .packing-board__line-count { font-size: 3rem; }
.packing-board--large .packing-board__line { padding: 18px 22px; }
.packing-board--large .packing-board__note { font-size: 1.6rem; }
.packing-board--large .packing-board__section { font-size: 1.6rem; }
.packing-board--contrast {
  background: #000;
  color: #fff;
}
.packing-board--contrast .packing-board__line {
  background: #1a1a1a;
  border: 2px solid #fff;
}
.packing-board--contrast .packing-board__line-sku,
.packing-board--contrast .packing-board__meta,
.packing-board--contrast .packing-board__total-label {
  color: #ddd;
}
</style>

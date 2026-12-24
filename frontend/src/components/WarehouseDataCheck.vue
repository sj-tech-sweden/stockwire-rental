<template>
  <div data-test="data-check">
    <div class="text-subtitle2">{{ t('inventory.warehouse3d.check.coverageTitle') }}</div>
    <div class="text-caption q-mb-xs" data-test="coverage">
      {{ t('inventory.warehouse3d.check.coverage', { withDimensions: coverage.withDimensions, products: coverage.products }) }}
    </div>
    <q-linear-progress :value="coverage.products ? coverage.withDimensions / coverage.products : 0" color="primary" class="q-mb-sm" rounded />

    <div class="text-subtitle2">{{ t('inventory.warehouse3d.check.sizesTitle') }}</div>
    <div class="text-caption text-grey-6 q-mb-xs">{{ t('inventory.warehouse3d.check.sizesHint') }}</div>
    <div v-for="bar in bars" :key="bar.bucket" class="row items-center no-wrap q-mb-xs" data-test="size-bar">
      <div class="text-caption" style="width: 64px">{{ bar.bucket }} cm</div>
      <div class="col"><q-linear-progress :value="bar.ratio" color="secondary" size="10px" rounded /></div>
      <div class="text-caption q-pl-sm" style="width: 32px; text-align: right">{{ bar.count }}</div>
    </div>

    <EcBanner v-if="!groups.length" data-test="check-clean" tone="success" :text="t('inventory.warehouse3d.check.allGood')" class="q-mt-md" />
    <q-list v-else class="q-mt-md" separator>
      <q-expansion-item v-for="group in groups" :key="group.code" dense :data-test="`check-${group.code}`">
        <template #header>
          <q-item-section avatar>
            <q-icon :name="group.severity === 'warning' ? 'warning' : 'info'" :color="group.severity === 'warning' ? 'orange' : 'blue-grey'" />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ t(`inventory.warehouse3d.check.${group.code}.title`) }}</q-item-label>
          </q-item-section>
          <q-item-section side>
            <EcStatusChip :label="String(group.total)" :tone="group.severity === 'warning' ? 'warning' : 'neutral'" />
          </q-item-section>
        </template>
        <div class="text-caption text-grey-6 q-px-md q-pb-xs">{{ t(`inventory.warehouse3d.check.${group.code}.hint`) }}</div>
        <q-item
          v-for="row in group.rows" :key="row.key" dense clickable :data-test="`row-${row.key}`"
          @click="open(row)"
        >
          <q-item-section>
            <q-item-label>{{ row.label }}</q-item-label>
            <q-item-label v-if="row.other" caption>{{ row.other }}</q-item-label>
          </q-item-section>
          <q-item-section v-if="row.count" side>
            <span class="text-caption">{{ t('inventory.warehouse3d.check.devices', { count: row.count }) }}</span>
          </q-item-section>
          <q-item-section side><q-icon name="edit" size="xs" /></q-item-section>
        </q-item>
        <div v-if="group.more" class="text-caption text-grey-6 q-px-md q-pb-sm">
          {{ t('inventory.warehouse3d.check.more', { count: group.more }) }}
        </div>
      </q-expansion-item>
    </q-list>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { checkGroups, distributionBars } from '../utils/warehouse-check'

const props = defineProps({
  findings: { type: Array, default: () => [] },
  stats: { type: Object, default: () => ({}) },
  coverage: { type: Object, default: () => ({ products: 0, withDimensions: 0, missing: 0 }) },
})
const emit = defineEmits(['open-zone', 'open-product'])

const { t } = useI18n()
const groups = computed(() => checkGroups(props.findings))
const bars = computed(() => distributionBars(props.stats.longestSides))

function open(row) {
  if (row.zoneId != null) emit('open-zone', row.zoneId)
  else if (row.productId != null) emit('open-product', row.productId)
}
</script>

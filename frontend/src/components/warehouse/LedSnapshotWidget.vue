<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.ledSnapshot.title')" :count="onlineControllers">
    <q-list v-if="highlights.length" dense separator class="cursor-pointer" @click="openLeds">
      <q-item v-for="(highlight, idx) in highlights" :key="idx">
        <q-item-section avatar>
          <q-badge rounded :style="{ backgroundColor: highlight.color }" class="q-mr-sm">&nbsp;</q-badge>
        </q-item-section>
        <q-item-section>
          <q-item-label>{{ highlight.label }}</q-item-label>
          <q-item-label caption>{{ highlight.controllerId }}</q-item-label>
        </q-item-section>
      </q-item>
    </q-list>
    <EcEmptyState v-else @click="openLeds" :text="t('home.noActiveHighlights')" dense class="cursor-pointer" />
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  highlights: { type: Array, default: () => [] },
  onlineControllers: { type: Number, default: 0 },
})

const { t } = useI18n()
const router = useRouter()

async function openLeds() {
  await router.push({ path: '/warehouse-leds' })
}
</script>

<template>
  <div class="pick-list" :class="{ 'pick-list--large': large }">
    <div v-if="lightable && modulesStore.isOn('leds')" class="row items-center q-gutter-sm q-mb-sm">
      <span class="pick-list__label">{{ t('warehouse.packing.lightsLabel') }}</span>
      <PickLightToggle :model-value="lightCount" @update:model-value="value => emit('update:lightCount', value)" />
    </div>
    <template v-if="onMap">
      <q-btn dense flat no-caps color="primary" icon="map" :label="t('inventory.deviceDialog.locateOnMap')" class="q-mb-xs" data-test="pick-list-map" @click="mapOpen = true" />
      <PickListMapDialog v-model="mapOpen" :pick-list="pickList" />
    </template>
    <div v-if="pickList && pickList.next_item" class="pick-list__next">
      <div class="pick-list__label">{{ t('warehouse.packing.nextToPick') }}</div>
      <div class="pick-list__zone">
        <q-icon name="place" class="q-mr-xs" />{{ pickList.next_item.zone_path || t('warehouse.packing.pickNoZone') }}
      </div>
      <div class="pick-list__item">
        <span v-if="pickList.next_item.kind === 'bulk'">{{ pickList.next_item.quantity }} × </span>{{ pickList.next_item.product_name }}
        <span v-if="pickList.next_item.asset_tag" class="pick-list__tag">{{ pickList.next_item.asset_tag }}</span>
        <span v-if="pickList.next_item.owner_name" class="pick-list__owner">{{ pickList.next_item.owner_name }}</span>
      </div>
      <div v-if="pickList.next_item.kind === 'bulk'" class="pick-list__sub">
        {{ t('warehouse.packing.pickBulkFrom', { quantity: pickList.next_item.quantity }) }}
      </div>
    </div>
    <div v-else-if="pickList" class="pick-list__done">{{ t('warehouse.packing.pickDone') }}</div>

    <div v-if="pickList && pickList.shortages.length" class="pick-list__shortages">
      <div v-for="item in pickList.shortages" :key="item.requirement_id" class="pick-list__short">
        {{ item.product_name }}: {{ t('warehouse.packing.pickShort', { count: item.short }) }}
      </div>
    </div>

    <div v-if="large && pickList && pickList.groups.length > 1" class="pick-list__walk">
      <div class="pick-list__section">{{ t('warehouse.packing.pickWalkOrder') }}</div>
      <div v-for="group in pickList.groups" :key="group.zone_id ?? 'none'" class="pick-list__group">
        <div class="pick-list__zone">{{ group.zone_path || t('warehouse.packing.pickNoZone') }}</div>
        <div v-for="(item, index) in group.items" :key="`${item.requirement_id}-${index}`" class="pick-list__row">
          <span v-if="item.kind === 'bulk'">{{ item.quantity }} × </span>{{ item.product_name }}
          <span v-if="item.asset_tag" class="pick-list__tag">{{ item.asset_tag }}</span>
          <span v-if="item.owner_name" class="pick-list__owner">{{ item.owner_name }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import PickLightToggle from './PickLightToggle.vue'
import { useModulesStore } from '../../stores/modules'

const PickListMapDialog = defineAsyncComponent(() => import('./PickListMapDialog.vue'))

const props = defineProps({
  pickList: { type: Object, default: null },
  large: { type: Boolean, default: false },
  lightable: { type: Boolean, default: false },
  lightCount: { type: Number, default: 0 },
})
const emit = defineEmits(['update:lightCount'])

const { t } = useI18n()
const modulesStore = useModulesStore()
const mapOpen = ref(false)
const onMap = computed(() => mapOpen.value || Boolean(props.pickList?.groups.some(group => group.zone_id != null)))
</script>

<style scoped>
.pick-list__label {
  font-size: 0.85rem;
  opacity: 0.75;
}
.pick-list__zone {
  font-weight: 600;
}
.pick-list__item {
  font-size: 1.15rem;
  font-weight: 700;
}
.pick-list__tag {
  margin-left: 8px;
  font-family: monospace;
  opacity: 0.8;
}
.pick-list__owner {
  margin-left: 8px;
  font-weight: 400;
  opacity: 0.8;
}
.pick-list__sub,
.pick-list__done,
.pick-list__short {
  font-size: 0.95rem;
  opacity: 0.85;
}
.pick-list__section {
  font-weight: 600;
  margin: 12px 0 4px;
}
.pick-list__group {
  margin-bottom: 8px;
}
.pick-list__row {
  padding-left: 12px;
}
.pick-list--large .pick-list__item { font-size: 2.2rem; }
.pick-list--large .pick-list__zone { font-size: 1.6rem; }
.pick-list--large .pick-list__row,
.pick-list--large .pick-list__short { font-size: 1.4rem; }
.pick-list--large .pick-list__section { font-size: 1.4rem; }
</style>

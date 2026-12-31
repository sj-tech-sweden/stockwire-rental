<template>
  <EcDialog
    :model-value="modelValue" :title="t('scan.checkOutPickList')" icon="map" :close-label="t('app.actions.close')" size="lg"
    data-test="pick-list-map-dialog" @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="places.some(place => place.zoneId != null)" style="height: 340px">
      <WarehouseMapSwitch
        :zones="store.zones" :zone-tree="store.zoneTree" :devices="store.devices" :products="store.products"
        v-bind="mapProps" @drill-down="openIn" @drill-up="openIn"
      />
    </div>
    <EcBanner v-else tone="info" :text="pickList?.next_item ? t('warehouse.packing.pickNoZone') : t('warehouse.packing.pickDone')" />
    <div v-if="places.length" class="q-mt-md">
      <div class="text-subtitle2 q-mb-xs">{{ t('warehouse.packing.pickWalkOrder') }}</div>
      <q-list dense bordered separator class="rounded-borders">
        <q-item
          v-for="(place, index) in places" :key="place.zoneId ?? 'none'" :clickable="place.zoneId != null && places.length > 1"
          :active="place.zoneId != null && pickedZoneId === place.zoneId" :data-test="`pick-place-${place.zoneId ?? 'none'}`" @click="pick(place.zoneId)"
        >
          <q-item-section avatar class="text-weight-medium">{{ index + 1 }}</q-item-section>
          <q-item-section>
            <q-item-label>{{ place.path || t('warehouse.packing.pickNoZone') }}</q-item-label>
            <q-item-label v-for="line in place.lines" :key="line.key" caption>
              {{ line.quantity }} × {{ line.name }}<template v-if="line.tags.length"> · {{ line.tags.join(', ') }}</template><template v-if="line.owner"> · {{ line.owner }}</template>
            </q-item-label>
          </q-item-section>
        </q-item>
      </q-list>
    </div>
  </EcDialog>
</template>

<script setup>
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import WarehouseMapSwitch from '../WarehouseMapSwitch.vue'
import { useMapPlaces } from '../../composables/useMapPlaces'
import { useInventoryStore } from '../../stores/inventory'
import { pickPlaces } from '../../utils/pick-places'

// Everything left to pick for a job, on the map: where to walk and what to take there.
const props = defineProps({
  modelValue: Boolean,
  pickList: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue'])
const { t } = useI18n()
const store = useInventoryStore()

const places = computed(() => (props.modelValue ? pickPlaces(props.pickList, store.devices, store.zones) : []))
const { pickedZoneId, pick, reset, openIn, mapProps } = useMapPlaces(() => places.value, () => store.zones)

watch(() => props.modelValue, (open) => {
  if (!open) return
  reset()
  // Packing mode doesn't read the whole inventory by itself.
  if (!store.zones.length || !store.devices.length) void store.fetchAll().catch(() => {})
}, { immediate: true })
</script>

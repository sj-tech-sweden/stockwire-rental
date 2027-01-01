<template>
  <div v-if="prepacking.vehiclesOn && jobId" class="vehicle-bar" :class="{ 'vehicle-bar--chosen': vehicleId }">
    <q-icon name="local_shipping" size="32px" :color="vehicleId ? 'primary' : 'grey-6'" />
    <div class="vehicle-bar__text">
      <div class="text-caption">{{ t('warehouse.prepack.loadingIn') }}</div>
      <div class="vehicle-bar__name">{{ vehicleId ? vehicleName(vehicleId) : t('warehouse.prepack.noVehicle') }}</div>
      <div v-if="load?.units" class="text-caption">{{ loadText(load) }}</div>
      <EcStatusChip v-if="load?.too_heavy" :label="t('routePlanner.overCapacityWeight')" tone="danger" icon="warning" />
      <EcStatusChip v-else-if="load?.too_full" :label="t('routePlanner.overCapacityVolume')" tone="warning" icon="warning" />
    </div>
    <q-btn outline no-caps color="primary" :label="t('routePlanner.selectVehicle')" icon-right="arrow_drop_down">
      <q-menu>
        <q-list style="min-width: 240px">
          <q-item v-for="option in options" :key="option.id ?? 'none'" v-close-popup clickable :active="option.id === vehicleId" @click="prepacking.chooseVehicle(jobId, direction, option.id)">
            <q-item-section>
              <q-item-label>{{ option.name }}</q-item-label>
              <q-item-label v-if="option.planned" caption>{{ t('warehouse.prepack.plannedVehicle') }}</q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
      </q-menu>
    </q-btn>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useVehicleNames } from '../../composables/useVehicleNames'
import { usePrepackingStore } from '../../stores/prepacking'

// The vehicle this device loads. Everything that is scanned goes in it. It can always be left out.
const props = defineProps({
  jobId: { type: Number, default: null },
  // "out" from the warehouse, or "home" from the venue.
  direction: { type: String, default: 'out' },
})

const { t } = useI18n()
const prepacking = usePrepackingStore()
const { vehicleName, vehicleOptions, loadText } = useVehicleNames(computed(() => props.jobId))

const vehicleId = computed(() => prepacking.vehicleFor(props.jobId, props.direction))
const load = computed(() => (prepacking.transport[props.jobId]?.[props.direction] || []).find(row => row.vehicle_id === vehicleId.value))
const options = computed(() => vehicleOptions(props.direction))

let release = null
watch(() => props.jobId, jobId => {
  release?.()
  release = prepacking.follow('transport', jobId)
}, { immediate: true })
onBeforeUnmount(() => release?.())
</script>

<style scoped>
.vehicle-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid rgba(127, 127, 127, 0.4);
  border-radius: 10px;
}
.vehicle-bar--chosen {
  border: 2px solid var(--q-primary);
}
.vehicle-bar__text {
  flex: 1 1 200px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.vehicle-bar__name {
  font-size: 1.3rem;
  font-weight: 700;
}
</style>

<template>
  <q-list bordered separator class="rounded-borders">
    <q-item
      v-for="s in suggestions"
      :key="s.suggestion_id"
      :clickable="pickable && s.fits"
      :active="pickable && s.suggestion_id === selected"
      @click="pickable && s.fits && emit('select', s)"
    >
      <q-item-section avatar>
        <q-avatar :color="s.fits ? 'positive' : 'grey-5'" text-color="white" size="36px">
          <q-icon :name="s.is_combo ? 'link' : 'local_shipping'" />
        </q-avatar>
      </q-item-section>
      <q-item-section>
        <q-item-label class="text-weight-medium">{{ s.label }}</q-item-label>
        <q-item-label v-if="s.is_combo && s.combo_description" caption>
          {{ s.combo_description }}
        </q-item-label>
        <q-item-label caption>
          {{ t('routePlanner.weight') }}: {{ Number(s.total_weight_kg) }} / {{ Number(s.total_max_weight_kg) || '—' }} kg
          <template v-if="Number(s.total_max_volume_m3)"> · {{ t('routePlanner.volume') }}: {{ Number(s.total_volume_m3) }} / {{ Number(s.total_max_volume_m3) }} m³</template>
        </q-item-label>
        <div v-if="s.on_route || s.busy_on?.length" class="row q-gutter-xs q-mt-xs">
          <EcStatusChip v-if="s.on_route" :label="t('routePlanner.alreadyOnRoute')" tone="info" />
          <EcStatusChip v-if="s.busy_on?.length" :label="t('routePlanner.busyOn', { routes: s.busy_on.join(', ') })" tone="warning" icon="event_busy" />
        </div>
        <!-- Individual vehicle details for combos -->
        <div v-if="s.is_combo && s.vehicles?.length > 1" class="q-mt-xs">
          <div v-for="v in s.vehicles" :key="v.id" class="text-caption text-grey">
            <q-icon :name="vehicleIcon(v.vehicle_type)" size="xs" />
            {{ v.name }}:
            <template v-if="v.vehicle_type === 'trailer' && v.max_payload_kg">{{ t('routePlanner.payload') }} {{ v.max_payload_kg }}kg</template>
            <template v-else-if="v.max_weight_kg">{{ v.max_weight_kg }}kg</template>
            <template v-if="v.vehicle_type === 'trailer' && v.curb_weight_kg"> ({{ t('routePlanner.curbWeight') }}: {{ v.curb_weight_kg }}kg)</template>
            <template v-if="v.max_tow_weight_kg"> · {{ t('routePlanner.maxTowWeight') }}: {{ v.max_tow_weight_kg }}kg</template>
          </div>
        </div>
        <!-- Utilization bars -->
        <div class="row q-gutter-sm q-mt-xs" style="max-width: 300px">
          <div class="col" v-if="s.weight_utilization_pct != null">
            <q-linear-progress
              :value="Math.min(s.weight_utilization_pct / 100, 1)"
              :color="s.weight_utilization_pct > 100 ? 'negative' : 'primary'"
              size="xs"
            />
            <div class="text-caption text-grey">{{ Math.round(s.weight_utilization_pct) }}% {{ t('routePlanner.weight') }}</div>
          </div>
          <div class="col" v-if="s.volume_utilization_pct != null">
            <q-linear-progress
              :value="Math.min(s.volume_utilization_pct / 100, 1)"
              :color="s.volume_utilization_pct > 100 ? 'negative' : 'primary'"
              size="xs"
            />
            <div class="text-caption text-grey">{{ Math.round(s.volume_utilization_pct) }}% {{ t('routePlanner.volume') }}</div>
          </div>
        </div>
      </q-item-section>
      <q-item-section side>
        <span v-if="!s.fits" class="text-negative text-caption">{{ t('routePlanner.exceedsCapacity') }}</span>
        <q-icon v-else-if="pickable" :name="s.suggestion_id === selected ? 'radio_button_checked' : 'radio_button_unchecked'" color="primary" />
        <q-btn
          v-else
          unelevated
          size="sm"
          color="primary"
          :label="t('common.select')"
          @click="emit('select', s)"
        />
      </q-item-section>
    </q-item>
  </q-list>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

// Vehicles that could take the load, the best one first (POST /route-planner/suggest-vehicles).
defineProps({
  suggestions: { type: Array, default: () => [] },
  // The whole row chooses, and shows what is chosen. Else each row has a button.
  pickable: { type: Boolean, default: false },
  selected: { type: String, default: null },
})
const emit = defineEmits(['select'])
const { t } = useI18n()

function vehicleIcon(type) {
  const map = { truck: 'local_shipping', van: 'airport_shuttle', trailer: 'inventory_2', car: 'directions_car' }
  return map[type] || 'local_shipping'
}
</script>

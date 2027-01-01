<template>
  <EcDialog
    :model-value="modelValue"
    @update:model-value="$emit('update:modelValue', $event)"
    :title="t('routePlanner.packingList')"
    icon="inventory_2"
    :close-label="t('app.actions.close')"
    size="lg"
  >
    <div v-if="packingList">
      <div class="q-mb-sm text-body2 text-grey">
        {{ t('routePlanner.reverseOrder') }}
      </div>
      <div v-if="packingList.vehicles?.length > 0" class="row q-gutter-sm q-mb-md">
        <EcStatusChip v-for="v in packingList.vehicles" :key="v.id" icon="local_shipping" :label="v.name" />
      </div>

      <div v-if="loadedVehicles.length" class="q-mb-md">
        <div class="text-subtitle2 q-mb-xs">{{ t('routePlanner.reallyLoaded') }}</div>
        <q-list bordered separator dense class="rounded-borders">
          <q-item v-for="load in loadedVehicles" :key="load.vehicle_id || 'none'">
            <q-item-section>
              <q-item-label>{{ load.vehicle_name || t('warehouse.prepack.noVehicle') }}</q-item-label>
              <q-item-label caption>{{ loadText(load) }}</q-item-label>
            </q-item-section>
            <q-item-section side>
              <div class="row q-gutter-xs">
                <EcStatusChip v-if="load.too_heavy" :label="t('routePlanner.overCapacityWeight')" tone="danger" icon="warning" />
                <EcStatusChip v-else-if="load.too_full" :label="t('routePlanner.overCapacityVolume')" tone="warning" icon="warning" />
                <EcStatusChip v-if="load.vehicle_id && !load.planned" :label="t('warehouse.prepack.notPlanned')" tone="info" />
              </div>
            </q-item-section>
          </q-item>
        </q-list>
      </div>

      <div class="text-subtitle2 q-mb-xs">{{ t('routePlanner.whatJobsNeed') }}</div>
      <div class="row q-gutter-md q-mb-md">
        <EcStatusChip icon="scale" :label="`${packingList.total_weight_kg} kg`" />
        <EcStatusChip icon="straighten" :label="`${packingList.total_volume_m3} m³`" />
      </div>

      <!-- Group stops by vehicle -->
      <div v-for="(group, vehicleName) in groupedStops" :key="vehicleName" class="q-mb-md">
        <div class="text-subtitle2 text-weight-medium q-mb-sm">
          <q-icon name="local_shipping" size="xs" class="q-mr-xs" />
          {{ vehicleName }}
        </div>
        <q-list bordered separator class="rounded-borders">
          <q-item v-for="stop in group" :key="stop.stop_order">
            <q-item-section avatar>
              <q-avatar size="28px" color="primary" text-color="white" class="text-caption">
                {{ stop.stop_order }}
              </q-avatar>
            </q-item-section>
            <q-item-section>
              <q-item-label class="text-caption">
                <span class="text-weight-medium">{{ stop.job_code }}</span> — {{ stop.company_name || '—' }}
              </q-item-label>
              <q-item-label v-if="stop.venue_address" caption class="text-caption">{{ stop.venue_address }}</q-item-label>
              <q-item-label v-if="stop.units_needed" caption>
                {{ t('routePlanner.stopProgress', { prepacked: stop.units_prepacked, loaded: stop.units_loaded, needed: stop.units_needed }) }}
              </q-item-label>
              <div v-for="item in stop.cases" :key="item.asset_tag" class="text-caption q-mt-xs" :class="{ 'q-ml-md': item.inside }">
                <q-icon name="inventory_2" size="xs" />
                <span class="text-weight-medium"> {{ caseLabel(item) }}</span>
                · {{ item.state === 'loaded' ? (item.vehicle_name || t('warehouse.prepack.loaded')) : t('warehouse.prepack.prepackedState') }}
                <div class="text-grey q-ml-md">{{ summarizeLines(item.contents) || t('warehouse.packing.caseEmpty') }}</div>
              </div>
            </q-item-section>
            <q-item-section side>
              <div class="row q-gutter-xs">
                <EcStatusChip v-if="Number(stop.stop_weight_kg) > 0" :label="`${stop.stop_weight_kg} kg`" />
                <EcStatusChip v-if="Number(stop.stop_volume_m3) > 0" :label="`${stop.stop_volume_m3} m³`" />
              </div>
            </q-item-section>
            <q-item-section side style="min-width: 120px">
              <div v-for="p in stop.products" :key="p.product_id" class="text-caption text-grey">
                {{ p.product_name }} ×{{ p.quantity }}
              </div>
            </q-item-section>
            <q-item-section side>
              <q-btn flat dense round icon="qr_code_scanner" size="sm" color="positive" @click="scanJob(stop.job_id)" :title="t('routePlanner.scanThisJob')" />
            </q-item-section>
          </q-item>
        </q-list>
      </div>
    </div>
    <div v-else-if="loading" class="text-center">
      <q-spinner /> {{ t('common.loading') }}
    </div>
  </EcDialog>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { useVehicleNames } from '../composables/useVehicleNames'
import { useRoutePlannerStore } from '../stores/routePlanner'
import { caseLabel, summarizeLines } from '../utils/job-cases'

const { t } = useI18n()
const router = useRouter()
const store = useRoutePlannerStore()

const props = defineProps({
  modelValue: Boolean,
  routeId: { type: Number, default: null },
})

defineEmits(['update:modelValue'])

const loading = ref(false)
const packingList = ref(null)
const { loadText } = useVehicleNames(null)
const loadedVehicles = computed(() => (packingList.value?.vehicle_loads || []).filter(load => load.units))

const groupedStops = computed(() => {
  if (!packingList.value?.stops) return {}
  const groups = {}
  for (const stop of packingList.value.stops) {
    // Find vehicle for this stop from the original route data
    const vehicleName = stop.vehicle_name || t('routePlanner.noVehicleForJob')
    if (!groups[vehicleName]) groups[vehicleName] = []
    groups[vehicleName].push(stop)
  }
  return groups
})

function scanJob(jobId) {
  if (!jobId) return
  router.push({ path: '/scan', query: { action: 'job_out', jobId } })
}

watch(
  () => props.modelValue,
  async (val) => {
    if (val && props.routeId) {
      loading.value = true
      packingList.value = null
      try {
        packingList.value = await store.getPackingList(props.routeId)
      } catch (err) {
        console.error(err)
      } finally {
        loading.value = false
      }
    }
  },
)
</script>

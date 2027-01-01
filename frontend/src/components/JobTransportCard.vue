<template>
  <q-card class="ec-card">
    <q-card-section class="row items-center justify-between q-col-gutter-sm">
      <div class="col-12 col-sm">
        <div class="text-h6">{{ t('jobs.transport.packingTitle') }}</div>
        <div v-if="progress?.needed" class="text-caption text-grey-7">{{ t('routePlanner.stopProgress', progress) }}</div>
        <div v-else-if="canPack" class="text-caption text-grey-7">{{ t('warehouse.packing.jobCardHint') }}</div>
      </div>
      <div v-if="canPack" class="col-auto row q-gutter-sm">
        <q-btn outline no-caps color="primary" icon="inventory_2" :label="t('warehouse.prepack.mode.prepack')" :to="{ path: `/packing/${job.id}`, query: { mode: 'prepack', from: 'job' } }" />
        <q-btn unelevated no-caps color="primary" icon="local_shipping" :label="t('warehouse.prepack.mode.pack')" :to="{ path: `/packing/${job.id}`, query: { from: 'job' } }" />
        <q-btn v-if="progress?.loaded" outline no-caps color="primary" icon="home" :label="t('warehouse.prepack.mode.load_home')" :to="{ path: `/packing/${job.id}`, query: { mode: 'load_home', from: 'job' } }" />
      </div>
    </q-card-section>

    <template v-if="prepacking.vehiclesOn">
      <q-separator />
      <q-card-section class="row items-center justify-between q-col-gutter-sm">
        <div class="col text-subtitle1">{{ t('jobs.transport.title') }}</div>
        <div v-if="authStore.canEdit" class="col-auto">
          <q-btn flat no-caps color="primary" icon="add" :label="t('jobs.transport.plan')" @click="planOpen = true" />
        </div>
      </q-card-section>
      <q-card-section class="q-pt-none">
        <q-list v-if="view?.routes.length" bordered separator class="rounded-borders q-mb-sm">
          <q-item v-for="route in view.routes" :key="route.route_id" clickable :to="{ path: '/route-planner', query: { route: route.route_id } }">
            <q-item-section avatar><q-icon name="alt_route" color="primary" /></q-item-section>
            <q-item-section>
              <q-item-label>{{ route.name }}</q-item-label>
              <q-item-label caption>
                {{ route.start_date }} · {{ t(`jobs.transport.direction.${route.direction}`) }}
                · {{ route.vehicles.map(vehicle => vehicle.name).join(' + ') || t('routePlanner.noVehicle') }}
                <template v-if="route.stop_count > 1"> · {{ route.stop_count }} {{ t('routePlanner.stops') }}</template>
              </q-item-label>
            </q-item-section>
            <q-item-section side><EcStatusChip :label="t(`routePlanner.${route.status}`)" /></q-item-section>
          </q-item>
        </q-list>
        <div v-else class="text-caption text-grey-7">{{ t('jobs.transport.none') }}</div>
        <template v-for="direction in ['out', 'home']" :key="direction">
          <div v-for="load in loadedVehicles(direction)" :key="load.vehicle_id" class="row items-center q-gutter-sm q-mt-xs">
            <q-icon name="local_shipping" />
            <div class="col">
              <span class="text-weight-medium">{{ load.vehicle_name }}</span>
              <span class="text-caption text-grey-7"> · {{ t(`jobs.transport.direction.${direction}`) }} · {{ loadText(load) }}</span>
            </div>
            <EcStatusChip v-if="load.too_heavy" :label="t('routePlanner.overCapacityWeight')" tone="danger" icon="warning" />
            <EcStatusChip v-else-if="load.too_full" :label="t('routePlanner.overCapacityVolume')" tone="warning" icon="warning" />
            <EcStatusChip v-if="!load.planned && view[direction].some(row => row.planned)" :label="t('warehouse.prepack.notPlanned')" tone="info" />
          </div>
        </template>
      </q-card-section>
      <JobRouteDialog v-model="planOpen" :job="job" :place="place" @saved="prepacking.refresh('transport', job.id)" />
    </template>
  </q-card>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import JobRouteDialog from './JobRouteDialog.vue'
import { useVehicleNames } from '../composables/useVehicleNames'
import { useAuthStore } from '../stores/auth'
import { usePrepackingStore } from '../stores/prepacking'
import { isClosedJob } from '../utils/job-requirements'

// How far the packing of a job is, and its routes and vehicles. A job needs neither route nor vehicle.
const props = defineProps({
  job: { type: Object, required: true },
  place: { type: String, default: '' },
})

const { t } = useI18n()
const authStore = useAuthStore()
const prepacking = usePrepackingStore()
const { loadText } = useVehicleNames(computed(() => props.job.id))
const planOpen = ref(false)
const canPack = computed(() => authStore.canScan && !isClosedJob(props.job))
const view = computed(() => prepacking.transport[props.job.id] || null)
const progress = computed(() => prepacking.prepacked[props.job.id] || null)

function loadedVehicles(direction) {
  return (view.value?.[direction] || []).filter(load => load.vehicle_id && load.units)
}

let releases = []
const stop = () => releases.forEach(release => release())
watch(() => props.job.id, id => {
  stop()
  releases = [prepacking.follow('transport', id), prepacking.follow('prepacked', id)]
}, { immediate: true })
onBeforeUnmount(stop)
// Kept for the venue, where there may be no connection.
watch(() => Boolean(progress.value?.loaded), loaded => {
  if (loaded) void prepacking.refresh('loads', props.job.id)
}, { immediate: true })
</script>

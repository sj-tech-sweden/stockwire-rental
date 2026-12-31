<template>
  <EcDialog
    :model-value="modelValue"
    :title="t('jobs.transport.planTitle', { job: job?.job_code || '' })"
    size="lg"
    @update:model-value="value => emit('update:modelValue', value)"
  >
    <q-btn-toggle
      v-model="kind"
      class="q-mb-md"
      spread
      no-caps
      unelevated
      toggle-color="primary"
      color="grey-3"
      text-color="grey-9"
      :options="[{ value: 'new', label: t('routePlanner.newRoute') }, { value: 'existing', label: t('jobs.transport.existingRoute') }]"
    />

    <div v-if="kind === 'new'" class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-sm-8"><q-input v-model="name" outlined dense :label="t('routePlanner.routeName')" /></div>
      <div class="col-12 col-sm-4"><DateField v-model="day" :label="t('routePlanner.startDate')" /></div>
    </div>
    <template v-else>
      <EcEmptyState v-if="!openRoutes.length" :text="t('jobs.transport.noOpenRoutes')" dense />
      <q-list v-else bordered separator class="rounded-borders q-mb-md route-dialog__routes">
        <q-item v-for="route in openRoutes" :key="route.id" clickable :active="route.id === routeId" @click="routeId = route.id">
          <q-item-section>
            <q-item-label>{{ route.name }}</q-item-label>
            <q-item-label caption>
              {{ route.start_date }}
              <template v-if="route.vehicles?.length"> · {{ route.vehicles.map(vehicle => vehicle.vehicle_name).join(' + ') }}</template>
              <template v-if="route.stops?.length"> · {{ route.stops.map(stop => stop.job?.venue_name || stop.job?.job_code).join(', ') }}</template>
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <q-icon :name="route.id === routeId ? 'radio_button_checked' : 'radio_button_unchecked'" color="primary" />
          </q-item-section>
        </q-item>
      </q-list>
    </template>

    <template v-if="kind === 'new' || routeId">
      <div class="text-subtitle2 q-mb-xs">{{ t('jobs.transport.vehicle') }}</div>
      <EcBanner v-if="unmeasured.length" tone="warning" class="q-mb-sm" :text="t('routePlanner.uncertainSuggestion', { products: unmeasured.join(', ') })" />
      <EcBanner v-if="replaces" tone="info" class="q-mb-sm" :text="t('jobs.transport.replacesVehicles')" />
      <q-inner-loading :showing="loading" />
      <VehicleSuggestionList v-if="shown.length" :suggestions="shown" pickable :selected="picked?.suggestion_id" @select="suggestion => { picked = suggestion }" />
      <div class="row q-gutter-sm q-mt-sm">
        <q-btn v-if="suggestions.length > shown.length" flat dense no-caps color="primary" :label="t('jobs.transport.showAll', { count: suggestions.length })" @click="showAll = true" />
        <q-btn v-if="picked" flat dense no-caps color="primary" :label="kind === 'new' ? t('warehouse.prepack.noVehicle') : t('jobs.transport.keepVehicles')" @click="picked = null" />
        <span v-else class="text-caption text-grey-7 self-center">{{ kind === 'new' ? t('jobs.transport.withoutVehicle') : t('jobs.transport.vehiclesKept') }}</span>
      </div>
    </template>

    <template #actions>
      <q-btn v-close-popup flat :label="t('app.actions.cancel')" />
      <q-btn unelevated color="primary" :label="kind === 'new' ? t('routePlanner.createRoute') : t('jobs.transport.addToRoute')" :disable="kind === 'new' ? !name.trim() || !day : !routeId" :loading="saving" @click="save" />
    </template>
  </EcDialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import DateField from './DateField.vue'
import VehicleSuggestionList from './VehicleSuggestionList.vue'
import { isOnline } from '../services/offline/orbitSync'
import { useRoutePlannerStore } from '../stores/routePlanner'
import { routesForJob } from '../utils/job-routes'
import { translateScanError } from '../utils/scan-messages'

// Plan the transport of a job without leaving it: a new route, or a stop on a route there is.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  job: { type: Object, default: null },
  // Where the job goes, for the name of a new route.
  place: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const { t } = useI18n()
const $q = useQuasar()
const store = useRoutePlannerStore()

const kind = ref('new')
const name = ref('')
const day = ref('')
const routeId = ref(null)
const suggestions = ref([])
const picked = ref(null)
const showAll = ref(false)
const loading = ref(false)
const saving = ref(false)

const openRoutes = computed(() => routesForJob(store.routes, props.job))
const unmeasured = computed(() => suggestions.value[0]?.unmeasured || [])
const shown = computed(() => (showAll.value ? suggestions.value : suggestions.value.filter(row => row.fits || row.on_route).slice(0, 3)))
const chosenRoute = computed(() => openRoutes.value.find(route => route.id === routeId.value))
const replaces = computed(() => kind.value === 'existing' && picked.value && !picked.value.on_route && chosenRoute.value?.vehicles?.length)

watch(() => props.modelValue, async open => {
  if (!open) return
  name.value = [props.job.job_code, props.place].filter(Boolean).join(' · ')
  day.value = String(props.job.start_date || '').slice(0, 10)
  kind.value = 'new'
  routeId.value = null
  await store.fetchRoutes().catch(() => store.restoreFetchAllSnapshot())
})

// The proposal is for what the job needs, and on a route for its other stops too.
let asked = 0
watch([() => props.modelValue, kind, routeId, day], async ([open]) => {
  suggestions.value = []
  picked.value = null
  showAll.value = false
  const turn = ++asked
  if (!open || !isOnline() || (kind.value === 'existing' && !routeId.value)) return
  loading.value = true
  try {
    const where = kind.value === 'new' ? { day: day.value || null } : { routeId: routeId.value }
    const answer = await store.suggestVehicles([props.job.id], where)
    if (turn !== asked) return
    suggestions.value = answer
    // On a route its own vehicles are kept when they are enough. Else the best one that is free.
    picked.value = answer.find(row => (kind.value === 'new' ? row.fits && !row.busy_on.length : row.fits && row.on_route)) || null
  } catch {
    // Without a proposal, the route is made without a vehicle.
  } finally {
    if (turn === asked) loading.value = false
  }
})

async function save() {
  saving.value = true
  const vehicleIds = (picked.value?.vehicles || []).map(vehicle => vehicle.id)
  try {
    if (kind.value === 'new') {
      await store.createRoute({ name: name.value.trim(), start_date: day.value, stops: [{ job_id: props.job.id }], vehicle_ids: vehicleIds })
    } else {
      const route = chosenRoute.value
      await store.addStop(route.id, props.job.id)
      if (picked.value && !picked.value.on_route) {
        for (const vehicle of route.vehicles || []) {
          if (!vehicleIds.includes(vehicle.vehicle_id)) await store.removeVehicle(route.id, vehicle.vehicle_id)
        }
        const there = new Set((route.vehicles || []).map(vehicle => vehicle.vehicle_id))
        for (const [index, id] of vehicleIds.entries()) {
          if (!there.has(id)) await store.assignVehicle(route.id, id, index)
        }
      }
    }
    $q.notify({ type: isOnline() ? 'positive' : 'info', message: isOnline() ? t('common.saved') : t('warehouse.packing.savedOffline') })
    emit('saved')
    emit('update:modelValue', false)
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('common.saveFailed')) })
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.route-dialog__routes {
  max-height: 30vh;
  overflow-y: auto;
}
</style>

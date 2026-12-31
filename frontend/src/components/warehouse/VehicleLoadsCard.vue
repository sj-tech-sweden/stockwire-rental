<template>
  <q-card v-if="visible" class="ec-card">
    <q-card-section>
      <div class="text-h6">{{ home ? t('warehouse.prepack.homeTitle') : t('warehouse.prepack.loadedTitle') }}</div>
      <div class="text-caption text-grey-7">{{ home ? t('warehouse.prepack.homeHint') : t('warehouse.prepack.loadedHint') }}</div>
    </q-card-section>
    <q-card-section class="q-pt-none">
      <q-list bordered separator class="rounded-borders">
        <q-expansion-item v-for="group in groups" :key="group.key" :default-opened="group.open" expand-separator>
          <template #header>
            <q-item-section avatar><q-icon :name="group.icon" :color="group.color" /></q-item-section>
            <q-item-section>
              <q-item-label class="text-weight-medium">{{ group.label }}</q-item-label>
              <q-item-label caption>{{ group.caption }}</q-item-label>
            </q-item-section>
            <q-item-section side>
              <div class="row items-center q-gutter-xs">
                <EcStatusChip v-if="group.load?.too_heavy" :label="t('routePlanner.overCapacityWeight')" tone="danger" icon="warning" />
                <EcStatusChip v-else-if="group.load?.too_full" :label="t('routePlanner.overCapacityVolume')" tone="warning" icon="warning" />
                <EcStatusChip v-if="group.load && !group.load.planned && hasPlan" :label="t('warehouse.prepack.notPlanned')" tone="info" />
                <EcStatusChip :label="String(countUnits(group.entries))" />
              </div>
            </q-item-section>
          </template>
          <q-list dense separator>
            <q-item v-for="entry in group.entries" :key="entry.device_id || `p${entry.product_id}`">
              <q-item-section avatar><q-icon :name="entry.is_case ? 'inventory_2' : 'category'" size="xs" /></q-item-section>
              <q-item-section>
                <q-item-label><span v-if="entry.quantity > 1">{{ entry.quantity }} × </span>{{ caseLabel(entry) }}</q-item-label>
                <q-item-label v-if="entry.contents" caption>{{ t('warehouse.prepack.withContents', { count: entry.contents }, entry.contents) }}</q-item-label>
              </q-item-section>
              <q-item-section v-if="authStore.canScan && (home || prepacking.vehiclesOn)" side>
                <q-btn flat dense round icon="more_vert" :aria-label="t('warehouse.prepack.changeVehicleOf', { item: caseLabel(entry) })">
                  <q-menu>
                    <q-list dense style="min-width: 220px">
                      <template v-if="prepacking.vehiclesOn">
                        <q-item-label header>{{ t('warehouse.prepack.isIn') }}</q-item-label>
                        <q-item v-for="option in options" :key="option.id ?? 'none'" v-close-popup clickable @click="change(entry, { vehicle_id: option.id })">
                          <q-item-section>{{ option.name }}</q-item-section>
                        </q-item>
                      </template>
                      <q-item v-else-if="group.key === 'left'" v-close-popup clickable @click="change(entry, { vehicle_id: null })">
                        <q-item-section>{{ t('warehouse.prepack.markLoaded') }}</q-item-section>
                      </q-item>
                      <q-item v-if="home && group.key !== 'left'" v-close-popup clickable @click="change(entry, { unload: true })">
                        <q-item-section>{{ t('warehouse.prepack.notLoadedAfterAll') }}</q-item-section>
                      </q-item>
                    </q-list>
                  </q-menu>
                </q-btn>
              </q-item-section>
            </q-item>
          </q-list>
        </q-expansion-item>
      </q-list>
    </q-card-section>
  </q-card>
</template>

<script setup>
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useVehicleNames } from '../../composables/useVehicleNames'
import { useAuthStore } from '../../stores/auth'
import { usePrepackingStore } from '../../stores/prepacking'
import { caseLabel, countUnits, summarizeLines } from '../../utils/job-cases'
import { groupByVehicle } from '../../utils/prepacking'
import { translateScanError } from '../../utils/scan-messages'

// What is in which vehicle. On the way home, what is still at the venue comes first.
const props = defineProps({
  jobId: { type: Number, required: true },
  direction: { type: String, default: 'out' },
})

const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const prepacking = usePrepackingStore()
const { vehicleName, vehicleOptions, loadText } = useVehicleNames(computed(() => props.jobId))

const home = computed(() => props.direction === 'home')
const view = computed(() => prepacking.loads[props.jobId] || null)
const totals = computed(() => prepacking.transport[props.jobId]?.[props.direction] || [])
const hasPlan = computed(() => totals.value.some(row => row.planned))
const options = computed(() => vehicleOptions(props.direction))
// Without vehicles, what is out needs no list of its own: it is in the list of cases.
const visible = computed(() => {
  if (!view.value?.entries.length) return false
  return home.value || (prepacking.vehiclesOn && view.value.entries.some(entry => entry.out.some(part => part.vehicle_id)))
})

const groups = computed(() => {
  const { vehicles, without, rest } = groupByVehicle(view.value, props.direction, totals.value.map(row => row.vehicle_id).filter(Boolean))
  const result = []
  const summary = entries => summarizeLines(entries)
  const left = { key: 'left', icon: 'pending_actions', color: 'warning', label: t('warehouse.prepack.leftAtVenue'), caption: summary(rest), entries: rest, open: true }
  if (home.value && rest.length) result.push(left)
  if (!prepacking.vehiclesOn) {
    const loaded = [...vehicles.flatMap(group => group.entries), ...without]
    if (loaded.length) result.push({ key: 'loaded', icon: 'check_circle', color: 'positive', label: t('warehouse.prepack.loaded'), caption: summary(loaded), entries: loaded })
    return result
  }
  for (const { vehicleId, entries } of vehicles) {
    const load = totals.value.find(row => row.vehicle_id === vehicleId)
    result.push({ key: vehicleId, icon: 'local_shipping', color: 'primary', label: vehicleName(vehicleId), caption: load ? loadText(load) : summary(entries), load, entries })
  }
  // On the way out, what is out went along with something, also when nobody said with what.
  const loose = home.value ? without : [...without, ...rest]
  if (loose.length) result.push({ key: 'none', icon: 'help_outline', color: undefined, label: t('warehouse.prepack.noVehicle'), caption: summary(loose), entries: loose })
  return result
})

let releases = []
watch(() => props.jobId, jobId => {
  releases.forEach(release => release())
  releases = [prepacking.follow('loads', jobId), prepacking.follow('transport', jobId)]
}, { immediate: true })
onBeforeUnmount(() => releases.forEach(release => release()))

async function change(entry, fields) {
  const what = entry.device_id ? { device_id: entry.device_id } : { product_id: entry.product_id }
  try {
    const { queued } = await prepacking.changeVehicle(props.jobId, { direction: props.direction, ...what, ...fields })
    if (queued) $q.notify({ type: 'info', message: t('warehouse.packing.savedOffline'), position: 'top' })
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('common.saveFailed')), position: 'top' })
  }
}
</script>

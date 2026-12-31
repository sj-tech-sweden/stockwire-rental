<template>
  <q-card v-if="rows.length || taken.length || (loading && complete)" class="ec-card">
    <q-card-section>
      <div class="text-h6">{{ loading ? t('warehouse.prepack.leftToLoad') : t('warehouse.prepack.prepackedTitle') }}</div>
      <div class="text-caption text-grey-7">{{ loading ? t('warehouse.prepack.leftToLoadHint') : t('warehouse.prepack.prepackedHint') }}</div>
    </q-card-section>

    <q-card-section v-if="taken.length" class="q-pt-none">
      <EcBanner tone="warning">
        <div class="text-weight-medium">{{ t('warehouse.prepack.takenTitle') }}</div>
        <div v-for="line in taken" :key="line.id">
          {{ t('warehouse.prepack.takenLine', { item: itemLabel(line), job: line.taken_by_job_code }) }}
          <span v-if="line.case_tag">({{ t('warehouse.packing.caseInside', { case: caseName(line) }) }})</span>
        </div>
        <template v-if="authStore.canScan" #action>
          <q-btn flat dense no-caps :label="t('warehouse.prepack.dismissTaken')" @click="undo(taken.map(line => line.id))" />
        </template>
      </EcBanner>
    </q-card-section>

    <q-card-section v-if="rows.length" class="q-pt-none">
      <q-list bordered separator class="rounded-borders">
        <q-expansion-item
          v-for="row in rows"
          :key="row.key"
          :style="{ paddingLeft: `${Math.min(row.depth, 4) * 20}px` }"
          expand-separator
        >
          <template #header>
            <q-item-section avatar>
              <q-icon :name="row.icon" :color="row.isOpen ? 'primary' : undefined" />
            </q-item-section>
            <q-item-section>
              <q-item-label class="text-weight-medium">{{ row.label }}</q-item-label>
              <q-item-label caption>{{ summarizeLines(row.lines) || t('warehouse.packing.caseEmpty') }}</q-item-label>
              <q-item-label v-if="row.waiting_place" caption>
                <q-icon name="place" /> {{ t('warehouse.prepack.waitingAt', { place: row.waiting_place }) }}
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <div class="row items-center justify-end q-gutter-xs">
                <EcStatusChip v-if="row.isOpen" :label="t('warehouse.packing.caseIsOpen')" tone="info" />
                <EcStatusChip v-if="row.queued" :label="t('warehouse.packing.waitingToSync')" tone="info" />
                <EcStatusChip v-if="row.problem" :label="t('warehouse.prepack.mustBeReplaced')" tone="danger" />
                <EcStatusChip v-else-if="row.lines.some(line => line.problem)" :label="t('warehouse.prepack.hasProblem')" tone="danger" />
                <EcStatusChip :label="String(countUnits(row.lines))" />
                <template v-if="authStore.canScan && row.is_case && !row.queued">
                  <q-btn v-if="loading && row.depth === 0" flat dense no-caps color="primary" icon="local_shipping" :label="t('warehouse.prepack.loadCase')" @click.stop="emit('load', row.asset_tag)" />
                  <q-btn flat dense round icon="more_vert" :aria-label="t('warehouse.prepack.caseActions', { case: row.label })" @click.stop>
                    <q-menu>
                      <q-list dense style="min-width: 220px">
                        <q-item v-close-popup clickable @click="pickPlace(row)">
                          <q-item-section>{{ t('warehouse.prepack.setPlace') }}</q-item-section>
                        </q-item>
                        <q-item v-close-popup clickable @click="undoCase(row)">
                          <q-item-section>{{ t('warehouse.prepack.undoCase') }}</q-item-section>
                        </q-item>
                      </q-list>
                    </q-menu>
                  </q-btn>
                </template>
              </div>
            </q-item-section>
          </template>
          <q-list dense separator>
            <q-item v-for="line in row.lines" :key="line.id">
              <q-item-section avatar>
                <q-icon :name="line.is_case ? 'inventory_2' : 'subdirectory_arrow_right'" size="xs" />
              </q-item-section>
              <q-item-section>
                <q-item-label>{{ itemLabel(line) }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <div class="row items-center no-wrap q-gutter-xs">
                  <EcStatusChip v-if="line.queued" :label="t('warehouse.packing.waitingToSync')" tone="info" />
                  <EcStatusChip v-if="line.problem" :label="`${statusLabel(line.problem)} · ${t('warehouse.prepack.mustBeReplaced')}`" tone="danger" />
                  <EcStatusChip v-else-if="!line.needed" :label="t('warehouse.prepack.notNeeded')" tone="warning" />
                  <q-btn
                    v-if="authStore.canScan && !line.queued"
                    flat dense round
                    icon="undo"
                    :aria-label="t('warehouse.prepack.takeOutLine', { item: itemLabel(line) })"
                    @click="undo([line.id])"
                  >
                    <q-tooltip>{{ t('warehouse.prepack.takeOut') }}</q-tooltip>
                  </q-btn>
                </div>
              </q-item-section>
            </q-item>
          </q-list>
        </q-expansion-item>
      </q-list>
    </q-card-section>
    <q-card-section v-else-if="loading && complete" class="q-pt-none">
      <EcEmptyState icon="task_alt" :text="t('warehouse.prepack.allLoaded')" dense />
    </q-card-section>

    <EcDialog v-model="place.open" :title="t('warehouse.prepack.setPlace')" size="sm">
      <div class="q-mb-sm">{{ t('warehouse.prepack.setPlaceHint') }}</div>
      <SearchSelect v-model="place.zoneId" :options="zoneOptions" clearable :label="t('scan.location')" />
      <template #actions>
        <q-btn v-close-popup flat :label="t('app.actions.cancel')" />
        <q-btn v-close-popup unelevated color="primary" :label="t('app.actions.save')" @click="savePlace" />
      </template>
    </EcDialog>
  </q-card>
</template>

<script setup>
import { computed, onBeforeUnmount, reactive, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import SearchSelect from '../SearchSelect.vue'
import { useAuthStore } from '../../stores/auth'
import { DEVICE_STATUSES, useInventoryStore } from '../../stores/inventory'
import { usePackingStore } from '../../stores/packing'
import { usePrepackingStore } from '../../stores/prepacking'
import { confirm } from '../../utils/confirm'
import { caseLabel, caseTree, countUnits, summarizeLines } from '../../utils/job-cases'
import { openCasesKey } from '../../utils/packing'
import { prepackedTree } from '../../utils/prepacking'
import { translateScanError } from '../../utils/scan-messages'

// What is packed for the job and still in the warehouse, by case. While loading it is what is left to load.
const props = defineProps({
  jobId: { type: Number, required: true },
  loading: { type: Boolean, default: false },
})
// A case to load, by its asset tag.
const emit = defineEmits(['load'])

const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const inventoryStore = useInventoryStore()
const packing = usePackingStore()
const prepacking = usePrepackingStore()

const view = computed(() => prepacking.prepacked[props.jobId] || null)
const taken = computed(() => view.value?.taken || [])
const complete = computed(() => Boolean(view.value?.needed) && view.value.loaded >= view.value.needed)
const openCode = computed(() => packing.openCases[openCasesKey(props.jobId, props.loading ? 'pack' : 'prepack')]?.at(-1)?.code)
const rows = computed(() => {
  const tree = prepackedTree(view.value)
  const cases = caseTree(tree).map(item => ({
    ...item,
    key: item.id,
    label: caseLabel(item),
    icon: 'inventory_2',
    isOpen: item.asset_tag === openCode.value,
  }))
  const loose = tree.loose.filter(line => !line.is_case)
  if (loose.length) cases.push({ key: 'loose', label: t('returns.looseItems'), icon: 'category', depth: 0, lines: loose })
  return cases
})
const zoneOptions = computed(() => (inventoryStore.zones || []).map(zone => ({ label: zone.path || zone.name, value: zone.id })))
const place = reactive({ open: false, itemId: null, zoneId: null })

let release = null
watch(() => props.jobId, jobId => {
  release?.()
  release = prepacking.follow('prepacked', jobId)
}, { immediate: true })
onBeforeUnmount(() => release?.())

function itemLabel(line) {
  return `${line.quantity > 1 ? `${line.quantity} × ` : ''}${caseLabel(line)}`
}

function caseName(line) {
  return caseLabel({ product_name: line.case_name, asset_tag: line.case_tag })
}

function statusLabel(status) {
  const known = DEVICE_STATUSES.find(item => item.value === status)
  return known ? t(known.labelKey) : status
}

function pickPlace(row) {
  Object.assign(place, { open: true, itemId: row.id, zoneId: row.waiting_zone_id ?? null })
}

function savePlace() {
  const label = zoneOptions.value.find(option => option.value === place.zoneId)?.label ?? null
  return run(prepacking.setWaitingPlace(props.jobId, place.itemId, place.zoneId ?? null, label))
}

function undo(ids) {
  return run(prepacking.undo(props.jobId, ids))
}

function undoCase(row) {
  confirm($q, t, {
    title: t('warehouse.prepack.undoCase'),
    message: t('warehouse.prepack.undoCaseConfirm', { case: row.label }),
    okLabel: t('warehouse.prepack.undoCase'),
  }).onOk(() => undo([row.id]))
}

async function run(change) {
  try {
    const { queued } = await change
    if (queued) $q.notify({ type: 'info', message: t('warehouse.packing.savedOffline'), position: 'top' })
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('common.saveFailed')), position: 'top' })
  }
}
</script>

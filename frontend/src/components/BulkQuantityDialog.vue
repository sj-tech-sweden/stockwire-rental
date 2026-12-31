<template>
  <EcDialog
    :model-value="modelValue"
    persistent
    @update:model-value="value => !value && cancel()"
    :title="t('bulkStock.howMany', { product: productName })"
    :subtitle="onHand !== null ? t('bulkStock.onHandTotal', { count: onHand }) : ''"
    size="sm"
  >
    <div class="q-gutter-md">
      <q-option-group
        v-if="showSource"
        v-model="source"
        type="radio"
        dense
        :options="sourceOptions"
        :aria-label="t('jobMoves.comesFrom')"
      />
      <CalcInput live integer
        ref="quantityRef"
        v-model="quantity"
        :min="1"
        outlined
        dense
        autofocus
        :label="t('bulkStock.quantity')"
        :rules="[value => Number(value) >= 1 || t('bulkStock.quantityAtLeastOne'), value => !tooMany(value) || tooManyText]"
        @keyup.enter="submit"
      />
      <StockOwnerSelect
        v-model="owner"
        :owners="ownersHere"
        :clearable="!ownerRequired"
        :hint="action === 'job_out' ? t('bulkStock.ownerAnyHint') : ''"
      />
      <q-select
        v-if="showFromZone && !sourceRow"
        v-model="fromZoneId"
        :options="levelOptions"
        :label="t('bulkStock.takeFrom')"
        outlined
        dense
        emit-value
        map-options
        :clearable="action === 'job_out'"
        :hint="action === 'job_out' ? t('bulkStock.takeFromAnyHint') : ''"
      />
      <SearchSelect
        v-if="showToZone"
        v-model="toZoneId"
        :options="zoneOptions"
        :label="action === 'job_in' ? t('bulkStock.putBackIn') : t('bulkStock.moveTo')"
        :clearable="action === 'job_in'"
        :hint="action === 'job_in' ? t('bulkStock.putBackInHint') : ''"
      />
    </div>
    <template #actions>
      <q-btn flat :label="t('common.cancel')" @click="cancel" />
      <q-btn unelevated color="primary" :label="t('common.save')" :disable="!canSubmit" @click="submit" />
    </template>
  </EcDialog>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import SearchSelect from './SearchSelect.vue'
import StockOwnerSelect from './StockOwnerSelect.vue'
import { ownersInLevels, ownerValue } from '../utils/bulk-stock'
import { zonePaths, zoneSelectOptions } from '../utils/inventory-helpers'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  productName: { type: String, default: '' },
  action: { type: String, default: 'job_out' },
  suggestedQuantity: { type: Number, default: null },
  onHand: { type: Number, default: null },
  // Where the product is now: [{ zone_id, zone_name, on_hand, owner }]
  levels: { type: Array, default: () => [] },
  // Whose units it can be, when they aren't all the product owner's: on the shelf, or for a
  // check-in, out on the job.
  owners: { type: Array, default: () => [] },
  // The bin that was scanned: the units come from there.
  presetFromZoneId: { type: Number, default: null },
  // Every location, for a move or a check-in: [{ id, name, code }]
  zones: { type: Array, default: () => [] },
  // A move already has a target from the scan page.
  presetToZoneId: { type: Number, default: null },
  // Scanning out: other jobs that units are out on, to take them straight from there:
  // [{ job_code, quantity, owners }], and the one that was chosen.
  sources: { type: Array, default: () => [] },
  presetSource: { type: String, default: null },
})
const emit = defineEmits(['update:modelValue', 'submit', 'cancel'])
const { t } = useI18n()

const quantity = ref(null)
const fromZoneId = ref(null)
const toZoneId = ref(null)
const owner = ref(null)
const quantityRef = ref(null)
const WAREHOUSE = ''
// The code of the job the units come from
const source = ref(WAREHOUSE)

watch(() => props.modelValue, open => {
  if (!open) return
  const preset = props.sources.find(row => row.job_code === props.presetSource)
    // Nothing on the shelf, so they can only come from a job.
    || (showSource.value && props.onHand === 0 ? props.sources[0] : null)
  source.value = preset?.job_code || WAREHOUSE
  quantity.value = props.suggestedQuantity || preset?.quantity || null
  fromZoneId.value = props.presetFromZoneId ?? (props.levels.length === 1 ? props.levels[0].zone_id : null)
  owner.value = null
  toZoneId.value = props.presetToZoneId
})

const showSource = computed(() => props.action === 'job_out' && props.sources.length > 0)
const sourceRow = computed(() => props.sources.find(row => row.job_code === source.value) || null)
const sourceOptions = computed(() => [
  { label: props.onHand === null ? t('jobMoves.warehouse') : t('jobMoves.warehouseCount', { count: props.onHand }), value: WAREHOUSE },
  ...props.sources.map(row => ({ label: t('jobMoves.jobCount', { job: row.job_code, count: row.quantity }), value: row.job_code })),
])
const tooMany = value => Boolean(sourceRow.value) && Number(value) > sourceRow.value.quantity
const tooManyText = computed(() => t('bulkStock.errorMoreThanOut', {
  out: sourceRow.value?.quantity, product: props.productName, job: source.value,
}))
watch(sourceRow, row => {
  if (row && tooMany(quantity.value)) quantity.value = row.quantity
})

// The units in one location have one owner, so there is nothing to choose for a move.
const ownersHere = computed(() => {
  if (props.action === 'move') return []
  if (sourceRow.value) return sourceRow.value.owners || []
  return props.action === 'job_in' || !props.levels.length ? props.owners : ownersInLevels(props.levels, fromZoneId.value)
})
// Units going out have an order to follow, but nobody can guess whose came back.
const ownerRequired = computed(() => Boolean(
  props.action === 'job_in'
  && ownersHere.value.length > 1
  // One location can't hold units of several owners.
  && (toZoneId.value || Number(quantity.value) < ownersHere.value.reduce((sum, row) => sum + row.quantity, 0))
))
watch(ownersHere, rows => {
  if (owner.value != null && !rows.some(row => ownerValue(row) === owner.value)) owner.value = null
})
// The suggestion was for everybody's units.
watch(owner, value => {
  const units = ownersHere.value.find(row => ownerValue(row) === value)?.quantity
  if (value != null && Number(quantity.value) > units) quantity.value = units
})

const paths = computed(() => zonePaths(props.zones))
const levelOptions = computed(() => props.levels.map(level => ({
  label: `${paths.value.get(level.zone_id) || level.zone_name || level.zone_code || level.zone_id} (${level.on_hand})`,
  value: level.zone_id,
})))
const zoneOptions = computed(() => zoneSelectOptions(props.zones))
const showFromZone = computed(() => (props.action === 'move' || props.action === 'job_out') && props.levels.length > 1)
const showToZone = computed(() => props.action === 'job_in' || (props.action === 'move' && !props.presetToZoneId))
const canSubmit = computed(() => {
  if (!(Number(quantity.value) >= 1) || tooMany(quantity.value)) return false
  if (props.action === 'move' && props.levels.length > 1 && !fromZoneId.value) return false
  if (props.action === 'move' && !toZoneId.value) return false
  if (ownerRequired.value && owner.value == null) return false
  return true
})

function submit() {
  if (!canSubmit.value) return
  emit('submit', {
    quantity: Number(quantity.value),
    from_zone_id: showFromZone.value && !sourceRow.value ? fromZoneId.value || null : null,
    owner_crew_id: owner.value,
    zone_id: toZoneId.value || null,
    ...(props.action === 'job_out' ? { from_job: sourceRow.value?.job_code || null } : {}),
  })
  emit('update:modelValue', false)
}

function cancel() {
  emit('cancel')
  emit('update:modelValue', false)
}
</script>

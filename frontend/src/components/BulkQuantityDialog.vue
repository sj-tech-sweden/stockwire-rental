<template>
  <q-dialog :model-value="modelValue" persistent @update:model-value="value => !value && cancel()">
    <q-card class="ec-card" style="min-width: 320px; max-width: 92vw">
      <q-card-section>
        <div class="text-h6">{{ t('bulkStock.howMany', { product: productName }) }}</div>
        <div v-if="onHand !== null" class="text-caption text-grey-7">{{ t('bulkStock.onHandTotal', { count: onHand }) }}</div>
      </q-card-section>
      <q-card-section class="q-gutter-md">
        <CalcInput live integer
          ref="quantityRef"
          v-model="quantity"
          :min="1"
          outlined
          dense
          autofocus
          :label="t('bulkStock.quantity')"
          :rules="[value => Number(value) >= 1 || t('bulkStock.quantityAtLeastOne')]"
          @keyup.enter="submit"
        />
        <q-select
          v-if="showFromZone"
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
        <q-select
          v-if="showToZone"
          v-model="toZoneId"
          :options="zoneOptions"
          :label="action === 'job_in' ? t('bulkStock.putBackIn') : t('bulkStock.moveTo')"
          outlined
          dense
          emit-value
          map-options
          use-input
          input-debounce="0"
          :clearable="action === 'job_in'"
          :hint="action === 'job_in' ? t('bulkStock.putBackInHint') : ''"
          @filter="filterZones"
        />
      </q-card-section>
      <q-card-actions align="right">
        <q-btn flat :label="t('common.cancel')" @click="cancel" />
        <q-btn unelevated color="primary" :label="t('common.save')" :disable="!canSubmit" @click="submit" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  productName: { type: String, default: '' },
  action: { type: String, default: 'job_out' },
  suggestedQuantity: { type: Number, default: null },
  onHand: { type: Number, default: null },
  // Where the product is now: [{ zone_id, zone_name, on_hand }]
  levels: { type: Array, default: () => [] },
  // Every location, for a move or a check-in: [{ id, name, code }]
  zones: { type: Array, default: () => [] },
  // A move already has a target from the scan page.
  presetToZoneId: { type: Number, default: null },
})
const emit = defineEmits(['update:modelValue', 'submit', 'cancel'])
const { t } = useI18n()

const quantity = ref(null)
const fromZoneId = ref(null)
const toZoneId = ref(null)
const zoneFilter = ref('')
const quantityRef = ref(null)

watch(() => props.modelValue, open => {
  if (!open) return
  quantity.value = props.suggestedQuantity || null
  fromZoneId.value = props.levels.length === 1 ? props.levels[0].zone_id : null
  toZoneId.value = props.presetToZoneId
  zoneFilter.value = ''
})

const levelOptions = computed(() => props.levels.map(level => ({
  label: `${level.zone_name || level.zone_code || level.zone_id} (${level.on_hand})`,
  value: level.zone_id,
})))
const zoneOptions = computed(() => {
  const needle = zoneFilter.value.toLowerCase()
  return props.zones
    .filter(zone => !needle || `${zone.name} ${zone.code || ''}`.toLowerCase().includes(needle))
    .map(zone => ({ label: zone.code ? `${zone.name} (${zone.code})` : zone.name, value: zone.id }))
})
const showFromZone = computed(() => (props.action === 'move' || props.action === 'job_out') && props.levels.length > 1)
const showToZone = computed(() => props.action === 'job_in' || (props.action === 'move' && !props.presetToZoneId))
const canSubmit = computed(() => {
  if (!(Number(quantity.value) >= 1)) return false
  if (props.action === 'move' && props.levels.length > 1 && !fromZoneId.value) return false
  if (props.action === 'move' && !toZoneId.value) return false
  return true
})

function filterZones(value, update) {
  update(() => { zoneFilter.value = String(value || '') })
}

function submit() {
  if (!canSubmit.value) return
  emit('submit', {
    quantity: Number(quantity.value),
    from_zone_id: showFromZone.value ? fromZoneId.value || null : null,
    zone_id: toZoneId.value || null,
  })
  emit('update:modelValue', false)
}

function cancel() {
  emit('cancel')
  emit('update:modelValue', false)
}
</script>

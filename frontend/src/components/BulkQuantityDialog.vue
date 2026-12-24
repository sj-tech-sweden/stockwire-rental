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
const quantityRef = ref(null)

watch(() => props.modelValue, open => {
  if (!open) return
  quantity.value = props.suggestedQuantity || null
  fromZoneId.value = props.levels.length === 1 ? props.levels[0].zone_id : null
  toZoneId.value = props.presetToZoneId
})

const levelOptions = computed(() => props.levels.map(level => ({
  label: `${level.zone_name || level.zone_code || level.zone_id} (${level.on_hand})`,
  value: level.zone_id,
})))
const zoneOptions = computed(() => {
  return props.zones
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

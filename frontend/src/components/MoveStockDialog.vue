<template>
  <EcDialog :model-value="modelValue" :title="t('bulkStock.moveTitle')" size="sm" data-test="stock-move-dialog" @update:model-value="emit('update:modelValue', $event)">
    <div v-if="moving" class="q-gutter-md">
      <div>{{ moving.product }}</div>
      <SearchSelect v-model="target" :options="places" :label="t('bulkStock.moveTo')" autofocus data-test="stock-move-target" />
      <CalcInput v-model="quantity" live integer :min="1" :max="moving.count" outlined dense :label="t('bulkStock.quantity')" :hint="t('bulkStock.onHandTotal', { count: moving.count })" data-test="stock-move-quantity" />
    </div>
    <template #actions>
      <q-btn flat no-caps :label="t('common.cancel')" @click="emit('update:modelValue', false)" />
      <q-btn unelevated no-caps color="primary" :label="t('bulkStock.move')" :disable="!canMove" :loading="saving" data-test="stock-move-confirm" @click="move" />
    </template>
  </EcDialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import CalcInput from './CalcInput.vue'
import SearchSelect from './SearchSelect.vue'
import { useInventoryStore } from '../stores/inventory'
import { translateScanError } from '../utils/scan-messages'

// Moves units counted by quantity from one location to another.
const props = defineProps({
  modelValue: Boolean,
  row: { type: Object, default: null }, // from stockRowsIn()
  options: { type: Array, default: () => [] }, // the locations to choose from
})
const emit = defineEmits(['update:modelValue', 'moved'])
const { t } = useI18n()
const $q = useQuasar()
const store = useInventoryStore()

const moving = ref(null) // as it was when the dialog opened
const target = ref(null)
const quantity = ref(null)
const saving = ref(false)
const places = computed(() => props.options.filter(option => option.value !== moving.value?.zoneId))
const canMove = computed(() => target.value != null && Number.isInteger(quantity.value) && quantity.value >= 1 && quantity.value <= moving.value.count)

watch(() => props.modelValue, (open) => {
  if (!open) return
  moving.value = props.row
  target.value = null
  quantity.value = props.row?.count ?? null
})

async function move() {
  saving.value = true
  try {
    const stock = await store.moveBulkStock(moving.value.productId, { from_zone_id: moving.value.zoneId, to_zone_id: target.value, quantity: quantity.value })
    $q.notify({ type: stock?._offline_queued ? 'info' : 'positive', message: stock?._offline_queued ? t('warehouse.packing.savedOffline') : t('common.saved') })
    emit('update:modelValue', false)
    emit('moved')
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('common.saveFailed')) })
  } finally {
    saving.value = false
  }
}
</script>

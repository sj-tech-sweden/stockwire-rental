<template>
  <EcDialog
    :model-value="modelValue"
    @update:model-value="value => emit('update:modelValue', value)"
    :title="t('stocktake.addDialogTitle', { zone: zoneLabel })"
    :close-label="t('app.actions.close')"
    size="xl"
  >
    <div v-if="!product" style="max-height: 55vh; overflow: auto" data-test="product-picker">
      <ProductPicker :compact="$q.screen.lt.md" :products="products" :empty-label="t('stocktake.noProductsMatch')">
        <template #product="{ product: row }">
          <q-item clickable dense class="rounded-borders" :data-test="`add-product-${row.id}`" @click="productId = row.id">
            <q-item-section>
              <q-item-label>{{ row.name }}</q-item-label>
              <q-item-label caption>{{ [row.sku, row.brand].filter(Boolean).join(' · ') }}</q-item-label>
            </q-item-section>
            <q-item-section v-if="row.tracking_mode === 'bulk'" side><EcStatusChip :label="t('stocktake.bulkBadge')" /></q-item-section>
          </q-item>
        </template>
      </ProductPicker>
    </div>
    <div v-else class="row items-center q-gutter-sm">
      <div class="col text-subtitle2" data-test="add-product">{{ product.name }}<span v-if="product.sku" class="text-grey-7"> · {{ product.sku }}</span></div>
      <q-btn flat dense no-caps color="primary" icon="swap_horiz" :label="t('stocktake.changeProduct')" data-test="change-product" @click="productId = null" />
    </div>

    <template v-if="product && isBulk">
      <div class="text-caption text-grey-7 q-mt-sm" data-test="stock-elsewhere">
        <template v-if="levelsElsewhere.length">
          <div v-for="level in levelsElsewhere" :key="level.zone_id">{{ t('stocktake.systemHasIn', { count: level.on_hand, zone: zonePath(level.zone_id) }) }}</div>
        </template>
        <template v-else>{{ t('stocktake.systemHasNowhere') }}</template>
      </div>
      <CalcInput live integer
        v-model="quantity" :min="0" outlined dense class="q-mt-sm"
        :label="t('stocktake.howManyHere', { product: product.name })"
        data-test="add-quantity"
        @keyup.enter="saveQuantity"
      />
      <StockOwnerSelect v-model="owner" :owners="owners" class="q-mt-sm" />
      <div class="text-caption text-grey-7 q-mt-xs">{{ t('stocktake.addBulkHint') }}</div>
    </template>

    <template v-else-if="product">
      <div class="text-caption text-grey-7 q-mt-sm">{{ t('stocktake.addDevicesHint') }}</div>
      <q-btn-toggle
        v-model="place" dense no-caps unelevated toggle-color="primary" color="grey-3" text-color="grey-9" class="q-mt-sm"
        :options="placeOptions" data-test="place-filter"
      />
      <q-list v-if="deviceRows.length" dense separator class="q-mt-xs" style="max-height: 280px; overflow: auto">
        <q-item v-for="row in deviceRows" :key="row.id" tag="label" :disable="row.countedHere" :data-test="`device-${row.id}`">
          <q-item-section side>
            <q-checkbox v-model="picked" :val="row.id" :disable="row.countedHere" />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ row.label }}</q-item-label>
            <q-item-label caption>
              <template v-if="row.countedHere">{{ t('stocktake.alreadyCountedHere') }}</template>
              <template v-else-if="row.atHere">{{ t('stocktake.systemSaysHere') }}</template>
              <template v-else-if="row.zoneId">{{ t('stocktake.nowIn', { zone: zonePath(row.zoneId) }) }}</template>
              <template v-else-if="row.caseLabel">{{ t('stocktake.packedInCase', { case: row.caseLabel }) }}</template>
              <template v-else>{{ t('stocktake.noLocation') }}</template>
            </q-item-label>
          </q-item-section>
        </q-item>
      </q-list>
      <div v-else class="text-caption text-grey-7 q-mt-sm">{{ t('stocktake.noDevicesOfProduct') }}</div>
    </template>
    <template #actions>
      <q-btn flat no-caps :label="t('app.actions.cancel')" @click="emit('update:modelValue', false)" />
      <q-btn
        v-if="product && isBulk" unelevated no-caps color="primary" :label="t('stocktake.countHere')"
        :disable="!validQuantity" data-test="save-quantity" @click="saveQuantity"
      />
      <q-btn
        v-else-if="product" unelevated no-caps color="primary" :label="t('stocktake.countDevicesHere', { count: picked.length }, picked.length)"
        :disable="!picked.length" data-test="save-devices" @click="saveDevices"
      />
    </template>
  </EcDialog>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { useInventoryStore } from '../stores/inventory'
import { buildZonePath } from '../utils/inventory-helpers'
import ProductPicker from './ProductPicker.vue'
import StockOwnerSelect from './StockOwnerSelect.vue'
import { ownersOfProduct } from '../utils/bulk-stock'
import { deviceLabelOf, devicesToAdd, filterDevicesByPlace } from '../utils/stocktake-add'

// Add something to the location being counted that the system does not expect there: a product
// found on the shelf (how many), or devices of a product (tick the ones you see). Applying the
// count then moves or adds them here.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  zoneId: { type: Number, default: null },
  zoneLabel: { type: String, default: '' },
  products: { type: Array, default: () => [] }, // what may be added (no rentals, in scope)
  devices: { type: Array, default: () => [] },
  zones: { type: Array, default: () => [] },
  countedHereIds: { type: Array, default: () => [] }, // devices already counted in this location
})
const emit = defineEmits(['update:modelValue', 'count-quantity', 'count-devices'])

const { t } = useI18n()
const inventory = useInventoryStore()
const productId = ref(null)
const quantity = ref(null)
const picked = ref([])
const place = ref('all')
const stock = ref(null)
const levels = computed(() => stock.value?.levels || [])
const owner = ref(null)

const product = computed(() => props.products.find(row => row.id === productId.value) || null)
const isBulk = computed(() => product.value?.tracking_mode === 'bulk')
// Units found in a location without any can be anyone's who owns some of the product.
const owners = computed(() => (
  levels.value.some(level => level.zone_id === props.zoneId) ? [] : ownersOfProduct(product.value)
))
const validQuantity = computed(() => (
  Number.isInteger(quantity.value) && quantity.value >= 0 && (owners.value.length < 2 || owner.value !== null)
))

const placeOptions = computed(() => [
  { label: t('stocktake.placeAll'), value: 'all' },
  { label: t('stocktake.placeNone'), value: 'none' },
  { label: t('stocktake.placeElsewhere'), value: 'elsewhere' },
])

const zonePath = zoneId => buildZonePath(zoneId, props.zones) || String(zoneId)
const levelsElsewhere = computed(() => levels.value.filter(level => level.on_hand > 0 && level.zone_id !== props.zoneId))
const deviceRows = computed(() => filterDevicesByPlace(devicesToAdd(props.devices, productId.value, props.zoneId, props.countedHereIds), place.value))

watch(productId, async (id) => {
  quantity.value = null
  owner.value = null
  picked.value = []
  place.value = 'all'
  stock.value = null
  const row = props.products.find(item => item.id === id)
  if (row?.tracking_mode === 'bulk') {
    try {
      stock.value = await inventory.fetchProductStock(id)
    } catch {
      stock.value = null // offline and never read: the count still works without the hint
    }
  }
})

watch(() => props.modelValue, (open) => {
  if (open) {
    productId.value = null
    quantity.value = null
    picked.value = []
  }
})

function saveQuantity() {
  if (!product.value || !validQuantity.value) return
  emit('count-quantity', {
    product: product.value, quantity: quantity.value, ...(owner.value === null ? {} : { owner: owner.value }),
  })
  emit('update:modelValue', false)
}

function saveDevices() {
  const rows = deviceRows.value.filter(row => picked.value.includes(row.id))
  if (!rows.length) return
  emit('count-devices', rows.map(row => ({
    device_id: row.id, label: deviceLabelOf(props.devices.find(d => d.id === row.id)), product_id: product.value.id, product_name: product.value.name,
  })))
  emit('update:modelValue', false)
}
</script>

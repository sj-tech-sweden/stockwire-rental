<template>
  <div class="bulk-stock-panel">
    <div class="row q-col-gutter-sm items-center q-mb-sm">
      <div class="col-auto">
        <q-badge color="positive" text-color="white" :label="t('bulkStock.onHandTotal', { count: stock?.on_hand ?? 0 })" />
      </div>
      <div class="col-auto">
        <q-badge color="info" text-color="white" :label="t('bulkStock.outTotal', { count: stock?.out ?? 0 })" />
      </div>
      <div v-if="stock?.consumable" class="col-auto">
        <q-badge color="grey-7" :label="t('inventory.productTypeConsumable')" />
      </div>
      <q-space />
      <div v-if="canEdit" class="col-auto row q-gutter-xs">
        <q-btn dense flat color="primary" icon="add_box" :label="t('bulkStock.receive')" @click="openAction('receive')" />
        <q-btn dense flat color="primary" icon="fact_check" :label="t('bulkStock.count')" @click="openAction('count')" />
        <q-btn dense flat color="primary" icon="swap_horiz" :label="t('bulkStock.move')" :disable="!stock?.levels?.length" @click="openAction('move')" />
      </div>
    </div>

    <q-list bordered separator dense class="rounded-borders q-mb-sm">
      <q-item-label header>{{ t('bulkStock.onShelves') }}</q-item-label>
      <q-item v-for="level in stock?.levels || []" :key="level.zone_id">
        <q-item-section>{{ level.zone_name || level.zone_code }}</q-item-section>
        <q-item-section side>{{ level.on_hand }}</q-item-section>
      </q-item>
      <q-item v-if="!stock?.levels?.length">
        <q-item-section class="text-grey-7">{{ t('bulkStock.noneOnShelves') }}</q-item-section>
      </q-item>
    </q-list>

    <q-list v-if="stock?.out_on_jobs?.length" bordered separator dense class="rounded-borders">
      <q-item-label header>{{ t('bulkStock.outOnJobs') }}</q-item-label>
      <q-item v-for="row in stock.out_on_jobs" :key="row.job_id" clickable :to="`/jobs/${row.job_id}`">
        <q-item-section>{{ row.job_code }}</q-item-section>
        <q-item-section side>{{ row.quantity }}</q-item-section>
      </q-item>
    </q-list>

    <q-dialog v-model="actionOpen">
      <q-card class="ec-card" style="min-width: 320px; max-width: 92vw">
        <q-card-section class="text-h6">{{ actionTitle }}</q-card-section>
        <q-card-section class="q-gutter-md">
          <q-select
            v-if="action === 'move'"
            v-model="form.from_zone_id"
            :options="levelOptions"
            :label="t('bulkStock.takeFrom')"
            outlined
            dense
            emit-value
            map-options
          />
          <q-select
            v-model="form.zone_id"
            :options="zoneOptions"
            :label="action === 'move' ? t('bulkStock.moveTo') : t('inventory.location')"
            outlined
            dense
            emit-value
            map-options
            use-input
            input-debounce="0"
            @filter="filterZones"
          />
          <CalcInput live integer
            v-model="form.quantity"
            :min="action === 'count' ? 0 : 1"
            outlined
            dense
            :label="action === 'count' ? t('bulkStock.countedQuantity') : t('bulkStock.quantity')"
            :hint="action === 'count' ? t('bulkStock.countHint', { count: currentInZone }) : ''"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('common.cancel')" @click="actionOpen = false" />
          <q-btn unelevated color="primary" :label="t('common.save')" :loading="saving" :disable="!canSave" @click="save" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { subscribeRealtime } from '../services/realtime/client'
import { translateScanError } from '../utils/scan-messages'

const props = defineProps({
  productId: { type: Number, required: true },
})

const { t } = useI18n()
const $q = useQuasar()
const store = useInventoryStore()
const auth = useAuthStore()

const stock = ref(null)
const action = ref('receive')
const actionOpen = ref(false)
const saving = ref(false)
const zoneFilter = ref('')
const form = reactive({ zone_id: null, from_zone_id: null, quantity: null })
let unsubscribe = null

const canEdit = computed(() => !auth.isViewer)

async function load() {
  try {
    stock.value = await store.fetchProductStock(props.productId)
  } catch {
    // Kept as it was; the next realtime event or open tries again.
  }
}

const actionTitle = computed(() => ({
  receive: t('bulkStock.receiveTitle'),
  count: t('bulkStock.countTitle'),
  move: t('bulkStock.moveTitle'),
})[action.value])

const levelOptions = computed(() => (stock.value?.levels || []).map(level => ({
  label: `${level.zone_name || level.zone_code} (${level.on_hand})`,
  value: level.zone_id,
})))
const zoneOptions = computed(() => {
  const needle = zoneFilter.value.toLowerCase()
  return (store.zones || [])
    .filter(zone => !needle || `${zone.name} ${zone.code || ''}`.toLowerCase().includes(needle))
    .map(zone => ({ label: zone.code ? `${zone.name} (${zone.code})` : zone.name, value: zone.id }))
})
const currentInZone = computed(() => (stock.value?.levels || []).find(level => level.zone_id === form.zone_id)?.on_hand ?? 0)
const canSave = computed(() => {
  const quantity = Number(form.quantity)
  if (!form.zone_id || !Number.isFinite(quantity)) return false
  if (action.value === 'count') return quantity >= 0 && form.quantity !== null && form.quantity !== ''
  if (action.value === 'move') return quantity >= 1 && !!form.from_zone_id && form.from_zone_id !== form.zone_id
  return quantity >= 1
})

function filterZones(value, update) {
  update(() => { zoneFilter.value = String(value || '') })
}

function openAction(kind) {
  action.value = kind
  const levels = stock.value?.levels || []
  form.from_zone_id = kind === 'move' && levels.length ? levels[0].zone_id : null
  form.zone_id = kind === 'move' ? null : (levels[0]?.zone_id ?? null)
  form.quantity = null
  actionOpen.value = true
}

async function save() {
  if (!canSave.value) return
  saving.value = true
  try {
    const quantity = Number(form.quantity)
    if (action.value === 'receive') {
      stock.value = await store.receiveBulkStock(props.productId, { zone_id: form.zone_id, quantity })
    } else if (action.value === 'count') {
      stock.value = await store.countBulkStock(props.productId, { zone_id: form.zone_id, counted: quantity })
    } else {
      stock.value = await store.moveBulkStock(props.productId, { from_zone_id: form.from_zone_id, to_zone_id: form.zone_id, quantity })
    }
    actionOpen.value = false
    $q.notify({
      type: stock.value?._offline_queued ? 'info' : 'positive',
      message: stock.value?._offline_queued ? t('warehouse.packing.savedOffline') : t('common.saved'),
    })
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('common.saveFailed')) })
  } finally {
    saving.value = false
  }
}

function onRealtime(event) {
  if (event.topic === 'inventory.updated' && event.payload?.entity === 'stock_level' && Number(event.payload?.id) === props.productId) {
    void load()
  } else if (event.topic === 'inventory.scan' && Number(event.payload?.product_id) === props.productId) {
    void load()
  }
}

watch(() => props.productId, () => { void load() })

onMounted(() => {
  void load()
  if (!store.zones?.length) void store.fetchZones().catch(() => {})
  unsubscribe = subscribeRealtime(onRealtime)
})

onBeforeUnmount(() => {
  if (unsubscribe) unsubscribe()
})
</script>

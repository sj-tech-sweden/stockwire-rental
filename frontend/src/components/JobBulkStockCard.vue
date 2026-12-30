<template>
  <q-card v-if="lines.length" class="ec-card">
    <q-card-section class="row items-center justify-between q-col-gutter-sm">
      <div class="col">
        <div class="text-h6">{{ t('bulkStock.jobCardTitle') }}</div>
        <div class="text-caption text-grey-7">{{ t('bulkStock.jobCardHint') }}</div>
      </div>
      <div class="col-auto">
        <q-btn
          v-if="canEdit && consumablesOut.length"
          color="primary"
          unelevated
          icon="assignment_return"
          :label="t('bulkStock.returnConsumables')"
          @click="openReturn"
        />
      </div>
    </q-card-section>
    <q-card-section class="q-pt-none">
      <q-list bordered separator dense class="rounded-borders">
        <q-item v-for="line in lines" :key="line.product_id">
          <q-item-section>
            <q-item-label>{{ line.product_name }}</q-item-label>
            <q-item-label caption>{{ line.sku }}<span v-if="line.consumable"> · {{ t('inventory.productTypeConsumable') }}</span></q-item-label>
            <q-item-label v-if="line.owners?.length" caption>{{ ownersText(t, line.owners) }}</q-item-label>
          </q-item-section>
          <q-item-section side>
            <div class="row q-gutter-xs">
              <EcStatusChip v-if="line.out_quantity" :label="t('bulkStock.stillOut', { count: line.out_quantity })" tone="info" />
              <EcStatusChip v-if="line.consumed_quantity" :label="t('bulkStock.used', { count: line.consumed_quantity })" />
              <EcStatusChip v-if="!line.out_quantity && !line.consumed_quantity" :label="t('bulkStock.allBack')" tone="success" />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
    </q-card-section>

    <EcDialog v-model="returnOpen" :title="t('bulkStock.returnConsumables')" :subtitle="t('bulkStock.returnConsumablesHint')" size="sm">
      <div class="q-gutter-md">
        <div v-for="row in returnRows" :key="`${row.product_id}:${row.owner_crew_id}`" class="row q-col-gutter-sm items-start">
          <div class="col-12 text-subtitle2">{{ row.product_name }}<span v-if="row.owner_crew_id !== null"> · {{ row.owner_name || t('inventory.noOwner') }}</span> · {{ t('bulkStock.stillOut', { count: row.out_quantity }) }}</div>
          <div class="col-5">
            <CalcInput live integer
              v-model="row.returned_quantity"
              :min="0"
              :max="row.out_quantity"
              outlined
              dense
              :label="t('bulkStock.returnedQuantity')"
              :hint="t('bulkStock.usedPreview', { count: usedFor(row) })"
            />
          </div>
          <div class="col-7">
            <q-select
              v-model="row.zone_id"
              :options="zoneOptions"
              :label="t('bulkStock.putBackIn')"
              :hint="row.owner_crew_id === null ? undefined : t('bulkStock.putBackInHint')"
              :clearable="row.owner_crew_id !== null"
              outlined
              dense
              emit-value
              map-options
              :disable="!Number(row.returned_quantity)"
            />
          </div>
        </div>
      </div>
      <template #actions>
        <q-btn flat :label="t('common.cancel')" @click="returnOpen = false" />
        <q-btn unelevated color="primary" :label="t('bulkStock.bookReturn')" :loading="saving" :disable="!canSave" @click="saveReturn" />
      </template>
    </EcDialog>
  </q-card>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { subscribeRealtime } from '../services/realtime/client'
import { translateScanError } from '../utils/scan-messages'
import { ownersText, ownerValue } from '../utils/bulk-stock'

const props = defineProps({
  jobId: { type: Number, required: true },
})

const { t } = useI18n()
const $q = useQuasar()
const store = useInventoryStore()
const auth = useAuthStore()

const lines = ref([])
const returnOpen = ref(false)
const returnRows = ref([])
const saving = ref(false)
let unsubscribe = null

const canEdit = computed(() => !auth.isViewer)
const consumablesOut = computed(() => lines.value.filter(line => line.consumable && line.out_quantity > 0))
const zoneOptions = computed(() => (store.zones || []).map(zone => ({
  label: zone.code ? `${zone.name} (${zone.code})` : zone.name,
  value: zone.id,
})))

async function load() {
  try {
    lines.value = await store.fetchJobBulkStock(props.jobId)
  } catch {
    // Kept as it was; the next event or visit loads it again.
  }
}

function openReturn() {
  // One row for each owner when several owners' units are out: each one's leftovers are theirs.
  returnRows.value = consumablesOut.value.flatMap(line => {
    const row = {
      product_id: line.product_id,
      product_name: line.product_name,
      owner_crew_id: null,
      out_quantity: line.out_quantity,
      returned_quantity: 0,
      zone_id: line.last_zone_id,
    }
    if (!(line.owners?.length > 1)) return [row]
    return line.owners.map(owner => ({
      ...row,
      owner_crew_id: ownerValue(owner),
      owner_name: owner.owner_name,
      out_quantity: owner.quantity,
      // The server knows where each owner's units were taken from.
      zone_id: null,
    }))
  })
  returnOpen.value = true
}

function validRow(row) {
  const returned = Number(row.returned_quantity)
  if (!Number.isInteger(returned) || returned < 0 || returned > row.out_quantity) return false
  // Units of several owners can go back where each one's were taken from.
  return returned === 0 || !!row.zone_id || row.owner_crew_id !== null
}

function usedFor(row) {
  return Math.max(row.out_quantity - (Number(row.returned_quantity) || 0), 0)
}

const canSave = computed(() => returnRows.value.length > 0 && returnRows.value.every(validRow))

async function saveReturn() {
  if (!canSave.value) return
  saving.value = true
  try {
    const result = await store.returnJobConsumables(
      props.jobId,
      returnRows.value.map(row => ({
        product_id: row.product_id,
        returned_quantity: Number(row.returned_quantity) || 0,
        zone_id: Number(row.returned_quantity) ? row.zone_id : null,
        ...(row.owner_crew_id === null ? {} : { owner_crew_id: row.owner_crew_id }),
      })),
    )
    returnOpen.value = false
    $q.notify({
      type: result?.queued ? 'info' : 'positive',
      message: result?.queued ? t('warehouse.packing.savedOffline') : t('bulkStock.returnBooked'),
    })
    await load()
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('common.saveFailed')) })
  } finally {
    saving.value = false
  }
}

function onRealtime(event) {
  const payload = event.payload || {}
  if (event.topic === 'jobs.updated' && Number(payload.id) === props.jobId) void load()
  else if (event.topic === 'inventory.updated' && payload.entity === 'stock_level') void load()
}

watch(() => props.jobId, () => { void load() })

onMounted(() => {
  void load()
  if (!store.zones?.length) void store.fetchZones().catch(() => {})
  unsubscribe = subscribeRealtime(onRealtime)
})

onBeforeUnmount(() => {
  if (unsubscribe) unsubscribe()
})
</script>

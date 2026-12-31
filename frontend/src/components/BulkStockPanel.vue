<template>
  <div class="bulk-stock-panel">
    <div class="row q-col-gutter-sm items-center q-mb-sm">
      <div class="col-auto">
        <EcStatusChip :label="t('bulkStock.onHandTotal', { count: stock?.on_hand ?? 0 })" tone="success" />
      </div>
      <div class="col-auto">
        <EcStatusChip :label="t('bulkStock.outTotal', { count: stock?.out ?? 0 })" tone="info" />
      </div>
      <div v-if="stock?.packed" class="col-auto">
        <EcStatusChip :label="t('bulkStock.packedTotal', { count: stock.packed })" tone="info" />
      </div>
      <div v-if="stock?.consumable" class="col-auto">
        <EcStatusChip :label="t('inventory.productTypeConsumable')" />
      </div>
      <q-space />
      <div v-if="canEdit" class="col-auto row q-gutter-xs">
        <q-btn dense flat color="primary" icon="add_box" :label="t('bulkStock.receive')" @click="openAction('receive')" />
        <q-btn dense flat color="primary" icon="fact_check" :label="t('bulkStock.count')" @click="openAction('count')" />
        <q-btn dense flat color="primary" icon="swap_horiz" :label="t('bulkStock.move')" :disable="!stock?.levels?.length" @click="openAction('move')" />
        <q-btn dense flat color="primary" icon="switch_account" :label="t('bulkStock.changeOwner')" :disable="!stock?.levels?.length" @click="openAction('change-owner')" />
      </div>
    </div>

    <q-list bordered separator dense class="rounded-borders q-mb-sm">
      <q-item-label header>{{ t('bulkStock.onShelves') }}</q-item-label>
      <q-item v-for="level in stock?.levels || []" :key="level.zone_id">
        <q-item-section>
          <q-item-label>{{ placeOf(level) }}</q-item-label>
          <q-item-label v-if="level.owner" caption>{{ level.owner.owner_name || t('inventory.noOwner') }}</q-item-label>
        </q-item-section>
        <q-item-section side>{{ level.on_hand }}</q-item-section>
      </q-item>
      <q-item v-if="!stock?.levels?.length">
        <q-item-section class="text-grey-7">{{ t('bulkStock.noneOnShelves') }}</q-item-section>
      </q-item>
    </q-list>

    <q-list v-if="stock?.out_on_jobs?.length" bordered separator dense class="rounded-borders">
      <q-item-label header>{{ t('bulkStock.outOnJobs') }}</q-item-label>
      <q-item v-for="row in stock.out_on_jobs" :key="row.job_id" clickable :to="`/jobs/${row.job_id}`">
        <q-item-section>
          <q-item-label>{{ row.job_code }}</q-item-label>
          <q-item-label v-if="row.owners?.length" caption>{{ ownersText(t, row.owners) }}</q-item-label>
        </q-item-section>
        <q-item-section side>{{ row.quantity }}</q-item-section>
      </q-item>
    </q-list>

    <EcDialog v-model="actionOpen" :title="actionTitle" size="sm">
      <div class="q-gutter-md">
        <q-select
          v-if="takesFromShelf"
          v-model="form.from_zone_id"
          :options="levelOptions"
          :label="action === 'move' ? t('bulkStock.takeFrom') : t('inventory.location')"
          outlined
          dense
          emit-value
          map-options
        />
        <SearchSelect v-if="action !== 'change-owner'" v-model="form.zone_id" :options="zoneOptions" :label="action === 'move' ? t('bulkStock.moveTo') : t('inventory.location')" />
        <div v-if="otherOwner" class="text-caption text-negative">{{ otherOwner }}</div>
        <div v-if="ownerHere" class="text-caption text-grey-7">
          {{ t('bulkStock.belongsTo', { owner: ownerHere }) }}
          <template v-if="action === 'receive'">{{ t('bulkStock.othersElsewhere') }}</template>
        </div>
        <SearchSelect
          v-else-if="canChooseOwner"
          v-model="form.owner"
          :options="crewOptions"
          :label="t('inventory.owner')"
          clearable
          :hint="t('bulkStock.ownerFollowsProduct')"
        />
        <SearchSelect v-if="action === 'change-owner'" v-model="form.owner" :options="newOwnerOptions" :label="t('bulkStock.newOwner')" />
        <CalcInput v-else live integer
          v-model="form.quantity"
          :min="action === 'count' ? 0 : 1"
          outlined
          dense
          :label="action === 'count' ? t('bulkStock.countedQuantity') : t('bulkStock.quantity')"
          :hint="action === 'count' ? t('bulkStock.countHint', { count: currentInZone }) : ''"
        />
      </div>
      <template #actions>
        <q-btn flat :label="t('common.cancel')" @click="actionOpen = false" />
        <q-btn unelevated color="primary" :label="t('common.save')" :loading="saving" :disable="!canSave" @click="save" />
      </template>
    </EcDialog>
  </div>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { subscribeRealtime } from '../services/realtime/client'
import { translateScanError } from '../utils/scan-messages'
import { zonePaths, zoneSelectOptions } from '../utils/inventory-helpers'
import SearchSelect from './SearchSelect.vue'
import { useCrewStore } from '../stores/crew'
import { ownersText, ownerValue, PRODUCT_OWNER } from '../utils/bulk-stock'

const props = defineProps({
  productId: { type: Number, required: true },
})

const { t } = useI18n()
const $q = useQuasar()
const store = useInventoryStore()
const auth = useAuthStore()
const crew = useCrewStore()

const stock = ref(null)
const action = ref('receive')
const actionOpen = ref(false)
const saving = ref(false)
const form = reactive({ zone_id: null, from_zone_id: null, quantity: null, owner: null })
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
  'change-owner': t('bulkStock.changeOwnerTitle'),
})[action.value])

const paths = computed(() => zonePaths(store.zones))
const placeOf = level => paths.value.get(level.zone_id) || level.zone_name || level.zone_code
const levelOptions = computed(() => (stock.value?.levels || []).map(level => ({
  label: `${placeOf(level)} (${level.on_hand})`,
  value: level.zone_id,
})))
const zoneOptions = computed(() => zoneSelectOptions(store.zones))
const takesFromShelf = computed(() => action.value === 'move' || action.value === 'change-owner')
// The units in one location have one owner. Units for an empty one can be anybody's.
const levelHere = computed(() => {
  const zoneId = takesFromShelf.value ? form.from_zone_id : form.zone_id
  return (stock.value?.levels || []).find(level => level.zone_id === zoneId) || null
})
const canChooseOwner = computed(() => (action.value === 'receive' || action.value === 'count') && !!form.zone_id && !levelHere.value)
const ownerHere = computed(() => {
  if (!levelHere.value || action.value === 'move') return ''
  const product = store.products.find(row => row.id === props.productId)
  return (levelHere.value.owner || { owner_name: product?.owner?.name }).owner_name || t('inventory.noOwner')
})
// Units can't be moved to a location with somebody else's. Said before saving, also for offline.
const otherOwner = computed(() => {
  const target = action.value === 'move' && (stock.value?.levels || []).find(level => level.zone_id === form.zone_id)
  if (!target || !levelHere.value || ownerValue(target.owner) === ownerValue(levelHere.value.owner)) return ''
  const product = store.products.find(row => row.id === props.productId)
  return t('bulkStock.errorZoneOtherOwner', { product: product?.name || '', zone: placeOf(target) })
})
const crewOptions = computed(() => (crew.members || []).map(member => ({
  label: member.name || `#${member.id}`,
  value: member.id,
  caption: member.company_name || '',
})))
const newOwnerOptions = computed(() => [{ label: t('bulkStock.productOwner'), value: PRODUCT_OWNER }, ...crewOptions.value])
const currentInZone = computed(() => levelHere.value?.on_hand ?? 0)
const canSave = computed(() => {
  const quantity = Number(form.quantity)
  if (action.value === 'change-owner') return !!form.from_zone_id && form.owner != null
  if (!form.zone_id || !Number.isFinite(quantity)) return false
  if (action.value === 'count') return quantity >= 0 && form.quantity !== null && form.quantity !== ''
  if (action.value === 'move') return quantity >= 1 && !!form.from_zone_id && form.from_zone_id !== form.zone_id && !otherOwner.value
  return quantity >= 1
})

function openAction(kind) {
  action.value = kind
  const levels = stock.value?.levels || []
  form.from_zone_id = takesFromShelf.value && levels.length ? levels[0].zone_id : null
  form.zone_id = kind === 'move' ? null : (levels[0]?.zone_id ?? null)
  form.quantity = null
  form.owner = null
  if (!crew.members?.length) void crew.fetchMembers().catch(() => {})
  actionOpen.value = true
}

async function save() {
  if (!canSave.value) return
  saving.value = true
  try {
    const quantity = Number(form.quantity)
    const owner = !canChooseOwner.value || form.owner == null ? {} : { owner_crew_id: form.owner }
    if (action.value === 'receive') {
      stock.value = await store.receiveBulkStock(props.productId, { zone_id: form.zone_id, quantity, ...owner })
    } else if (action.value === 'count') {
      stock.value = await store.countBulkStock(props.productId, { zone_id: form.zone_id, counted: quantity, ...owner })
    } else if (action.value === 'change-owner') {
      stock.value = await store.changeBulkStockOwner(props.productId, {
        zone_id: form.from_zone_id, owner_crew_id: form.owner,
      })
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
  // With the product, its owner can change, and so whose the units are.
  // A change of many products at once has no id.
  const { entity, id } = event.payload || {}
  const isThis = Number(id) === props.productId || (entity === 'product' && id == null)
  if (event.topic === 'inventory.updated' && ['stock_level', 'product'].includes(entity) && isThis) {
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

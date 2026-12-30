<template>
  <q-page class="q-pa-md">
    <div class="row items-center q-mb-md q-col-gutter-sm">
      <div class="col-auto">
        <q-btn flat round dense icon="arrow_back" to="/transfers" :title="t('transfers.back')" />
      </div>
      <div v-if="transfer" class="col">
        <div class="text-h6">{{ transfer.code }} · {{ transfer.from_site_name }} → {{ transfer.to_site_name }}</div>
        <div v-if="transfer.notes" class="text-caption text-grey-7">{{ transfer.notes }}</div>
      </div>
      <div v-if="transfer" class="col-auto">
        <EcStatusChip :label="t(`transfers.status.${transfer.status}`)" :tone="statusTone(transfer.status)" data-test="transfer-status" />
      </div>
    </div>

    <EcBanner v-if="error" data-test="transfer-error" tone="danger" :text="error" class="q-mb-md" />
    <div v-if="!transfer && loading" class="row justify-center q-pa-lg"><q-spinner color="primary" size="32px" /></div>
    <EcBanner v-else-if="!transfer" tone="info" :text="t('transfers.notFound')" />

    <template v-if="transfer">
      <EcBanner v-if="transfer._offline_queued" tone="warning" class="q-mb-md">
        {{ t('transfers.queuedNote') }}
        <span v-if="transfer._pending?.length"> · {{ transfer._pending.map(p => `${t(`transfers.pending.${p.action}`)} ${p.code}`).join(', ') }}</span>
      </EcBanner>

      <div v-if="canHandle && canChange && isSaved" class="row q-gutter-sm q-mb-md">
        <q-btn outline color="primary" icon="edit" :label="t('transfers.edit')" data-test="transfer-edit" @click="editOpen = true" />
        <q-btn
          color="primary"
          unelevated
          icon="local_shipping"
          :label="t('transfers.ship')"
          :disable="!hasPacked"
          :loading="busy === 'ship'"
          data-test="transfer-ship"
          @click="run('ship', () => store.ship(transfer.id), t('transfers.shipped'))"
        />
        <q-btn
          v-if="canManage"
          flat
          color="negative"
          icon="cancel"
          :label="t('transfers.cancel')"
          data-test="transfer-cancel"
          @click="cancelOpen = true"
        />
      </div>

      <div v-if="canManage && inTransit" class="row q-gutter-sm q-mb-md">
        <q-btn
          v-if="nothingArrived"
          outline
          color="negative"
          icon="undo"
          :label="t('transfers.callBack')"
          data-test="transfer-call-back"
          @click="cancelOpen = true"
        />
        <q-btn
          v-else
          outline
          color="negative"
          icon="playlist_add_check"
          :label="t('transfers.closeShort')"
          data-test="transfer-close-short"
          @click="closeShortOpen = true"
        />
      </div>

      <!-- Scan a device: pack it while the transfer is open, receive it once it is on its way. -->
      <q-card v-if="canHandle && isSaved && (canChange || inTransit)" flat bordered class="q-pa-md q-mb-md">
        <div class="text-subtitle2 q-mb-xs">{{ inTransit ? t('transfers.receiveDevices') : t('transfers.packDevices') }}</div>
        <div class="row q-col-gutter-sm items-end">
          <div v-if="inTransit" class="col-12 col-sm-5">
            <q-select
              v-model="zoneId"
              :options="zoneOptions"
              :label="t('transfers.zone')"
              :hint="t('transfers.receiveZoneHint')"
              outlined
              dense
              emit-value
              map-options
              data-test="transfer-zone"
            />
          </div>
          <div class="col">
            <q-input
              v-model="scanCode"
              :label="t('transfers.scanDevice')"
              outlined
              dense
              :disable="!!busy"
              data-test="transfer-scan-input"
              @keyup.enter="submitScan"
            >
              <template #append>
                <q-btn flat dense round icon="qr_code_scanner" :title="t('transfers.scan')" @click="scanOpen = true" />
              </template>
            </q-input>
          </div>
          <div class="col-auto">
            <q-btn color="primary" unelevated :label="inTransit ? t('transfers.receive') : t('transfers.pack')" :disable="!scanCode.trim()" :loading="busy === 'scan'" data-test="transfer-scan-submit" @click="submitScan" />
          </div>
        </div>
        <TransferDevicePicker
          class="q-mt-md"
          :transfer="transfer"
          :receiving="inTransit"
          :disabled="!!busy"
          @pick="pickDevice"
        />
        <div v-if="lastScan" class="text-caption q-mt-xs" :class="lastScan.ok ? 'text-positive' : 'text-negative'" data-test="transfer-last-scan">{{ lastScan.text }}</div>
      </q-card>

      <q-markup-table flat bordered class="q-mb-md">
        <thead>
          <tr>
            <th class="text-left">{{ t('transfers.product') }}</th>
            <th class="text-right">{{ t('transfers.requested') }}</th>
            <th class="text-right">{{ t('transfers.packed') }}</th>
            <th class="text-right">{{ t('transfers.receivedColumn') }}</th>
            <th v-if="anyLost" class="text-right">{{ t('transfers.lostColumn') }}</th>
            <th v-if="canHandle" class="text-left">{{ t('transfers.bulkAction') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="line in transfer.lines" :key="line.product_id" data-test="transfer-line">
            <td>{{ line.sku }} · {{ line.product_name }}</td>
            <td class="text-right">{{ line.quantity }}</td>
            <td class="text-right">{{ line.packed_quantity }}</td>
            <td class="text-right">{{ line.received_quantity }}</td>
            <td v-if="anyLost" class="text-right">{{ line.lost_quantity || 0 }}</td>
            <td v-if="canHandle">
              <div v-if="isBulk(line.product_id) && (canChange || inTransit) && isSaved" class="row items-center q-gutter-xs no-wrap">
                <CalcInput live integer
                  v-model="bulkQuantity[line.product_id]"
                  dense
                  outlined
                  :min="1"
                  style="width: 90px"
                  :label="t('transfers.quantity')"
                  data-test="transfer-bulk-quantity"
                />
                <q-select
                  v-if="canChange"
                  v-model="bulkZone[line.product_id]"
                  :options="zoneOptions"
                  dense
                  outlined
                  emit-value
                  map-options
                  style="min-width: 150px"
                  :label="t('transfers.zone')"
                  data-test="transfer-bulk-zone"
                />
                <StockOwnerSelect v-model="bulkOwner[line.product_id]" :owners="ownersFor(line)" style="min-width: 150px" />
                <q-btn
                  dense
                  color="primary"
                  unelevated
                  :label="inTransit ? t('transfers.receive') : t('transfers.pack')"
                  :loading="busy === `bulk-${line.product_id}`"
                  data-test="transfer-bulk-submit"
                  @click="submitBulk(line)"
                />
              </div>
            </td>
          </tr>
        </tbody>
      </q-markup-table>

      <div v-if="transfer.items.length" class="q-mb-md">
        <div class="text-subtitle2 q-mb-xs">{{ t('transfers.items') }}</div>
        <q-list bordered separator class="rounded-borders">
          <q-item v-for="item in transfer.items" :key="item.id" dense data-test="transfer-item">
            <q-item-section>
              {{ item.asset_tag || t('transfers.units', { count: item.quantity }) }}
              <q-item-label caption>{{ productLabel(item.product_id) }}<span v-if="item.owner_name"> · {{ item.owner_name }}</span></q-item-label>
            </q-item-section>
            <q-item-section side>
              <EcStatusChip :label="itemLabel(item)" :tone="itemTone(item)" />
            </q-item-section>
          </q-item>
        </q-list>
      </div>
    </template>

    <TransferDialog v-model="editOpen" :transfer="transfer" />
    <FieldScanDialog v-model="scanOpen" :field-label="t('transfers.scanDevice')" @captured="onCaptured" />

    <EcDialog v-model="cancelOpen" :title="inTransit ? t('transfers.callBack') : t('transfers.cancel')" size="sm">
      <div class="q-mt-sm">{{ inTransit ? t('transfers.callBackConfirm') : t('transfers.cancelConfirm') }}</div>
      <template #actions>
        <q-btn flat :label="t('app.actions.close')" @click="cancelOpen = false" />
        <q-btn color="negative" unelevated :label="inTransit ? t('transfers.callBack') : t('transfers.cancel')" data-test="transfer-cancel-confirm" @click="confirmCancel" />
      </template>
    </EcDialog>

    <EcDialog v-model="closeShortOpen" :title="t('transfers.closeShort')" size="sm">
      <div class="q-mt-sm">{{ t('transfers.closeShortConfirm') }}</div>
      <template #actions>
        <q-btn flat :label="t('app.actions.close')" @click="closeShortOpen = false" />
        <q-btn color="negative" unelevated :label="t('transfers.closeShort')" data-test="transfer-close-short-confirm" @click="confirmCloseShort" />
      </template>
    </EcDialog>
  </q-page>
</template>

<script setup>
import CalcInput from '../components/CalcInput.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useRoute } from 'vue-router'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import FieldScanDialog from '../components/FieldScanDialog.vue'
import StockOwnerSelect from '../components/StockOwnerSelect.vue'
import TransferDevicePicker from '../components/TransferDevicePicker.vue'
import TransferDialog from '../components/TransferDialog.vue'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { useTransfersStore } from '../stores/transfers'
import { translateScanError } from '../utils/scan-messages'
import { ownersInLevels } from '../utils/bulk-stock'
import { ownersOnTheWay, statusTone, zonesAtSite } from '../utils/transfers'

const { t } = useI18n()
const $q = useQuasar()
const route = useRoute()
const authStore = useAuthStore()
const inventory = useInventoryStore()
const sitesStore = useSitesStore()
const store = useTransfersStore()

const loading = ref(false)
const error = ref('')
const busy = ref('')
const scanCode = ref('')
const scanOpen = ref(false)
const editOpen = ref(false)
const cancelOpen = ref(false)
const closeShortOpen = ref(false)
const zoneId = ref(null)
const lastScan = ref(null)
const bulkQuantity = ref({})
const bulkZone = ref({})
const bulkOwner = ref({})
const levels = ref({}) // where each counted product is, by product

const transfer = computed(() => store.byId(route.params.id))
const canHandle = computed(() => authStore.canScan)
const canManage = computed(() => authStore.canEdit)
const canChange = computed(() => ['draft', 'packing'].includes(transfer.value?.status))
// A transfer made offline has a temporary id until it is synced; no step can be taken on it before that.
const isSaved = computed(() => transfer.value?.id > 0)
const inTransit = computed(() => transfer.value?.status === 'in_transit')
// A shipment can be called back while none of it has arrived; after that it is closed short.
const nothingArrived = computed(() => (transfer.value?.lines || []).every(line => !line.received_quantity && !line.lost_quantity))
const anyLost = computed(() => (transfer.value?.lines || []).some(line => line.lost_quantity > 0))
const itemTone = item => (item.lost_quantity > 0 ? 'danger' : item.received_quantity >= item.quantity ? 'success' : 'neutral')
const itemLabel = item => (item.lost_quantity > 0 ? t('transfers.itemLost') : item.received_quantity >= item.quantity ? t('transfers.status.received') : t('transfers.status.in_transit'))
const hasPacked = computed(() => (transfer.value?.items?.length || 0) > 0 || (transfer.value?.lines || []).some(line => line.packed_quantity > 0))

// Packing takes from a location at the sending site, receiving puts into one at the receiving site.
const zoneOptions = computed(() => {
  if (!transfer.value) return []
  const siteId = inTransit.value ? transfer.value.to_site_id : transfer.value.from_site_id
  return zonesAtSite(inventory.zones, siteId, sitesStore.defaultSite?.id ?? null)
    .map(zone => ({ label: `${zone.code} · ${zone.name}`, value: zone.id }))
})

const productById = id => (inventory.products || []).find(product => product.id === id)
const isBulk = id => productById(id)?.tracking_mode === 'bulk'
// Whose units can be packed from the chosen location, or are still on their way.
function ownersFor(line) {
  if (inTransit.value) return ownersOnTheWay(transfer.value, line.product_id)
  const zone = bulkZone.value[line.product_id]
  return zone ? ownersInLevels(levels.value[line.product_id], zone) : []
}

// Also for the products added when the transfer is edited.
watch(() => (transfer.value?.lines || []).map(line => line.product_id).join(), () => { void loadLevels() }, { immediate: true })

async function loadLevels() {
  if (!canChange.value) return
  const bulk = (transfer.value?.lines || []).filter(line => isBulk(line.product_id))
  const stocks = await Promise.all(bulk.map(line => inventory.fetchProductStock(line.product_id).catch(() => null)))
  levels.value = Object.fromEntries(bulk.map((line, index) => [line.product_id, stocks[index]?.levels || []]))
}

const productLabel = (id) => {
  const line = transfer.value?.lines?.find(item => item.product_id === id)
  return line ? `${line.sku} · ${line.product_name}` : ''
}

function fail(err) {
  error.value = translateScanError(t, err, err?.response?.data?.detail || t('common.errorOccurred'))
  $q.notify({ type: 'negative', message: error.value })
  return error.value
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    if (!inventory.zones?.length || !inventory.products?.length) await inventory.fetchAll().catch(() => {})
    if (!sitesStore.sites.length) await sitesStore.fetchAll().catch(() => {})
    await store.fetchOne(route.params.id)
  } catch (err) {
    if (!store.byId(route.params.id)) error.value = translateScanError(t, err, '')
  } finally {
    loading.value = false
  }
}

async function run(key, action, successText) {
  error.value = ''
  busy.value = key
  try {
    await action()
    if (successText) $q.notify({ type: 'positive', message: successText })
    return true
  } catch (err) {
    fail(err)
    return false
  } finally {
    busy.value = ''
  }
}

// Tap a device in the list: the same as scanning its code.
async function pickDevice(row) {
  const receiving = inTransit.value
  if (receiving && !zoneId.value) {
    lastScan.value = { ok: false, text: t('transfers.errors.transferZoneWrongSite') }
    return
  }
  const ok = await run('scan', () => (receiving
    ? store.receive(transfer.value.id, { device_id: row.id, zone_id: zoneId.value })
    : store.pack(transfer.value.id, { device_id: row.id })), '')
  lastScan.value = { ok, text: ok ? t(receiving ? 'transfers.receivedDevice' : 'transfers.packedDevice', { code: row.code }) : error.value }
}

async function submitScan() {
  const code = scanCode.value.trim()
  if (!code) return
  const receiving = inTransit.value
  if (receiving && !zoneId.value) {
    lastScan.value = { ok: false, text: t('transfers.errors.transferZoneWrongSite') }
    return
  }
  const ok = await run('scan', () => (receiving
    ? store.receive(transfer.value.id, { code, zone_id: zoneId.value })
    : store.pack(transfer.value.id, { code })), '')
  lastScan.value = { ok, text: ok ? t(receiving ? 'transfers.receivedDevice' : 'transfers.packedDevice', { code }) : error.value }
  if (ok) scanCode.value = ''
}

function onCaptured(value) {
  scanCode.value = String(value || '')
  void submitScan()
}

async function submitBulk(line) {
  const quantity = Number(bulkQuantity.value[line.product_id])
  if (!(quantity >= 1)) {
    error.value = t('transfers.errors.transferQuantityInvalid')
    return
  }
  const zone = inTransit.value ? zoneId.value : bulkZone.value[line.product_id]
  if (!zone) {
    error.value = t('transfers.errors.transferZoneWrongSite')
    return
  }
  const owners = ownersFor(line)
  const owner = owners.length > 1 ? bulkOwner.value[line.product_id] : null
  if (owners.length > 1 && owner == null && !(inTransit.value && quantity === owners.reduce((sum, row) => sum + row.quantity, 0))) {
    error.value = t('bulkStock.errorOwnerRequired', { product: line.product_name })
    return
  }
  const body = { product_id: line.product_id, quantity, zone_id: zone, ...(owner == null ? {} : { owner_crew_id: owner }) }
  const ok = await run(`bulk-${line.product_id}`, () => (inTransit.value
    ? store.receive(transfer.value.id, body)
    : store.pack(transfer.value.id, body)), '')
  // Stock can have changed since, and with it who has some there.
  void loadLevels()
  if (ok) {
    bulkQuantity.value = { ...bulkQuantity.value, [line.product_id]: null }
    bulkOwner.value = { ...bulkOwner.value, [line.product_id]: null }
  }
}

async function confirmCloseShort() {
  closeShortOpen.value = false
  await run('close-short', () => store.closeShort(transfer.value.id), t('transfers.closedShort'))
}

async function confirmCancel() {
  cancelOpen.value = false
  await run('cancel', () => store.cancel(transfer.value.id), t('transfers.cancelled'))
}

onMounted(load)
</script>

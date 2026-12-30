<template>
  <q-page class="q-pa-md ec-page">
    <div class="row items-center q-mb-md q-col-gutter-sm">
      <div class="col-auto">
        <q-btn flat round icon="arrow_back" :aria-label="t('stocktake.back')" to="/stocktake" />
      </div>
      <div class="col">
        <div class="text-h6">{{ view?.name || t('app.nav.stocktake') }}</div>
        <div v-if="view" class="text-caption text-grey-7">
          {{ t(`stocktake.status.${view.status}`) }}
          <span v-if="view.scope_zone_name"> · {{ view.scope_zone_name }}</span>
          <span v-if="view.scope_product_ids?.length"> · {{ t('stocktake.productCount', { count: view.scope_product_ids.length }, view.scope_product_ids.length) }}</span>
        </div>
      </div>
      <div class="col-auto">
        <q-btn flat round icon="refresh" :aria-label="t('stocktake.refresh')" :loading="loading" @click="load" />
      </div>
    </div>

    <q-inner-loading :showing="loading && !view" />

    <!-- Counting -->
    <template v-if="view?.status === 'open'">
      <q-card class="ec-card q-pa-md q-mb-md">
        <div class="row q-col-gutter-sm items-center">
          <div class="col-12 col-sm-5">
            <SearchSelect v-model="zoneId" :options="zoneOptions" :label="t('stocktake.countingIn')" />
          </div>
          <div class="col">
            <q-input
              ref="scanInput"
              v-model="typed"
              outlined dense clearable
              :disable="!canCount || !zoneId"
              :label="t('stocktake.scanLabel')"
              :placeholder="t('stocktake.scanPlaceholder')"
              @keyup.enter="submitTyped"
            />
          </div>
          <div class="col-auto">
            <q-btn unelevated color="primary" icon="qr_code_scanner" :label="t('app.nav.scan')" :disable="!canCount || !zoneId" data-test="scan-button" @click="captureOpen = true" />
          </div>
        </div>
        <div v-if="zoneId && subZonesAvailable" class="q-mt-sm">
          <q-toggle v-model="includeSub" dense :label="t('stocktake.includeSubZones', { count: activeIds.length - 1 }, activeIds.length - 1)" data-test="include-sub" />
        </div>
        <div class="row items-center q-mt-sm q-gutter-sm">
          <EcStatusChip :label="t('stocktake.devicesCounted', { counted: countedExpected, expected: expectedTotal })" tone="info" />
          <EcStatusChip v-if="pendingCodes.length" :label="t('stocktake.queuedCodes', { count: pendingCodes.length }, pendingCodes.length)" tone="warning" />
        </div>
      </q-card>

      <EcBanner v-if="!zoneId" tone="info" :text="t('stocktake.pickZoneFirst')" class="q-mb-md" />

      <template v-else>
        <q-card class="ec-card q-mb-md">
          <q-card-section class="q-pb-none text-subtitle2">{{ t('stocktake.devicesHere') }}</q-card-section>
          <q-list v-if="zoneDevices.length" dense separator>
            <q-item v-for="device in zoneDevices" :key="device.device_id">
              <q-item-section avatar>
                <q-icon :name="device.counted ? 'check_circle' : 'radio_button_unchecked'" :color="device.counted ? 'positive' : 'grey-5'" />
              </q-item-section>
              <q-item-section>
                <q-item-label>{{ device.product_name }} · {{ device.label }}</q-item-label>
                <q-item-label caption>
                  <span v-if="activeIds.length > 1 && device.expectedHere && !device.countedElsewhere">{{ zoneName(device.zone_id) }} · </span>
                  <span v-if="device.countedElsewhere">{{ t('stocktake.countedIn', { zone: zoneName(device.countedZoneId) }) }}</span>
                  <span v-else-if="!device.expectedHere && device.case_label">{{ t('stocktake.packedInCase', { case: device.case_label }) }}</span>
                  <span v-else-if="!device.expectedHere">{{ t('stocktake.notExpectedHere', { zone: device.zone_name || '-' }) }}</span>
                  <span v-if="device.is_case"> · {{ t('stocktake.caseCountsContents') }}</span>
                </q-item-label>
              </q-item-section>
              <q-item-section v-if="canCount" side>
                <q-btn
                  v-if="device.counted"
                  flat dense no-caps color="grey-8" icon="undo" :label="t('stocktake.uncount')"
                  @click="uncount(device)"
                />
                <q-btn
                  v-else
                  flat dense no-caps color="primary" icon="done" :label="t('stocktake.markSeen')"
                  @click="countDevice(device)"
                />
              </q-item-section>
            </q-item>
          </q-list>
          <q-card-section v-else class="text-caption text-grey-7">{{ t('stocktake.noDevicesHere') }}</q-card-section>
        </q-card>

        <q-card class="ec-card q-mb-md">
          <q-card-section class="q-pb-none row items-center q-col-gutter-sm">
            <div class="col-12 col-sm text-subtitle2">{{ t('stocktake.quantitiesHere') }}</div>
            <div v-if="canCount" class="col-12 col-sm-auto">
              <q-btn flat dense no-caps color="primary" icon="add_circle_outline" :label="t('stocktake.addHere')" data-test="add-here" @click="addOpen = true" />
            </div>
          </q-card-section>
          <q-list v-if="zoneQuantities.length" dense separator>
            <q-item v-for="row in zoneQuantities" :key="row.key">
              <q-item-section>
                <q-item-label>{{ row.product_name }}<span v-if="row.owner !== null" class="text-grey-7"> · {{ row.owner_name || t('inventory.noOwner') }}</span></q-item-label>
                <q-item-label caption>
                  <span v-if="activeIds.length > 1">{{ zoneName(row.zone_id) }} · </span>{{ t('stocktake.systemHas', { count: row.on_hand }) }}
                  <span v-if="row.counted !== null"> · {{ t('stocktake.countedQuantity', { count: row.counted }) }}</span>
                  <span v-if="row.queued"> · {{ t('stocktake.queued') }}</span>
                </q-item-label>
              </q-item-section>
              <q-item-section side style="width: 110px">
                <CalcInput live integer
                  :placeholder="t('stocktake.countPlaceholder')"
                  :model-value="drafts[row.key] ?? row.counted" :min="0" dense outlined
                  :disable="!canCount"
                  :aria-label="t('stocktake.counted')"
                  @update:model-value="value => (drafts[row.key] = value)"
                  @commit="saveQuantity(row)"
                />
              </q-item-section>
            </q-item>
          </q-list>
          <q-card-section v-else class="text-caption text-grey-7">{{ t('stocktake.noQuantitiesHere') }}</q-card-section>
        </q-card>
      </template>

      <div v-if="canCount" class="row q-gutter-sm justify-end">
        <q-btn v-if="canApprove" flat no-caps color="negative" :label="t('stocktake.cancelCount')" @click="confirmCancel" />
        <q-btn unelevated no-caps color="primary" icon="rule" :label="t('stocktake.finishCounting')" :loading="busy" @click="submit" />
      </div>
    </template>

    <!-- Review and result -->
    <template v-else-if="view">
      <EcBanner v-if="view.status === 'review'" tone="warning" :text="t('stocktake.reviewHint')" class="q-mb-md" />
      <EcBanner
        v-if="view.status === 'applied'"
        tone="success"
        :text="t('stocktake.appliedSummary', { applied: outcomeCount('applied'), skipped: outcomeCount('skipped') })"
        class="q-mb-md"
      />

      <EcEmptyState v-if="!reviewGroups.length" icon="task_alt" :title="t('stocktake.noDifferences')" />

      <q-card v-for="group in reviewGroups" :key="group.variance" class="ec-card q-mb-md">
        <q-card-section class="q-pb-none">
          <div class="text-subtitle2">{{ t(`stocktake.variance.${group.variance}`) }} ({{ group.lines.length }})</div>
          <div v-if="view.status === 'review'" class="text-caption text-grey-7">{{ t(`stocktake.varianceHint.${group.variance}`) }}</div>
        </q-card-section>
        <q-list dense separator>
          <q-item v-for="line in group.lines" :key="line.id">
            <q-item-section v-if="view.status === 'review' && line.actionable" side>
              <q-checkbox :model-value="line.accepted" :disable="!canApprove" @update:model-value="value => toggle(line, value)" />
            </q-item-section>
            <q-item-section>
              <q-item-label>{{ line.product_name }}<span v-if="line.device_label"> · {{ line.device_label }}</span></q-item-label>
              <q-item-label caption>{{ lineDetail(line) }}</q-item-label>
            </q-item-section>
            <q-item-section v-if="line.outcome" side>
              <EcStatusChip :label="t(`stocktake.outcome.${line.outcome}`)" :tone="line.outcome === 'applied' ? 'success' : 'neutral'" />
            </q-item-section>
          </q-item>
        </q-list>
      </q-card>

      <div v-if="view.status === 'review' && canCount" class="row q-gutter-sm justify-end">
        <q-btn v-if="canApprove" flat no-caps color="negative" :label="t('stocktake.cancelCount')" @click="confirmCancel" />
        <q-btn flat no-caps color="primary" icon="edit_note" :label="t('stocktake.reopen')" :loading="busy" @click="run('reopen')" />
        <q-btn v-if="canApprove" unelevated no-caps color="positive" icon="task_alt" :label="t('stocktake.apply')" :loading="busy" @click="confirmApply" />
      </div>
    </template>

    <StocktakeAddDialog
      v-model="addOpen"
      :zone-id="zoneId"
      :zone-label="zoneName(zoneId)"
      :products="addableProducts"
      :devices="inventory.devices || []"
      :zones="inventory.zones || []"
      :counted-here-ids="countedHereIds"
      @count-quantity="onAddQuantity"
      @count-devices="onAddDevices"
    />
    <FieldScanDialog v-model="captureOpen" :field-label="t('stocktake.scanLabel')" @captured="onCaptured" />
  </q-page>
</template>

<script setup>
import CalcInput from '../components/CalcInput.vue'
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useRoute } from 'vue-router'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import FieldScanDialog from '../components/FieldScanDialog.vue'
import StocktakeAddDialog from '../components/StocktakeAddDialog.vue'
import { flushQueue } from '../boot/orbit-sync'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { matchCode, useStocktakeStore } from '../stores/stocktake'
import { buildZonePath, formatMoney } from '../utils/inventory-helpers'
import { translateScanError } from '../utils/scan-messages'
import { activeZoneIds, countableProducts, countZoneForDevice, countZoneForProduct, hasSubZones } from '../utils/stocktake-zones'
import { confirm } from '../utils/confirm'
import SearchSelect from '../components/SearchSelect.vue'
import { ask } from '../utils/ask'
import { ownersInStock, ownerValue, withProductOwner } from '../utils/bulk-stock'
import { useStockOwnerPrompt } from '../composables/useStockOwnerPrompt'

const { t } = useI18n()
const $q = useQuasar()
const route = useRoute()
const authStore = useAuthStore()
const inventory = useInventoryStore()
const stocktake = useStocktakeStore()
const { askStockOwner } = useStockOwnerPrompt()

const id = computed(() => Number(route.params.id))
const view = computed(() => stocktake.views[id.value] || null)
const canCount = computed(() => authStore.canScan)
// Accepting differences changes stock for good, so that stays with managers.
const canApprove = computed(() => authStore.canEdit)
const loading = ref(false)
const busy = ref(false)
const typed = ref('')
const captureOpen = ref(false)
const scanInput = ref(null)
const zoneId = ref(null)
const addOpen = ref(false)
const INCLUDE_SUB_KEY = 'stocktakeIncludeSubZones'
const includeSub = ref(localStorage.getItem(INCLUDE_SUB_KEY) !== 'false')
const addedProducts = ref([])
const drafts = reactive({})

const VARIANCE_ORDER = ['missing', 'found', 'wrong_location', 'unexpected', 'quantity', 'out_on_job', 'in_transit', 'other_site', 'written_off', 'not_counted']

// The zones a person can count in: the count's zones, or every zone for a count of products.
const countZones = computed(() => {
  if (view.value?.zones?.length) return view.value.zones
  return inventory.zones || []
})

const zoneOptions = computed(() => {
  const all = inventory.zones?.length ? inventory.zones : countZones.value
  return countZones.value
    .map(zone => ({ value: zone.id, label: buildZonePath(zone.id, all) || zone.name }))
})

const activeIds = computed(() => activeZoneIds(countZones.value, zoneId.value, includeSub.value))
const subZonesAvailable = computed(() => hasSubZones(countZones.value, zoneId.value))
watch(includeSub, value => localStorage.setItem(INCLUDE_SUB_KEY, String(value)))

function zoneName(zid) {
  const zone = countZones.value.find(row => row.id === zid) || (inventory.zones || []).find(row => row.id === zid)
  return zone?.name || '-'
}

const deviceLines = computed(() => new Map(
  (view.value?.lines || []).filter(line => line.kind === 'device' && line.counted_at).map(line => [line.device_id, line]),
))

const expectedTotal = computed(() => view.value?.expected_devices?.length || 0)
const countedExpected = computed(() => (view.value?.expected_devices || []).filter(device => deviceLines.value.has(device.device_id)).length)

const zoneDevices = computed(() => {
  if (!view.value || !zoneId.value) return []
  const rows = new Map()
  for (const device of view.value.expected_devices || []) {
    if (!activeIds.value.includes(device.zone_id)) continue
    rows.set(device.device_id, { ...device, expectedHere: true })
  }
  for (const device of view.value.counted_devices || []) {
    const line = deviceLines.value.get(device.device_id)
    if (line && activeIds.value.includes(line.zone_id) && !rows.has(device.device_id)) rows.set(device.device_id, { ...device, expectedHere: false })
  }
  return [...rows.values()]
    .map((device) => {
      const line = deviceLines.value.get(device.device_id)
      return {
        ...device,
        counted: Boolean(line && activeIds.value.includes(line.zone_id)),
        countedElsewhere: Boolean(line && !activeIds.value.includes(line.zone_id)),
        countedZoneId: line?.zone_id ?? null,
      }
    })
    .sort((a, b) => Number(a.counted) - Number(b.counted) || String(a.product_name).localeCompare(String(b.product_name)))
})

// Bulk products here: what the system has in each counted location, what was counted there,
// the products of a product count, and products added by hand or by a scan. One row per product
// and location, so counting a rack with its shelves lists each shelf's stock, and one for each owner
// when units of the product have an owner of their own.
const zoneQuantities = computed(() => {
  if (!view.value || !zoneId.value) return []
  const products = new Map((view.value.bulk_products || []).map(row => [row.product_id, row]))
  const rows = new Map()
  const ensure = (productId, zid, source = null) => {
    const owner = source && products.get(productId)?.has_owners ? ownerValue(source) : null
    const key = owner === null ? `${productId}:${zid}` : `${productId}:${zid}:${owner}`
    if (!rows.has(key)) {
      const product = products.get(productId) || addedProducts.value.find(row => row.product_id === productId)
      rows.set(key, { key, product_id: productId, zone_id: zid, owner, owner_name: source?.owner_name || null, product_name: product?.product_name || `#${productId}`, on_hand: 0, counted: null, queued: false })
    }
    return rows.get(key)
  }
  for (const level of view.value.expected_stock || []) {
    if (activeIds.value.includes(level.zone_id)) ensure(level.product_id, level.zone_id, level).on_hand = level.on_hand
  }
  for (const line of view.value.lines || []) {
    if (line.kind !== 'bulk' || !activeIds.value.includes(line.zone_id) || line.counted_quantity === null) continue
    const row = ensure(line.product_id, line.zone_id, line)
    row.counted = line.counted_quantity
    row.queued = Boolean(line._queued)
  }
  const wanted = [...(view.value.scope_product_ids?.length ? view.value.bulk_products || [] : []), ...addedProducts.value]
  for (const { product_id: productId } of wanted) {
    if (![...rows.values()].some(row => row.product_id === productId && row.zone_id === zoneId.value)) ensure(productId, zoneId.value)
  }
  return [...rows.values()].sort((a, b) => a.product_name.localeCompare(b.product_name) || a.zone_id - b.zone_id)
})

// What the "found something else here" dialog may add: any product that can be counted (no
// rentals), and in a product count only its products.
const addableProducts = computed(() => {
  const scope = view.value?.scope_product_ids?.length ? new Set(view.value.scope_product_ids) : null
  return countableProducts(inventory.products).filter(product => !scope || scope.has(product.id))
})

const countedHereIds = computed(() => [...deviceLines.value.values()].filter(line => activeIds.value.includes(line.zone_id)).map(line => line.device_id))

function rememberProduct(product) {
  if (!addedProducts.value.some(row => row.product_id === product.id)) {
    addedProducts.value = [...addedProducts.value, { product_id: product.id, product_name: product.name }]
  }
}

async function onAddQuantity({ product, quantity, owner = null }) {
  rememberProduct(product)
  try {
    const result = await stocktake.countQuantity(id.value, product.id, zoneId.value, quantity, owner)
    notifyResult(result, t('stocktake.quantitySaved', { product: product.name, count: quantity }))
  } catch (error) {
    notifyError(error)
  }
}

async function onAddDevices(devices) {
  for (const device of devices) {
    try {
      const result = await stocktake.countDevice(id.value, device, zoneId.value)
      notifyResult(result, t('stocktake.counted', { device: device.label }))
    } catch (error) {
      notifyError(error)
    }
  }
}

const pendingCodes = computed(() => stocktake.unresolved[id.value] || [])

function notifyResult(result, message) {
  $q.notify({
    type: result.queued ? 'info' : 'positive',
    message: result.queued ? t('warehouse.packing.savedOffline') : message,
    timeout: 1200,
  })
}

function notifyError(error) {
  $q.notify({ type: 'negative', message: translateScanError(t, error, error.message) })
}

async function countDevice(device) {
  try {
    const result = await stocktake.countDevice(id.value, device, countZoneForDevice(device, activeIds.value, zoneId.value))
    notifyResult(result, t('stocktake.counted', { device: device.label }))
  } catch (error) {
    notifyError(error)
  }
}

async function uncount(device) {
  try {
    await stocktake.uncountDevice(id.value, device.device_id)
  } catch (error) {
    notifyError(error)
  }
}

async function saveQuantity(row) {
  const raw = drafts[row.key]
  if (raw === undefined || raw === null || raw === '') return
  const counted = Number(raw)
  if (!Number.isInteger(counted) || counted < 0) {
    $q.notify({ type: 'warning', message: t('bulkStock.errorQuantityInvalid') })
    return
  }
  if (counted === row.counted && !row.queued) {
    delete drafts[row.key]
    return
  }
  try {
    const owner = row.owner ?? await chooseOwner(row.product_id, row.zone_id, row.product_name)
    if (owner === undefined) return
    const result = await stocktake.countQuantity(id.value, row.product_id, row.zone_id, counted, owner)
    delete drafts[row.key]
    notifyResult(result, t('stocktake.quantitySaved', { product: row.product_name, count: counted }))
  } catch (error) {
    notifyError(error)
  }
}

// Whose units are counted: asked when several owners have some there, or nobody has. Null when there
// is nothing to choose, undefined when the person cancelled.
async function chooseOwner(productId, zone, name) {
  if (!(view.value?.bulk_products || []).find(row => row.product_id === productId)?.has_owners) return null
  let owners = (view.value.expected_stock || [])
    .filter(row => row.product_id === productId && row.zone_id === zone)
    .map(row => ({ ...row, quantity: row.on_hand }))
  if (!owners.length) {
    const stock = await inventory.fetchProductStock(productId).catch(() => null)
    owners = withProductOwner(ownersInStock(stock), inventory.products.find(row => row.id === productId))
  }
  return askStockOwner(owners, name)
}

async function askQuantity(product) {
  const zone = countZoneForProduct(view.value?.expected_stock, product.product_id, activeIds.value, zoneId.value)
  const owner = await chooseOwner(product.product_id, zone, product.product_name)
  if (owner === undefined) return
  ask($q, t, {
    title: t('stocktake.howManyHere', { product: product.product_name }),
    label: t('returns.quantity'),
    okLabel: t('app.actions.save'),
    type: 'number',
    field: { min: 0, integer: true },
  }).onOk(async (count) => {
    try {
      const result = await stocktake.countQuantity(id.value, product.product_id, zone, count, owner)
      notifyResult(result, t('stocktake.quantitySaved', { product: product.product_name, count }))
    } catch (error) {
      notifyError(error)
    }
  })
}

async function handleCode(raw) {
  const code = String(raw || '').trim()
  if (!code || !view.value) return
  const match = matchCode(view.value, code)
  if (match?.kind === 'zone') {
    zoneId.value = match.zone.id
    $q.notify({ type: 'info', message: t('stocktake.nowCountingIn', { zone: match.zone.name }), timeout: 1200 })
    return
  }
  if (!zoneId.value) {
    $q.notify({ type: 'warning', message: t('stocktake.pickZoneFirst') })
    return
  }
  if (match?.kind === 'device') return countDevice(match.device)
  if (match?.kind === 'bulk') return askQuantity(match.product)
  // Not in the cached view: the server knows (a device from elsewhere, a product added later).
  try {
    const { queued, result } = await stocktake.scanCode(id.value, code, zoneId.value)
    if (queued) {
      $q.notify({ type: 'info', message: t('stocktake.codeQueued', { code }) })
    } else if (result.kind === 'bulk_quantity_required') {
      if (!addedProducts.value.some(row => row.product_id === result.product_id)) {
        addedProducts.value = [...addedProducts.value, { product_id: result.product_id, product_name: result.product_name }]
      }
      askQuantity({ product_id: result.product_id, product_name: result.product_name })
    } else {
      $q.notify({ type: 'positive', message: t('stocktake.countedCode', { code }), timeout: 1200 })
    }
  } catch (error) {
    notifyError(error)
  }
}

async function submitTyped() {
  const code = typed.value
  typed.value = ''
  await handleCode(code)
  await nextTick()
  scanInput.value?.focus?.()
}

function onCaptured(code) {
  captureOpen.value = false
  void handleCode(code)
}

async function run(action) {
  busy.value = true
  try {
    const result = await stocktake.transition(id.value, action, { flush: flushQueue })
    if (action === 'apply') {
      $q.notify({ type: 'positive', message: t('stocktake.appliedSummary', { applied: result.applied, skipped: result.skipped }) })
    }
    if (action === 'submit' || action === 'reopen') stocktake.clearUnresolved(id.value)
  } catch (error) {
    if (error?.pendingCounts) {
      $q.notify({ type: 'warning', message: t('stocktake.countsStillSyncing', { count: error.pendingCounts }, error.pendingCounts) })
      return
    }
    const offline = !error?.response
    $q.notify({ type: 'negative', message: offline ? t('stocktake.needsConnection') : translateScanError(t, error, error.message) })
  } finally {
    busy.value = false
  }
}

function submit() {
  const notCounted = expectedTotal.value - countedExpected.value
  if (!pendingCodes.value.length && notCounted <= 0) return run('submit')
  confirm($q, t, {
    title: t('stocktake.finishCounting'),
    message: pendingCodes.value.length ? t('stocktake.finishWithQueued') : t('stocktake.finishWithMissing', { count: notCounted }, notCounted),
    okLabel: t('stocktake.finishCounting'),
  }).onOk(() => run('submit'))
}

function confirmApply() {
  const count = (view.value?.lines || []).filter(line => line.actionable && line.accepted).length
  confirm($q, t, {
    title: t('stocktake.apply'),
    message: t('stocktake.applyConfirm', { count }, count),
    okLabel: t('stocktake.apply'),
  }).onOk(() => run('apply'))
}

function confirmCancel() {
  confirm($q, t, {
    title: t('stocktake.cancelCount'),
    message: t('stocktake.cancelConfirm'),
    okLabel: t('stocktake.cancelCount'),
    danger: true,
  }).onOk(() => run('cancel'))
}

async function toggle(line, accepted) {
  try {
    await stocktake.setAccepted(id.value, line.id, accepted)
  } catch (error) {
    notifyError(error)
  }
}

const reviewGroups = computed(() => {
  const groups = new Map()
  for (const line of view.value?.lines || []) {
    if (!line.variance || line.variance === 'match') continue
    if (!groups.has(line.variance)) groups.set(line.variance, [])
    groups.get(line.variance).push(line)
  }
  return VARIANCE_ORDER.filter(variance => groups.has(variance)).map(variance => ({ variance, lines: groups.get(variance) }))
})

function outcomeCount(outcome) {
  return (view.value?.lines || []).filter(line => line.outcome === outcome).length
}

function lineDetail(line) {
  const parts = []
  if (line.kind === 'bulk') {
    if (line.owner_name) parts.push(line.owner_name)
    parts.push(t('stocktake.quantityDetail', { zone: line.zone_name || '-', counted: line.counted_quantity ?? '-', expected: line.expected_quantity ?? 0 }))
  } else if (line.variance === 'missing') {
    parts.push(t('stocktake.systemPlace', { zone: line.expected_zone_name || '-' }))
  } else {
    parts.push(t('stocktake.countedIn', { zone: line.zone_name || '-' }))
    if (line.expected_zone_name && line.expected_zone_id !== line.zone_id) parts.push(t('stocktake.systemPlace', { zone: line.expected_zone_name }))
  }
  if (authStore.canSeeFinances && Number(line.value)) parts.push(formatMoney(line.value, 'SEK'))
  return parts.join(' · ')
}

async function load() {
  loading.value = true
  try {
    await stocktake.fetchSession(id.value)
  } catch (error) {
    notifyError(error)
  } finally {
    loading.value = false
  }
}

// Start in the count's zone when it has no sub-zones.
watch(view, (value) => {
  if (zoneId.value || !value) return
  if (value.zones?.length === 1) zoneId.value = value.zones[0].id
}, { immediate: true })

onMounted(() => {
  void load()
  if (!inventory.zones?.length || !inventory.products?.length) void inventory.fetchAll?.()
})

</script>

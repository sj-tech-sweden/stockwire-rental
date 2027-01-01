<template>
        <q-card class="ec-card q-pa-md" v-if="activeWorkflowJob && !packingCompact">
          <div class="row items-start justify-between q-col-gutter-sm q-mb-sm">
            <div class="col-12 col-md">
              <div class="text-subtitle1">
                {{ (scanAction === 'job_in' || scanAction === 'rental_job_in') ? t('scan.checkInReturnList') : t('scan.checkOutPickList') }} {{ t('scan.forJob', { jobCode: activeWorkflowJob.job_code }) }}
              </div>
              <div v-if="activeWorkflowJob.description" class="text-caption text-grey-6 q-mt-xs">
                {{ activeWorkflowJob.description }}
              </div>
            </div>
            <div class="col-12 col-md-auto">
              <div class="row q-gutter-xs justify-end">
                <q-btn
                  flat
                  dense
                  no-caps
                  color="primary"
                  icon="shopping_cart_checkout"
                  :label="t('scan.scanOutJob')"
                  :to="scanJobLink(RENTAL_SCAN_ACTIONS.includes(scanAction) ? 'rental_job_out' : 'job_out', activeWorkflowJob)"
                />
                <q-btn
                  flat
                  dense
                  no-caps
                  color="primary"
                  icon="assignment_return"
                  :label="t('scan.scanInJob')"
                  :to="scanJobLink(RENTAL_SCAN_ACTIONS.includes(scanAction) ? 'rental_job_in' : 'job_in', activeWorkflowJob)"
                />
              </div>
            </div>
          </div>
          <div class="row q-col-gutter-sm q-mb-md">
            <div class="col-12 col-md-3">
              <EcStatusChip :label="`${t('jobs.status')}: ${activeWorkflowJob.status || '-'}`" tone="info" />
            </div>
            <div class="col-12 col-md-3 text-caption">
              {{ t('jobs.customerLabel') }}: {{ activeWorkflowJob.company_name || t('jobs.unassigned') }}
            </div>
            <div class="col-12 col-md-3 text-caption">
              {{ t('jobs.venueLabel') }}: {{ activeWorkflowJob.venue_name || t('jobs.unassigned') }}
            </div>
            <div class="col-12 col-md-3 text-caption">
              {{ activeWorkflowJob.start_date || '-' }} → {{ activeWorkflowJob.end_date || '-' }}
            </div>
          </div>
          <div class="q-mb-md">
            <div class="row items-center justify-between q-mb-xs">
              <div class="text-caption text-grey-7">
                {{ t(workflowProgressSummaryKey, { packed: workflowSummary.totalPacked, required: workflowSummary.totalRequired, percent: workflowSummary.percent }) }}
              </div>
              <div class="text-caption text-grey-7">
                {{ t('scan.finishedProductsCount', { count: workflowSummary.completedCount, total: workflowSummary.totalCount }) }}
              </div>
            </div>
            <q-linear-progress rounded size="12px" color="positive" track-color="grey-4" :value="workflowSummary.percent / 100" />
          </div>
          <PickList v-if="scanAction === 'job_out' && workflowPickList" :pick-list="workflowPickList" class="q-mb-md" />
          <div v-if="scanAction === 'job_out' || scanAction === 'rental_job_out'" class="row q-gutter-sm q-mb-sm">
            <q-btn v-if="warehouseLedsStore.hasLeds" color="orange" icon="lightbulb" :label="t('warehouseLeds.actions.highlight')" unelevated no-caps size="sm" @click="highlightJobBins" />
            <q-btn v-if="warehouseLedsStore.hasLeds" color="grey-7" icon="clear_all" :label="t('warehouseLeds.clearAll')" unelevated no-caps size="sm" @click="clearWarehouseLeds" />
          </div>
          <div class="text-caption text-grey-5 q-mb-sm">
            {{ t(workflowHelpKey) }}
          </div>
          <div class="row items-center q-gutter-sm q-mb-sm">
            <q-select
              v-model="workflowSortMode"
              :options="workflowSortOptions"
              :label="t('scan.sortBy')"
              outlined dense emit-value map-options
              class="col-auto"
              style="min-width: 180px"
            />
            <q-toggle v-model="groupByParent" :label="t('scan.groupByParent')" color="primary" dense />
          </div>
          <div v-if="workflowCaseSuggestions.length" class="q-mb-md">
            <div class="text-caption text-grey-7">{{ t('warehouse.packing.suggestedCases') }}</div>
            <div class="text-caption text-grey-5 q-mb-xs">{{ t('scan.suggestedCasesHint') }}</div>
            <q-list bordered separator class="rounded-borders">
              <q-item v-for="item in workflowCaseSuggestions" :key="`case-${item.deviceId}`">
                <q-item-section avatar>
                  <q-icon name="inventory_2" color="info" />
                </q-item-section>
                <q-item-section>
                  <q-item-label>{{ item.name }} · {{ item.assetTag }}</q-item-label>
                  <q-item-label v-if="item.location" caption class="text-primary">
                    <q-icon name="place" size="12px" class="q-mr-xs" />{{ item.location }}
                  </q-item-label>
                  <q-item-label v-for="(line, index) in item.lines" :key="index" caption>{{ line }}</q-item-label>
                </q-item-section>
                <q-item-section side>
                  <EcStatusChip v-if="item.done" :label="t('warehouse.packing.done')" tone="success" />
                  <EcStatusChip v-else-if="!item.available" :label="item.statusLabel" class="q-mb-xs" />
                  <q-btn
                    v-if="!item.done"
                    color="primary"
                    unelevated
                    no-caps
                    dense
                    icon="add_circle"
                    :label="t('scan.scanOutCase')"
                    :disable="!item.available || saving || workflowActionLoadingProductId !== null"
                    :loading="caseScanLoadingDeviceId === item.deviceId"
                    @click="scanOutSuggestedCase(item)"
                  />
                </q-item-section>
              </q-item>
            </q-list>
          </div>
          <div v-if="pendingInspectionRequirements.length" class="q-mb-md">
            <div class="text-caption text-grey-7 q-mb-xs">{{ t('scan.inspectionItems') }}</div>
            <q-list bordered separator class="rounded-borders">
              <q-item v-for="row in pendingInspectionRequirements" :key="`insp-${row.product_id}`">
                <q-item-section avatar>
                  <EcStatusChip :label="t('jobs.inspection')" tone="warning" />
                </q-item-section>
                <q-item-section>
                  <q-item-label>{{ row.product_name }}</q-item-label>
                  <q-item-label caption>{{ t('scan.remainingCount', { count: row.remaining }) }}</q-item-label>
                </q-item-section>
                <q-item-section side>
                  <EcStatusChip :label="`${row.quantity_picked}/${row.quantity_required}`" :tone="row.remaining > 0 ? 'warning' : 'success'" />
                </q-item-section>
              </q-item>
            </q-list>
          </div>

          <DataTable
            name="scan-workflow"
            :rows="sortedPendingScannableRequirements"
            :columns="workflowColumns"
            row-key="product_id"
            flat
            bordered
            dense
            :grid="compactGrid"
            :hide-header="compactGrid"
            :pagination="{ rowsPerPage: 50 }"
            :rows-per-page-options="[30, 50, 100]"
            :no-data-label="workflowSummary.totalCount ? t(workflowAllDoneKey) : t('scan.noWorkflowRequirements')"
          >
            <template #item="props">
              <div class="q-pa-xs col-12 col-sm-6 col-md-4">
                <q-card flat bordered class="scan-workflow-card">
                  <q-card-section class="q-pb-sm">
                    <div class="row items-center">
                      <div class="col text-subtitle2">{{ props.row.product_name }}</div>
                      <div class="col-auto">
                        <EcStatusChip v-if="props.row.is_scannable" label="Scan" tone="success" class="q-mr-xs" />
                        <EcStatusChip v-else :label="t('jobs.inspection')" tone="warning" class="q-mr-xs" />
                        <q-btn flat dense round color="primary" icon="place" :aria-label="t('inventory.deviceDialog.locateOnMap')" size="sm" @click="openWorkflowProductLocationMap(props.row)">
                          <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                        </q-btn>
                        <q-btn v-if="warehouseLedsStore.hasLeds" flat dense round color="orange" icon="lightbulb" :aria-label="t('warehouseLeds.actions.highlight')" size="sm" @click="highlightJobBins">
                          <q-tooltip>{{ t('warehouseLeds.actions.highlight') }} bins</q-tooltip>
                        </q-btn>
                      </div>
                    </div>
                    <div
                      v-for="place in productLocations(props.row.product_id)"
                      :key="place.key"
                      class="text-caption text-primary"
                    >
                      <q-icon name="place" size="12px" class="q-mr-xs" />{{ place.label }}
                      <span v-if="productLocationCount(props.row.product_id) > 1" class="text-weight-bold"> ×{{ place.count }}</span>
                    </div>
                  </q-card-section>
                  <q-card-section class="q-pt-none">
                    <div class="row q-col-gutter-xs">
                      <div class="col-6">
                        <EcStatusChip :label="t('scan.requiredCount', { count: props.row.quantity_required })" />
                      </div>
                      <div class="col-6">
                        <EcStatusChip :label="t(workflowIntakeMode ? 'scan.checkedInCount' : 'scan.pickedCount', { count: props.row.quantity_picked })" tone="info" />
                      </div>
                      <div class="col-6">
                        <EcStatusChip :label="t('scan.checkedOutCount', { count: props.row.checked_out })" tone="info" />
                      </div>
                      <div class="col-6">
                        <EcStatusChip :label="t('scan.remainingCount', { count: props.row.remaining })" :tone="props.row.remaining > 0 ? 'warning' : 'success'" />
                      </div>
                      <div class="col-12">
                        <EcStatusChip :label="t('scan.availableInStoreCount', { count: props.row.available })" :tone="props.row.available > 0 ? 'info' : 'neutral'" />
                        <CaseSuggestionChip :job-id="activeJobId || 0" :product-id="props.row.product_id" />
                      </div>
                      <div class="col-12">
                        <div class="text-caption text-grey-7 q-mb-xs">
                          {{ t(workflowProductProgressKey, workflowRowProgress(props.row)) }}
                        </div>
                        <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="workflowRowProgress(props.row).percent / 100" />
                      </div>
                      <div v-if="productInspectionChildrenByParent.get(props.row.product_id)?.length" class="col-12">
                        <q-separator class="q-my-xs" />
                        <div class="text-caption text-grey-6 q-mb-xs">{{ t('scan.includes') }}</div>
                        <div v-for="child in productInspectionChildrenByParent.get(props.row.product_id)" :key="`child-${child.product_id}`" class="row items-center q-gutter-xs q-mb-xs">
                          <EcStatusChip :label="t('jobs.inspection')" tone="warning" />
                          <span class="text-caption">{{ child.name }}</span>
                          <span class="text-caption text-grey-6">×{{ child.quantity }}</span>
                        </div>
                      </div>
                      <div v-if="showWorkflowDeviceSelector(props.row)" class="col-12">
                        <q-select
                          :model-value="workflowDeviceSelections[props.row.product_id] || null"
                          :options="workflowDeviceOptions(props.row)"
                          :label="t('scan.selectDeviceToAdd')"
                          outlined
                          dense
                          clearable
                          emit-value
                          map-options
                          @update:model-value="value => updateWorkflowDeviceSelection(props.row.product_id, value)"
                        />
                      </div>
                      <div v-if="showWorkflowDeviceSelector(props.row)" class="col-12">
                        <q-btn
                          color="primary"
                          unelevated
                          no-caps
                          icon="add_circle"
                          :label="scanAction === 'job_in' ? t('scan.scanInSelectedDevice') : t('scan.addSelectedDevice')"
  :disable="workflowActionLoadingProductId !== null || !workflowDeviceSelections[props.row.product_id] || (scanToLocationMode && pendingLocationForDevice)"
                          :loading="workflowActionLoadingProductId === props.row.product_id"
                          @click="scanSelectedWorkflowDevice(props.row)"
                        />
                      </div>
                    </div>
                  </q-card-section>
                </q-card>
              </div>
            </template>
            <template #body-cell-product="props">
              <q-td :props="props">
                <div class="text-weight-medium">
                  {{ props.row.product_name }}
                  <CaseSuggestionChip :job-id="activeJobId || 0" :product-id="props.row.product_id" />
                </div>
                <div v-if="productInspectionChildrenByParent.get(props.row.product_id)?.length" class="text-caption text-grey-6 q-mt-xs">
                  <span>{{ t('scan.includes') }}: </span>
                  <span v-for="(child, idx) in productInspectionChildrenByParent.get(props.row.product_id)" :key="`child-${child.product_id}`">
                    <EcStatusChip :label="t('jobs.inspection')" tone="warning" class="q-mr-xs" />
                    {{ child.name }} ({{ child.quantity }})<span v-if="idx < productInspectionChildrenByParent.get(props.row.product_id).length - 1">, </span>
                  </span>
                </div>
              </q-td>
            </template>
            <template #body-cell-progress="props">
              <q-td :props="props">
                <div class="text-caption q-mb-xs">
                  {{ t(workflowProductProgressKey, workflowRowProgress(props.row)) }}
                </div>
                <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="workflowRowProgress(props.row).percent / 100" />
              </q-td>
            </template>
            <template #body-cell-location="props">
              <q-td :props="props">
                <div v-if="productLocationCount(props.row.product_id)" class="row items-center no-wrap">
                  <div class="column">
                    <span v-for="place in productLocations(props.row.product_id)" :key="place.key" class="text-caption">
                      {{ place.label }}<span v-if="productLocationCount(props.row.product_id) > 1" class="text-weight-bold"> ×{{ place.count }}</span>
                    </span>
                  </div>
                  <q-btn flat dense round color="primary" icon="place" :aria-label="t('inventory.deviceDialog.locateOnMap')" size="xs" class="q-ml-xs" @click="openWorkflowProductLocationMap(props.row)">
                    <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                  </q-btn>
                  <q-btn v-if="warehouseLedsStore.hasLeds" flat dense round color="orange" icon="lightbulb" :aria-label="t('warehouseLeds.actions.highlight')" size="xs" class="q-ml-xs" @click="highlightJobBins">
                    <q-tooltip>{{ t('warehouseLeds.actions.highlight') }} bins</q-tooltip>
                  </q-btn>
                </div>
                <span v-else class="text-grey-5">-</span>
              </q-td>
            </template>
            <template #body-cell-checked_out="props">
              <q-td :props="props">
                <EcStatusChip :label="String(props.value)" :tone="props.value > 0 ? 'info' : 'neutral'" />
              </q-td>
            </template>
            <template #body-cell-remaining="props">
              <q-td :props="props">
                <EcStatusChip :label="String(props.value)" :tone="props.value > 0 ? 'warning' : 'success'" />
              </q-td>
            </template>
            <template #body-cell-available="props">
              <q-td :props="props">
                <EcStatusChip :label="String(props.value)" :tone="props.value > 0 ? 'info' : 'neutral'" />
              </q-td>
            </template>
            <template #body-cell-add_device="props">
              <q-td :props="props">
                <div v-if="showWorkflowDeviceSelector(props.row)" class="workflow-device-picker">
                    <q-select
                      :model-value="workflowDeviceSelections[props.row.product_id] || null"
                      :options="workflowDeviceOptions(props.row)"
                      :label="t('scan.selectDeviceToAdd')"
                      outlined
                      dense
                      clearable
                      emit-value
                      map-options
                      @update:model-value="value => updateWorkflowDeviceSelection(props.row.product_id, value)"
                    />
                    <q-btn
                      color="primary"
                      unelevated
                      no-caps
                      icon="add_circle"
                      :label="$q.screen.gt.md ? (scanAction === 'job_in' ? t('scan.scanInSelectedDevice') : t('scan.addSelectedDevice')) : undefined"
                      :aria-label="scanAction === 'job_in' ? t('scan.scanInSelectedDevice') : t('scan.addSelectedDevice')"
                      :disable="workflowActionLoadingProductId !== null || !workflowDeviceSelections[props.row.product_id] || (scanToLocationMode && pendingLocationForDevice)"
                      :loading="workflowActionLoadingProductId === props.row.product_id"
                      @click="scanSelectedWorkflowDevice(props.row)"
                    >
                      <q-tooltip v-if="!$q.screen.gt.md">{{ scanAction === 'job_in' ? t('scan.scanInSelectedDevice') : t('scan.addSelectedDevice') }}</q-tooltip>
                    </q-btn>
                </div>
              </q-td>
            </template>
          </DataTable>

          <div v-if="completedWorkflowRequirements.length" class="q-mt-md">
            <div class="text-subtitle2 q-mb-sm">{{ t('scan.finishedProducts') }}</div>
            <q-list bordered separator class="rounded-borders">
              <q-item v-for="row in completedWorkflowRequirements" :key="`completed-${row.product_id}`">
                <q-item-section>
                  <q-item-label class="text-weight-medium">{{ row.product_name }}</q-item-label>
                  <q-item-label caption>
                    {{ t(workflowProductProgressKey, workflowRowProgress(row)) }} · {{ t('scan.checkedOutCount', { count: row.checked_out }) }}
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <EcStatusChip :label="t(workflowDoneBadgeKey)" tone="success" />
                </q-item-section>
              </q-item>
            </q-list>
          </div>
        </q-card>
</template>

<script setup>
// Scan > job out / job in: the job's requirements, progress and suggested cases.
import { deviceLocationEntry } from '../../utils/scan-locations'
import { isBulkProduct } from '../../utils/bulk-stock'
import { computed, inject, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { useInventoryStore } from '../../stores/inventory'
import { useJobsStore } from '../../stores/jobs'
import { usePackingStore } from '../../stores/packing'
import { useWarehouseLedsStore } from '../../stores/warehouseLeds'
import { useCompactGrid } from '../../composables/useCompactGrid'
import CaseSuggestionChip from '../CaseSuggestionChip.vue'
import PickList from '../warehouse/PickList.vue'
import { useCaseSuggestionsStore } from '../../stores/caseSuggestions'
import {
  buildScanJobLink,
  isWorkflowIntakeMode,
  normalizeWorkflowRequirement,
  resolveDeviceScanCode,
  splitWorkflowRequirements,
  summarizeWorkflowRequirements,
  workflowRequirementProgress,
} from '../../utils/scan-workflow'
import { SCAN_PAGE_KEY } from './scanPageContext'
import DataTable from '../DataTable.vue'

// Page state shared with the scan page (provided in ScanPage.vue).
const {
  DEVICE_STATUS_LABEL_KEYS,
  RENTAL_SCAN_ACTIONS,
  activeJobCode,
  activeJobId,
  activeWorkflowJob,
  caseLocationLabel,
  caseScanFields,
  checkedOutDeviceRows,
  focusScanCodeInput,
  highlightJobBins,
  isPackingJobOut,
  lastIntakeResult,
  maybeSetPendingLocation,
  noteCaseScan,
  packingCompact,
  pendingLocationForDevice,
  processScan,
  productById,
  productLocationMapOpen,
  productLocationMapProduct,
  productLocations,
  refreshJobsQuietly,
  runScanAction,
  saving,
  scanAction,
  scanCode,
  scanResponseMessage,
  scanResultMessage,
  scanResultSuccess,
  scanToLocationMode,
  selectedOrTypedJobCode,
  submitThroughPacking,
  translateScanError,
  workflowDeviceSelections,
  zonePathById,
} = inject(SCAN_PAGE_KEY)

const store = useInventoryStore()
const jobsStore = useJobsStore()
const packing = usePackingStore()

const warehouseLedsStore = useWarehouseLedsStore()

const caseSuggestionsStore = useCaseSuggestionsStore()
const $q = useQuasar()
const { t } = useI18n()

const compactGrid = useCompactGrid(1024)

const workflowActionLoadingProductId = ref(null)

const shouldShowWorkflowDeviceColumn = computed(() => {
  return (scanAction.value === 'job_out' || scanAction.value === 'job_in') && workflowDeviceOptionsByProduct.value.size > 0
})

const workflowIntakeMode = computed(() => isWorkflowIntakeMode(scanAction.value))

const workflowColumns = computed(() => {
  const columns = [
    { name: 'product', label: t('scan.product'), field: 'product_name', align: 'left', sortable: true },
    { name: 'location', label: t('scan.location'), field: 'product_id', align: 'left', sortable: true },
    { name: 'required', label: t('scan.required'), field: 'quantity_required', align: 'left', sortable: true, width: 100, grow: 0 },
    { name: 'picked', label: workflowIntakeMode.value ? t('scan.checkedIn') : t('scan.picked'), field: 'quantity_picked', align: 'left', sortable: true, width: 100, grow: 0 },
    { name: 'checked_out', label: t('scan.checkedOut'), field: 'checked_out', align: 'left', sortable: true, width: 100, grow: 0 },
    { name: 'remaining', label: t('scan.remaining'), field: 'remaining', align: 'left', sortable: true, width: 100, grow: 0 },
    { name: 'available', label: t('scan.availableInStore'), field: 'available', align: 'left', sortable: true, width: 100, grow: 0 },
    { name: 'progress', min: 170, label: workflowIntakeMode.value ? t('scan.checkedInProgress') : t('scan.packedProgress'), field: 'quantity_picked', align: 'left' },
  ]
  if (shouldShowWorkflowDeviceColumn.value) {
    columns.push({ name: 'add_device', label: t('scan.selectDevice'), field: 'product_id', align: 'left', required: true, min: 320 })
  }
  return columns
})

const productChildrenByParent = computed(() => {
  const map = new Map()
  for (const product of store.products) {
    const children = []
    for (const acc of product.accessories || []) {
      if (!acc.required) continue
      const childProduct = productById.value.get(acc.accessory_product_id)
      children.push({
        product_id: acc.accessory_product_id,
        name: childProduct?.name || `Product #${acc.accessory_product_id}`,
        is_scannable: acc.is_scannable !== false,
        quantity: acc.quantity,
      })
    }
    for (const comp of product.components || []) {
      const childProduct = productById.value.get(comp.component_product_id)
      children.push({
        product_id: comp.component_product_id,
        name: childProduct?.name || `Product #${comp.component_product_id}`,
        is_scannable: !!comp.is_scannable,
        quantity: comp.quantity,
      })
    }
    if (children.length) map.set(product.id, children)
  }
  return map
})

const productInspectionChildrenByParent = computed(() => {
  const map = new Map()
  for (const [parentId, children] of productChildrenByParent.value) {
    const inspection = children.filter(c => !c.is_scannable)
    if (inspection.length) map.set(parentId, inspection)
  }
  return map
})

const childParentId = computed(() => {
  const map = new Map()
  for (const [parentId, children] of productChildrenByParent.value) {
    for (const child of children) {
      map.set(child.product_id, parentId)
    }
  }
  return map
})

function productLocationCount(productId) {
  return productLocations(productId).length
}

function openWorkflowProductLocationMap(row) {
  const prod = productById.value.get(row.product_id)
  if (prod) {
    productLocationMapProduct.value = prod
    productLocationMapOpen.value = true
  }
}

async function clearWarehouseLeds() {
  try {
    await warehouseLedsStore.clearAll()
    $q.notify({ type: 'positive', message: t('warehouseLeds.allCleared') })
  } catch (err) {
    $q.notify({ type: 'negative', message: err.response?.data?.detail || err.message })
  }
}

const checkedOutCountByProduct = computed(() => {
  const map = new Map()
  for (const row of checkedOutDeviceRows.value) {
    map.set(row.product_id, Number(map.get(row.product_id) || 0) + 1)
  }
  return map
})

const rentalFlowCountsByProduct = computed(() => {
  const map = new Map()
  for (const row of store.auditLogs || []) {
    if (!row?.success) continue
    const productId = Number(row.product_id || 0)
    if (!productId) continue
    const action = String(row.action || '').toLowerCase()
    if (!RENTAL_SCAN_ACTIONS.includes(action)) continue

    const bucket = map.get(productId) || { received: 0, job_out: 0, job_in: 0, returned: 0 }
    if (action === 'rental_receive') bucket.received += 1
    else if (action === 'rental_job_out') bucket.job_out += 1
    else if (action === 'rental_job_in') bucket.job_in += 1
    else if (action === 'rental_return_supplier') bucket.returned += 1
    map.set(productId, bucket)
  }
  return map
})

// The job-out card shows the pick list of the job being scanned out, without a packing link.
const workflowPickList = computed(() => (activeWorkflowJob.value ? packing.pickLists[activeWorkflowJob.value.id] || null : null))

const workflowRequirements = computed(() => {
  const job = activeWorkflowJob.value
  if (!job) return []

  // Only include requirements that are planned (quantity_required > 0) or have been scanned
  // (quantity_picked > 0). This hides ghost requirements that were auto-created during scan
  // but never actually set, and also hides requirements that were removed from the job.
  const reqs = jobsStore.requirements.filter(item =>
    item.job_id === job.id &&
    (Number(item.quantity_required || 0) > 0 || Number(item.quantity_picked || 0) > 0)
  )
  return reqs.map((item) => {
    const product = productById.value.get(item.product_id)
    const isRental = Boolean(product?.is_rental_product) || String(product?.product_type || '') === 'rental'
    const rentalFlow = rentalFlowCountsByProduct.value.get(item.product_id) || { received: 0, job_out: 0, job_in: 0, returned: 0 }
    const available = isRental
      ? Math.max(rentalFlow.received + rentalFlow.job_in - rentalFlow.job_out - rentalFlow.returned, 0)
      : isBulkProduct(product) ? Number(product.on_hand_quantity || 0)
        : (availableWorkflowDevicesByProduct.value.get(item.product_id) || []).length
    const required = Number(item.quantity_required || 0)
    const picked = Number(item.quantity_picked || 0)
    const checkedOut = isRental
      ? Math.max(rentalFlow.job_out - rentalFlow.job_in, 0)
      : Number(checkedOutCountByProduct.value.get(item.product_id) || 0)
    return normalizeWorkflowRequirement({
      product_id: item.product_id,
      product_name: product?.name || `Product #${item.product_id}`,
      quantity_required: required,
      quantity_picked: picked,
      checked_out: checkedOut,
      available,
      is_scannable: item.is_scannable !== false,
    }, { mode: scanAction.value })
  })
})

const workflowSections = computed(() => splitWorkflowRequirements(workflowRequirements.value))
const pendingWorkflowRequirements = computed(() => workflowSections.value.pending)
const pendingScannableRequirements = computed(() => pendingWorkflowRequirements.value.filter(r => r.is_scannable !== false))
const pendingInspectionRequirements = computed(() => pendingWorkflowRequirements.value.filter(r => r.is_scannable === false))
const completedWorkflowRequirements = computed(() => workflowSections.value.completed)
const workflowSummary = computed(() => summarizeWorkflowRequirements(workflowRequirements.value))

const workflowSortMode = ref('warehouse')
const groupByParent = ref(false)
const workflowSortOptions = computed(() => [
  { label: t('scan.sortWarehouseOrder'), value: 'warehouse' },
  { label: t('scan.sortCategory'), value: 'category' },
  { label: t('scan.sortRemaining'), value: 'remaining' },
  { label: t('scan.sortAlpha'), value: 'alpha' },
])

// Where to walk to for this product (the first place in warehouse order),
// for the warehouse-order sort.
function zonePathForProduct(productId) {
  return productLocations(productId)[0]?.path || ''
}

function compareWorkflowRequirements(a, b, mode) {
  if (mode === 'warehouse') {
    const pathA = zonePathForProduct(a.product_id)
    const pathB = zonePathForProduct(b.product_id)
    const pathCmp = pathA.localeCompare(pathB)
    if (pathCmp !== 0) return pathCmp
  }
  if (mode === 'category') {
    const prodA = productById.value.get(a.product_id)
    const prodB = productById.value.get(b.product_id)
    const catA = String(prodA?.category || '').toLowerCase()
    const catB = String(prodB?.category || '').toLowerCase()
    const catCmp = catA.localeCompare(catB)
    if (catCmp !== 0) return catCmp
  }
  if (mode === 'remaining') {
    const remA = Number(a.remaining || 0)
    const remB = Number(b.remaining || 0)
    if (remA !== remB) return remB - remA
  }
  const nameA = String(a.product_name || '').toLowerCase()
  const nameB = String(b.product_name || '').toLowerCase()
  return nameA.localeCompare(nameB)
}

const sortedPendingScannableRequirements = computed(() => {
  let items = [...pendingScannableRequirements.value]
  if (groupByParent.value) {
    const childIds = new Set(childParentId.value.keys())
    items = items.filter(r => !childIds.has(r.product_id))
  }
  return items.sort((a, b) => compareWorkflowRequirements(a, b, workflowSortMode.value))
})

const availableWorkflowDevicesByProduct = computed(() => {
  const map = new Map()
  for (const device of store.devices || []) {
    if (device.status !== 'available') continue
    if (!map.has(device.product_id)) map.set(device.product_id, [])
    map.get(device.product_id).push(device)
  }
  for (const devices of map.values()) {
    devices.sort((a, b) => String(a.asset_tag || '').localeCompare(String(b.asset_tag || '')))
  }
  return map
})

const checkedOutWorkflowDevicesByProduct = computed(() => {
  const map = new Map()
  for (const device of checkedOutDeviceRows.value) {
    if (!map.has(device.product_id)) map.set(device.product_id, [])
    map.get(device.product_id).push(device)
  }
  for (const devices of map.values()) {
    devices.sort((a, b) => String(a.asset_tag || '').localeCompare(String(b.asset_tag || '')))
  }
  return map
})

const workflowDeviceOptionsByProduct = computed(() => {
  const map = new Map()
  if (scanAction.value !== 'job_out' && scanAction.value !== 'job_in') return map

  for (const row of pendingWorkflowRequirements.value) {
    const product = productById.value.get(row.product_id)
    const isRental = Boolean(product?.is_rental_product) || String(product?.product_type || '') === 'rental'
    if (isRental) continue

    if (scanAction.value === 'job_out') {
      const options = (availableWorkflowDevicesByProduct.value.get(row.product_id) || [])
        .map((device) => {
          const place = zonePathById(device.location_zone_id) || t('scan.unassigned')
          const scanCode = resolveDeviceScanCode(device)
          return {
            label: `${device.asset_tag || device.serial_number || `#${device.id}`} · ${place}`,
            value: device.id,
            scan_code: scanCode || null,
          }
        })
        .filter(option => !!option.scan_code)
      if (options.length) map.set(row.product_id, options)
      continue
    }

    const options = (checkedOutWorkflowDevicesByProduct.value.get(row.product_id) || [])
      .map((device) => {
        const scanCode = resolveDeviceScanCode(device)
        return {
          label: `${device.asset_tag || device.serial_number || t('scan.unknownAsset')} · ${device.location_name || t('scan.unassigned')}`,
          value: device.id,
          scan_code: scanCode || null,
        }
      })
      .filter(option => !!option.scan_code)
    if (options.length) map.set(row.product_id, options)
  }

  return map
})

const caseScanLoadingDeviceId = ref(null)

// Physical cases the case engine proposes for this job. Scanning a case out
// also scans out every device packed in it, so offer it as one pick instead of
// only a badge on each product row.
const workflowCaseSuggestions = computed(() => {
  if (scanAction.value !== 'job_out' || !activeJobId.value) return []
  const suggestions = caseSuggestionsStore.suggestionsByJob[activeJobId.value]?.suggestions || []
  const seen = new Set()
  const items = []
  const devicesById = new Map((store.devices || []).map(item => [item.id, item]))
  for (const suggestion of suggestions) {
    const deviceId = Number(suggestion.case_device_id || 0)
    if (!deviceId || !suggestion.case_asset_tag || seen.has(deviceId)) continue
    seen.add(deviceId)
    const device = devicesById.get(deviceId)
    const status = String(device?.status || '')
    const onThisJob = (store.checkedOutDevices || []).some(row => row.device_id === deviceId
      && (row.job_id === activeJobId.value || row.job_code === activeJobCode.value))
    const location = device
      ? deviceLocationEntry(device, { devicesById, pathFor: zonePathById, caseLabel: caseLocationLabel })?.label || ''
      : ''
    items.push({
      deviceId,
      location,
      assetTag: suggestion.case_asset_tag,
      name: suggestion.case_product_name,
      available: status === 'available' && !onThisJob,
      done: onThisJob,
      statusLabel: DEVICE_STATUS_LABEL_KEYS[status] ? t(DEVICE_STATUS_LABEL_KEYS[status]) : (status || '-'),
      lines: (suggestion.coverage || []).map(coverage => t('cases.reasonGrouping', {
        covered: coverage.covered,
        needed: coverage.needed,
        product: coverage.product_name,
        caseUnits: coverage.case_units,
        caseName: suggestion.case_product_name,
      })),
    })
  }
  return items
})

async function scanOutSuggestedCase(item) {
  if (!item?.available || saving.value || caseScanLoadingDeviceId.value !== null) return
  caseScanLoadingDeviceId.value = item.deviceId
  try {
    // Same path as typing the case's code: goes through a linked packing
    // session when there is one, otherwise a normal job-out scan.
    scanCode.value = item.assetTag
    await runScanAction()
    if (activeJobId.value) await caseSuggestionsStore.fetchSuggestions(activeJobId.value)
  } finally {
    caseScanLoadingDeviceId.value = null
  }
}

function workflowRowProgress(row) {
  return workflowRequirementProgress(row)
}

const workflowProgressSummaryKey = computed(() => (workflowIntakeMode.value ? 'scan.checkedInProgressSummary' : 'scan.packedProgressSummary'))
const workflowProductProgressKey = computed(() => (workflowIntakeMode.value ? 'scan.productCheckedInProgress' : 'scan.productPackedProgress'))
const workflowHelpKey = computed(() => (workflowIntakeMode.value ? 'scan.checkedInVsCheckedOutHelp' : 'scan.pickedVsCheckedOutHelp'))
const workflowDoneBadgeKey = computed(() => (workflowIntakeMode.value ? 'scan.checkedInDone' : 'scan.packedDone'))
const workflowAllDoneKey = computed(() => (workflowIntakeMode.value ? 'scan.allRequirementsCheckedIn' : 'scan.allRequirementsPacked'))

function workflowDeviceOptions(row) {
  return workflowDeviceOptionsByProduct.value.get(row.product_id) || []
}

function showWorkflowDeviceSelector(row) {
  return (scanAction.value === 'job_out' || scanAction.value === 'job_in') && workflowDeviceOptions(row).length > 0
}

function updateWorkflowDeviceSelection(productId, value) {
  workflowDeviceSelections.value = {
    ...workflowDeviceSelections.value,
    [productId]: value,
  }
}

function scanJobLink(action, job = activeWorkflowJob.value) {
  return buildScanJobLink(action, job)
}

async function scanSelectedWorkflowDevice(row) {
  if (workflowActionLoadingProductId.value !== null) return
  if (scanToLocationMode.value && pendingLocationForDevice.value) return
  const selectedDeviceId = workflowDeviceSelections.value[row.product_id]
  if (isPackingJobOut() && selectedDeviceId) {
    const device = (store.devices || []).find(item => item.id === Number(selectedDeviceId))
    if (device?.asset_tag) {
      workflowActionLoadingProductId.value = row.product_id
      try {
        const outcome = await submitThroughPacking(device.asset_tag)
        // A packed device leaves the list, so don't keep it selected for the
        // next pick. Keep the selection after a rejection so it can be retried.
        if (outcome?.result?.result === 'packed' || outcome?.queued) updateWorkflowDeviceSelection(row.product_id, null)
      } finally {
        workflowActionLoadingProductId.value = null
      }
      return
    }
  }
  const jobCode = activeJobCode.value || selectedOrTypedJobCode()
  if (!selectedDeviceId) {
    scanResultMessage.value = t('scan.selectDeviceToAdd')
    scanResultSuccess.value = false
    return
  }
  if (!jobCode) {
    scanResultMessage.value = t('scan.selectJob')
    scanResultSuccess.value = false
    return
  }

  const selectedOption = (workflowDeviceOptionsByProduct.value.get(row.product_id) || []).find(option => option.value === selectedDeviceId)
  const scanCodeValue = String(selectedOption?.scan_code || '').trim()
  if (!scanCodeValue) {
    scanResultMessage.value = t('scan.unableUseSelectedDevice')
    scanResultSuccess.value = false
    return
  }

  workflowActionLoadingProductId.value = row.product_id
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    const payload = { scan_code: scanCodeValue, action: scanAction.value, job_code: jobCode, ...caseScanFields() }
    const response = await processScan(payload)
    noteCaseScan(payload, response)
    if (scanAction.value === 'job_in') {
      lastIntakeResult.value = response.success && Number(response.device_id || 0) > 0 ? response : null
      maybeSetPendingLocation(response, scanCodeValue, response.asset_tag || scanCodeValue)
    }
    void refreshJobsQuietly(response?.affected_job_ids?.length ? response.affected_job_ids : response?.job_id)
    scanResultMessage.value = scanResponseMessage(response, 'scan.scanProcessed')
    scanResultSuccess.value = !!response.success
    updateWorkflowDeviceSelection(row.product_id, null)
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    scanResultSuccess.value = false
  } finally {
    workflowActionLoadingProductId.value = null
    focusScanCodeInput()
  }
}
</script>

<style scoped>
.workflow-device-picker {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
}

.workflow-device-picker .q-select {
  min-width: 220px;
  flex: 1 1 auto;
}
</style>

<template>
  <q-dialog :model-value="modelValue" persistent :maximized="isPhone" @update:model-value="emit('update:modelValue', $event)">
    <q-card :style="isPhone ? 'width: 100vw; max-width: 100vw; height: 100vh' : 'min-width: 820px; max-width: 95vw'" class="ec-card">
      <q-card-section class="row items-center q-gutter-sm">
        <div class="text-h6">{{ t(deviceEditing ? 'inventory.deviceDialog.edit' : 'inventory.deviceDialog.new') }}</div>
        <q-space />
        <template v-if="deviceEditing?.id">
          <q-btn flat dense no-caps color="primary" icon="tune" :label="t('inventory.customFields')" @click="deviceCustomFieldsOpen = true" />
          <AutoSaveStatus :session-key="autoForm.key.value" />
          <UndoRedoBar :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" @history="historyOpen = true" />
        </template>
      </q-card-section>
      <q-card-section class="q-pt-none" :style="isPhone ? 'max-height: calc(100vh - 140px); overflow: auto;' : ''">
        <q-form ref="deviceFormRef" @submit.prevent="saveDevice">
          <q-banner v-if="device?.current_job_id" dense rounded class="bg-blue-1 text-dark q-mb-sm">
            <template #avatar><q-icon name="local_shipping" color="info" /></template>
            {{ t('inventory.deviceOutOnJob', { code: device.current_job_code || device.current_job_id }) }}
            <template #action>
              <q-btn flat dense no-caps color="primary" icon="assignment_return" :label="t('scan.deviceIn')" :to="scanInLink" @click="emit('update:modelValue', false)" />
            </template>
          </q-banner>
          <div class="row q-col-gutter-sm">
            <div class="col-12 col-md-6 row items-center no-wrap">
              <q-select v-model="deviceForm.product_id" v-on="autoForm.discrete('product_id')" :options="productSearch.options.value" :label="t('inventory.deviceDialog.product')" outlined dense emit-value map-options use-input input-debounce="0" @filter="productSearch.onFilter" :rules="[v => !!v || t('inventory.deviceDialog.required')]" class="col" />
              <q-img
                v-if="selectedProductImageUrl"
                :src="selectedProductImageUrl"
                style="width: 40px; height: 40px; border-radius: 50%; margin-left: 8px"
                fit="cover"
              />
            </div>
            <div class="col-12 col-md-3">
              <q-input ref="deviceAssetTagInputRef" v-model="deviceForm.asset_tag" v-on="autoForm.typed('asset_tag')" :label="t('inventory.deviceDialog.assetTag')" outlined dense :rules="[v => !!v || t('inventory.deviceDialog.required')]">
                <template #append>
                  <q-btn flat dense no-caps color="primary" icon="autorenew" :label="t('inventory.deviceDialog.generate')" :loading="generatingDeviceAssetTag" @click="generateDeviceAssetTag" />
                  <q-btn flat dense round color="positive" icon="qr_code_scanner" :aria-label="t('inventory.deviceDialog.openScanOptions')" @click="openDeviceFieldCapture('asset_tag', t('inventory.deviceDialog.assetTag'))">
                    <q-tooltip>{{ t('inventory.deviceDialog.openScanOptions') }}</q-tooltip>
                  </q-btn>
                </template>
              </q-input>
            </div>
            <div class="col-12 col-md-2">
              <q-input v-model="deviceAssetTagPrefix" :label="t('inventory.deviceDialog.tagPrefix')" outlined dense hint="t.ex. LGT" />
            </div>
            <div class="col-12 col-md-3">
              <q-input ref="deviceSerialInputRef" v-model="deviceForm.serial_number" v-on="autoForm.typed('serial_number')" :label="t('inventory.deviceDialog.serialNumber')" outlined dense>
                <template #append>
                  <q-btn flat dense round color="positive" icon="qr_code_scanner" :aria-label="t('inventory.deviceDialog.openScanOptions')" @click="openDeviceFieldCapture('serial_number', t('inventory.deviceDialog.serialNumber'))">
                    <q-tooltip>{{ t('inventory.deviceDialog.openScanOptions') }}</q-tooltip>
                  </q-btn>
                </template>
              </q-input>
            </div>
            <div class="col-12 col-md-3">
              <q-input ref="deviceBarcodeInputRef" v-model="deviceForm.barcode" v-on="autoForm.typed('barcode')" :label="t('inventory.deviceDialog.barcode')" outlined dense>
                <template #append>
                  <q-btn flat dense round color="positive" icon="qr_code_scanner" :aria-label="t('inventory.deviceDialog.openScanOptions')" @click="openDeviceFieldCapture('barcode', t('inventory.deviceDialog.barcode'))">
                    <q-tooltip>{{ t('inventory.deviceDialog.openScanOptions') }}</q-tooltip>
                  </q-btn>
                </template>
              </q-input>
            </div>
            <div class="col-12 col-md-3">
              <q-input ref="deviceQrCodeInputRef" v-model="deviceForm.qr_code" v-on="autoForm.typed('qr_code')" :label="t('inventory.deviceDialog.qrCode')" outlined dense>
                <template #append>
                  <q-btn flat dense round color="positive" icon="qr_code_scanner" :aria-label="t('inventory.deviceDialog.openScanOptions')" @click="openDeviceFieldCapture('qr_code', t('inventory.deviceDialog.qrCode'))">
                    <q-tooltip>{{ t('inventory.deviceDialog.openScanOptions') }}</q-tooltip>
                  </q-btn>
                </template>
              </q-input>
            </div>
            <div class="col-12 col-md-3">
              <q-input ref="deviceRfidInputRef" v-model="deviceForm.rfid" v-on="autoForm.typed('rfid')" :label="t('inventory.deviceDialog.rfid')" outlined dense>
                <template #append>
                  <q-btn flat dense round color="positive" icon="qr_code_scanner" :aria-label="t('inventory.deviceDialog.openScanOptions')" @click="openDeviceFieldCapture('rfid', t('inventory.deviceDialog.rfid'))">
                    <q-tooltip>{{ t('inventory.deviceDialog.openScanOptions') }}</q-tooltip>
                  </q-btn>
                </template>
              </q-input>
            </div>
            <div class="col-12 col-md-3"><CalcInput live nullable v-model="deviceForm.usage_hours" v-on="autoForm.typed('usage_hours')" :label="t('inventory.deviceDialog.usageHours')" outlined dense /></div>
            <div class="col-12 col-md-4"><q-select v-model="deviceForm.status" v-on="autoForm.discrete('status')" :options="statusOptions" :label="t('inventory.deviceDialog.status')" :disable="Boolean(device?.current_job_id)" outlined dense emit-value map-options /></div>
            <div class="col-12 col-md-4"><q-select v-model="deviceForm.condition" v-on="autoForm.discrete('condition')" :options="conditionOptions" :label="t('inventory.deviceDialog.condition')" outlined dense emit-value map-options /></div>
            <div class="col-12 col-md-4">
              <q-select v-model="deviceForm.location_zone_id" v-on="autoForm.discrete('location_zone_id')" :options="locationSearch.options.value" :label="t('inventory.deviceDialog.location')" outlined dense emit-value map-options clearable use-input input-debounce="0" @filter="locationSearch.onFilter">
                <template #after>
                  <q-btn flat dense round color="positive" icon="qr_code_scanner" :aria-label="t('inventory.deviceDialog.scanLocation')" @click="openDeviceFieldCapture('location_zone_id', t('inventory.deviceDialog.location'))">
                    <q-tooltip>{{ t('inventory.deviceDialog.scanLocation') }}</q-tooltip>
                  </q-btn>
                  <q-btn v-if="deviceEditing" flat dense round color="primary" icon="place" :aria-label="t('inventory.deviceDialog.locateOnMap')" @click="locateDeviceMapOpen = true">
                    <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                  </q-btn>
                </template>
              </q-select>
            </div>
            <div class="col-12 col-md-4"><q-select v-model="deviceForm.case_device_id" v-on="autoForm.discrete('case_device_id')" :options="caseSearch.options.value" :label="t('inventory.deviceDialog.insideCase')" outlined dense emit-value map-options clearable use-input input-debounce="0" @filter="caseSearch.onFilter" /></div>
            <div class="col-12 col-md-4">
              <q-select
                v-model="componentDeviceIds"
                :options="componentSearch.options.value"
                use-input
                input-debounce="0"
                @filter="componentSearch.onFilter"
                :label="t('inventory.deviceDialog.componentDevices')"
                outlined dense
                multiple
                use-chips
                emit-value
                map-options
                :loading="loadingComponentDevices"
                :disable="!deviceEditing"
                :hint="!deviceEditing ? t('inventory.deviceDialog.saveFirstToAssignComponents') : ''"
              >
                <template #no-option>
                  <q-item><q-item-section class="text-grey">{{ t('inventory.deviceDialog.noAvailableComponentDevices') }}</q-item-section></q-item>
                </template>
              </q-select>
            </div>
            <div class="col-12 col-md-4"><q-input v-model="deviceForm.purchase_date" v-on="autoForm.typed('purchase_date')" type="date" :label="t('inventory.deviceDialog.purchaseDate')" outlined dense @update:model-value="onPurchaseDateChanged" /></div>
            <div v-if="authStore.canSeeFinances" class="col-12 col-md-4"><CalcInput live nullable v-model="deviceForm.purchase_price" v-on="autoForm.typed('purchase_price')" :label="t('inventory.deviceDialog.purchasePrice')" :hint="purchasePriceHint" outlined dense /></div>
            <div class="col-12 col-md-4">
              <SupplierPickerInline
                v-model="deviceForm.supplier_id" v-on="autoForm.discrete('supplier_id')"
                :label="t('inventory.deviceDialog.supplier')"
                supplier-type="product"
                :product-supplier-ids="selectedProductSupplierIds"
              />
            </div>
            <div class="col-12 col-md-4">
              <q-select
                v-model="deviceForm.owner_crew_id" v-on="autoForm.discrete('owner_crew_id')"
                :label="t('inventory.deviceDialog.ownerCrew')"
                :options="ownerCrewSearch.options.value" use-input input-debounce="0" @filter="ownerCrewSearch.onFilter"
                outlined dense clearable emit-value map-options
                :hint="deviceForm.owner_crew_id ? '' : t('inventory.deviceDialog.ownerInheritsFromProduct')"
              >
                <template #option="{ itemProps, opt }">
                  <q-item v-bind="itemProps">
                    <q-item-section>
                      <q-item-label>{{ opt.label }}</q-item-label>
                      <q-item-label v-if="opt.company" caption>{{ opt.company }}</q-item-label>
                    </q-item-section>
                  </q-item>
                </template>
              </q-select>
            </div>
            <div class="col-12 col-md-4"><q-input v-model="deviceForm.purchased_from" v-on="autoForm.typed('purchased_from')" :label="t('inventory.deviceDialog.purchasedFrom')" outlined dense /></div>
            <div v-if="authStore.canSeeFinances" class="col-12 col-md-4"><CalcInput live nullable v-model="deviceForm.sold_price" v-on="autoForm.typed('sold_price')" :label="t('inventory.deviceDialog.soldPrice')" outlined dense /></div>
            <div class="col-12 col-md-4"><q-input v-model="deviceForm.finance_upto" v-on="autoForm.typed('finance_upto')" :label="t('inventory.deviceDialog.financeUpTo')" outlined dense /></div>
            <div class="col-12 col-md-4"><q-input v-model="deviceForm.finance_company" v-on="autoForm.typed('finance_company')" :label="t('inventory.deviceDialog.financeCompany')" outlined dense /></div>
            <div class="col-12 col-md-4"><q-input v-model="deviceForm.finance_ref" v-on="autoForm.typed('finance_ref')" :label="t('inventory.deviceDialog.financeRef')" outlined dense /></div>
            <div class="col-12 col-md-4"><q-input v-model="deviceForm.pre_prep" v-on="autoForm.typed('pre_prep')" :label="t('inventory.deviceDialog.prePrep')" outlined dense /></div>
            <div class="col-12 col-md-4"><q-input v-model="deviceForm.warranty_end_date" v-on="autoForm.typed('warranty_end_date')" type="date" :label="t('inventory.deviceDialog.warrantyEnd')" outlined dense @update:model-value="onWarrantyEndDateChanged" /></div>
            <div class="col-12 col-md-4"><q-input v-model="deviceForm.retire_date" v-on="autoForm.typed('retire_date')" type="date" :label="t('inventory.deviceDialog.retireDate')" outlined dense /></div>
            <div class="col-12"><q-input v-model="deviceForm.notes" v-on="autoForm.textarea('notes')" type="textarea" autogrow :label="t('inventory.deviceDialog.notes')" outlined dense /></div>
          </div>
          <q-banner v-if="deviceDialogError" class="bg-negative text-white q-mt-sm rounded-borders" dense>{{ deviceDialogError }}</q-banner>
        </q-form>
      </q-card-section>
      <EntityAttachmentsPanel
        entity-type="device"
        :entity-id="deviceEditing?.id || null"
        :title="t('inventory.deviceDialog.deviceDocuments')"
        default-category="device-document"
      />
      <q-card-actions :align="isPhone ? 'stretch' : 'right'" :class="isPhone ? 'q-pa-md bg-grey-2' : ''">
        <template v-if="deviceEditing">
          <q-btn flat color="negative" icon="delete" :label="t('app.actions.delete')" :class="isPhone ? 'full-width q-mb-sm' : ''" @click="confirmDeleteDevice" />
          <MoveToSiteButton
            outline
            color="primary"
            :label="t('transfers.moveToSite')"
            :class="isPhone ? 'full-width q-mb-sm' : ''"
            :device-id="deviceEditing?.id ?? null"
            @start="closeDialog"
          />
          <q-space />
        </template>
        <q-btn flat :class="isPhone ? 'full-width q-mb-sm' : ''" :label="t('app.actions.cancel')" @click="closeDialog" />
        <q-btn color="primary" unelevated :class="isPhone ? 'full-width' : ''" :label="deviceEditing ? t('app.actions.save') : t('inventory.create')" :loading="saving" @click="saveDevice" />
      </q-card-actions>
    </q-card>
  </q-dialog>

  <FieldScanDialog
    v-model="deviceFieldCaptureDialogOpen"
    :field-label="deviceFieldCaptureLabel"
    :initial-value="deviceFieldCaptureInitialValue"
    @captured="onFieldCaptured"
  />

  <LocateDeviceMapDialog
    v-model="locateDeviceMapOpen"
    :device="deviceEditing"
  />

  <CustomFieldsDialog
    v-model="deviceCustomFieldsOpen"
    entity-type="device"
    :entity-id="deviceEditing?.id"
    :title="t('inventory.deviceCustomFields')"
    :empty-text="t('inventory.noDeviceCustomFields')"
  />

  <template v-if="deviceEditing?.id">
    <HistoryPanel v-model="historyOpen" :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" />
    <UndoConfirmDialog v-model="undoDialogOpen" :entry="pendingUndo" direction="undo" @cancel="pendingUndo = null" @confirm="confirmUndo" />
    <UndoConfirmDialog v-model="redoDialogOpen" :entry="pendingRedo" direction="redo" @cancel="pendingRedo = null" @confirm="confirmRedo" />
  </template>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, ref, watch } from 'vue'
import { confirmDeviceDelete } from '../utils/device-delete'
import { buildScanJobLink } from '../utils/scan-workflow'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { DEVICE_STATUSES, useInventoryStore } from '../stores/inventory'
import { useCrewStore } from '../stores/crew'
import { api } from '../boot/axios'
import SupplierPickerInline from './SupplierPickerInline.vue'
import { purchasePriceNote } from '../utils/converted-amount'
import { isRentalProduct } from '../utils/inventory-overview'
import { useProductImage } from '../composables/useProductImage'
import { useAutoSaveForm } from '../composables/useAutoSaveForm'
import { changeSummary } from '../services/autosave/meta'
import { useSearchableOptions } from '../composables/useSearchableOptions'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoRedoBar from '../components/UndoRedoBar.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'
import EntityAttachmentsPanel from './EntityAttachmentsPanel.vue'
import FieldScanDialog from './FieldScanDialog.vue'
import LocateDeviceMapDialog from './LocateDeviceMapDialog.vue'
import CustomFieldsDialog from './CustomFieldsDialog.vue'
import MoveToSiteButton from './MoveToSiteButton.vue'
import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  device: { type: Object, default: null },
  isPhone: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'saved', 'deleted'])
// Out on a job: scanning decides the status, so offer the way back in.
const scanInLink = computed(() => buildScanJobLink('job_in', { id: props.device?.current_job_id, job_code: props.device?.current_job_code }))

const $q = useQuasar()
const { t } = useI18n()
const store = useInventoryStore()
const crewStore = useCrewStore()

const saving = ref(false)
const generatingDeviceAssetTag = ref(false)
const deviceAssetTagPrefix = ref('')
const assetTagPrefixByProductType = ref({})
const PREFIX_MEMORY_STORAGE_KEY = 'inventory.prefix-memory.v1'

const deviceEditing = ref(null)
const purchasePriceHint = computed(() => {
  const saved = deviceEditing.value
  const shown = deviceForm.value.purchase_price
  const unchanged = String(shown ?? '') === '' ? saved?.purchase_price == null : Number(shown) === Number(saved?.purchase_price)
  return unchanged ? purchasePriceNote(t, saved) : ''
})
const deviceDialogError = ref('')
const deviceFormRef = ref(null)
const componentDeviceIds = ref([])
const loadingComponentDevices = ref(false)
const deviceAssetTagInputRef = ref(null)
const deviceSerialInputRef = ref(null)
const deviceBarcodeInputRef = ref(null)
const deviceQrCodeInputRef = ref(null)
const deviceRfidInputRef = ref(null)
const warrantyManuallyEdited = ref(false)
const deviceFieldCaptureDialogOpen = ref(false)
const deviceFieldCaptureTarget = ref('')
const { imageUrl: selectedProductImageUrl, fetchImage: fetchProductImageForDevice, cleanup: cleanupProductImage } = useProductImage()
const deviceFieldCaptureLabel = ref('')
const deviceFieldCaptureInitialValue = ref('')
const locateDeviceMapOpen = ref(false)
const deviceCustomFieldsOpen = ref(false)

const emptyDeviceForm = () => ({
  product_id: null, asset_tag: '', serial_number: '', barcode: '', qr_code: '', rfid: '',
  location_zone_id: null, case_device_id: null, status: 'available', condition: 'good',
  purchase_date: '', purchase_price: null, supplier_id: null, purchased_from: '', sold_price: null, finance_upto: '', finance_company: '', finance_ref: '', pre_prep: '', warranty_end_date: '', retire_date: '', usage_hours: null, notes: '',
  owner_crew_id: null,
})
const deviceForm = ref(emptyDeviceForm())

const autoBaseline = ref({})
const historyOpen = ref(false)
const undoDialogOpen = ref(false)
const redoDialogOpen = ref(false)
const pendingUndo = ref(null)
const pendingRedo = ref(null)

const autoForm = useAutoSaveForm({
  entityType: 'device',
  entityId: () => deviceEditing.value?.id || 0,
  baseline: () => autoBaseline.value,
  toPatch: (collection) => {
    const patch = Object.fromEntries(Object.entries(collection).map(([field, entry]) => [field, entry.value]))
    for (const field of ['purchase_date', 'warranty_end_date', 'retire_date']) {
      if (field in patch) patch[field] = normalizeOptionalDate(patch[field])
    }
    for (const field of ['purchase_price', 'sold_price']) {
      if (field in patch && (patch[field] === '' || patch[field] === undefined)) patch[field] = null
    }
    return patch
  },
  summary: (patch) => changeSummary(t, patch),
  sideEffects: () => [],
  save: (patch, meta) => {
    if (!deviceEditing.value?.id) return Promise.resolve(null)
    return store.updateDevice(deviceEditing.value.id, patch, { meta })
  },
  accept: (patch) => {
    autoBaseline.value = { ...autoBaseline.value, ...patch }
    deviceForm.value = { ...deviceForm.value, ...patch }
  },
  applyPatch: (patch) => { deviceForm.value = { ...deviceForm.value, ...patch } },
})

function requestUndo(entry) {
  if (!entry) return
  pendingUndo.value = entry
  undoDialogOpen.value = true
}

function requestRedo(entry) {
  if (!entry) return
  pendingRedo.value = entry
  redoDialogOpen.value = true
}

async function confirmUndo() {
  const entry = pendingUndo.value
  undoDialogOpen.value = false
  pendingUndo.value = null
  if (!entry) return
  const result = await autoForm.undo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.error })
}

async function confirmRedo() {
  const entry = pendingRedo.value
  redoDialogOpen.value = false
  pendingRedo.value = null
  if (!entry) return
  const result = await autoForm.redo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.error })
}

// In use is shown (a device out on a job has it) but cannot be picked: only
// scanning sets it.
const statusOptions = DEVICE_STATUSES.map(item => ({ label: t(item.labelKey), value: item.value, disable: Boolean(item.scanOnly) }))
const conditionOptions = [
  { label: t('inventory.conditionExcellent'), value: 'excellent' },
  { label: t('inventory.conditionGood'), value: 'good' },
  { label: t('inventory.conditionFair'), value: 'fair' },
  { label: t('inventory.conditionDamaged'), value: 'damaged' },
]

const productOptions = computed(() => store.products.map(p => ({ label: `${p.sku} - ${p.name}`, value: p.id })))

const selectedProductSupplierIds = computed(() => {
  if (!deviceForm.value.product_id) return null
  const product = store.products.find(p => p.id === deviceForm.value.product_id)
  if (!product?.suppliers?.length) return null
  return product.suppliers.map(s => s.supplier_id)
})

const locationSelectOptions = computed(() => {
  const flat = [{ label: t('inventory.deviceDialog.unassigned'), value: null }]
  const walk = (nodes, prefix = '') => {
    for (const node of nodes || []) {
      const label = prefix ? `${prefix} / ${node.name}` : node.name
      flat.push({ label, value: node.id })
      walk(node.children || [], label)
    }
  }
  walk(store.zoneTree)
  return flat
})
const flatZones = computed(() => {
  const out = []
  const walk = (nodes) => {
    for (const node of nodes || []) {
      out.push(node)
      walk(node.children || [])
    }
  }
  walk(store.zoneTree)
  return out
})
function resolveZoneByCode(code) {
  const c = String(code || '').trim().toLowerCase()
  if (!c) return null
  return flatZones.value.find(
    (z) =>
      String(z.code || '').toLowerCase() === c ||
      String(z.barcode || '').toLowerCase() === c ||
      String(z.qr_code || '').toLowerCase() === c ||
      String(z.rfid || '').toLowerCase() === c
  )?.id ?? null
}
const caseDeviceOptions = computed(() => {
  return store.devices
    .filter(device => {
      const product = store.products.find(item => item.id === device.product_id)
      return product?.product_type === 'case'
    })
    .map(device => ({
      label: `${device.asset_tag} (${store.products.find(item => item.id === device.product_id)?.name || t('inventory.deviceDialog.case')})`,
      value: device.id,
    }))
})

const componentDeviceOptions = computed(() => {
  const currentProductId = deviceForm.value.product_id
  if (!currentProductId) return []
  const currentProduct = store.products.find(p => p.id === currentProductId)
  if (!currentProduct) return []
  const componentProductIds = new Set(
    (currentProduct.components || []).map(c => c.component_product_id)
  )
  if (!componentProductIds.size) return []
  return store.devices
    .filter(d => {
      if (d.id === deviceEditing.value?.id) return false
      if (isRentalProduct(store.products.find(p => p.id === d.product_id))) return false
      return componentProductIds.has(d.product_id)
    })
    .map(d => ({
      label: `${d.asset_tag} (${store.products.find(p => p.id === d.product_id)?.name || ''})`,
      value: d.id,
    }))
})

const productSearch = useSearchableOptions(productOptions)
const locationSearch = useSearchableOptions(locationSelectOptions)
const caseSearch = useSearchableOptions(caseDeviceOptions)
const componentSearch = useSearchableOptions(componentDeviceOptions)

const ownerCrewOptions = computed(() =>
  (crewStore.members || []).map(m => ({
    label: m.name || `#${m.id}`,
    value: m.id,
    company: m.company_name || null,
  }))
)
const ownerCrewSearch = useSearchableOptions(ownerCrewOptions)

function loadPrefixMemory() {
  if (typeof window === 'undefined') return
  try {
    const raw = window.localStorage.getItem(PREFIX_MEMORY_STORAGE_KEY)
    if (!raw) return
    const parsed = JSON.parse(raw)
    if (parsed && typeof parsed === 'object') {
      assetTagPrefixByProductType.value = parsed.assetByType && typeof parsed.assetByType === 'object' ? { ...parsed.assetByType } : {}
    }
  } catch {
    // Ignore invalid local storage data.
  }
}

function persistPrefixMemory() {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(PREFIX_MEMORY_STORAGE_KEY, JSON.stringify({
      assetByType: assetTagPrefixByProductType.value,
    }))
  } catch {
    // Ignore storage quota/privacy mode failures.
  }
}

function normalizePrefix(value, fallback = '') {
  const cleaned = String(value || '').trim()
  return cleaned || fallback
}

function rememberAssetPrefixForType(type, prefix) {
  const key = String(type || '').trim()
  if (!key) return
  const normalized = normalizePrefix(prefix)
  if (!normalized) return
  assetTagPrefixByProductType.value = {
    ...assetTagPrefixByProductType.value,
    [key]: normalized,
  }
  persistPrefixMemory()
}

function getProductTypeForDeviceProductId(productId) {
  const selected = (store.products || []).find(product => product.id === productId)
  return String(selected?.product_type || '').trim()
}

function applyAssetPrefixForType(type) {
  const key = String(type || '').trim()
  const remembered = key ? assetTagPrefixByProductType.value[key] : null
  deviceAssetTagPrefix.value = normalizePrefix(remembered, '')
}

function openCreateDevice() {
  deviceEditing.value = null
  deviceForm.value = emptyDeviceForm()
  applyAssetPrefixForType('')
  warrantyManuallyEdited.value = false
  deviceDialogError.value = ''
  if (!crewStore.members.length) crewStore.fetchMembers().catch(() => {})
}

function openEditDevice(device) {
  deviceEditing.value = device?.id ? device : null
  deviceForm.value = {
    product_id: device.product_id ?? null,
    asset_tag: device.asset_tag ?? '',
    serial_number: device.serial_number ?? '',
    barcode: device.barcode ?? '',
    qr_code: device.qr_code ?? '',
    rfid: device.rfid ?? '',
    location_zone_id: device.location_zone_id ?? null,
    case_device_id: device.case_device_id ?? null,
    status: device.status ?? 'available',
    condition: device.condition ?? 'good',
    purchase_date: device.purchase_date || '',
    purchase_price: device.purchase_price ?? null,
    supplier_id: device.supplier_id ?? null,
    purchased_from: device.purchased_from ?? '',
    sold_price: device.sold_price ?? null,
    finance_upto: device.finance_upto ?? '',
    finance_company: device.finance_company ?? '',
    finance_ref: device.finance_ref ?? '',
    pre_prep: device.pre_prep ?? '',
    warranty_end_date: device.warranty_end_date || '',
    retire_date: device.retire_date || '',
    usage_hours: device.usage_hours ?? null,
    notes: device.notes ?? '',
    owner_crew_id: device.owner_crew_id ?? null,
  }
  autoBaseline.value = { ...deviceForm.value }
  applyAssetPrefixForType(getProductTypeForDeviceProductId(device.product_id))
  warrantyManuallyEdited.value = true
  deviceDialogError.value = ''
  loadComponentDevices(device.id)
  if (!crewStore.members.length) crewStore.fetchMembers().catch(() => {})
}

function loadComponentDevices(deviceId) {
  if (!deviceId) {
    componentDeviceIds.value = []
    return
  }
  loadingComponentDevices.value = true
  api.get(`/api/v1/inventory/devices/${deviceId}/component-devices`)
    .then(({ data }) => {
      componentDeviceIds.value = (Array.isArray(data) ? data : []).map(d => d.id)
    })
    .catch(() => {
      componentDeviceIds.value = []
    })
    .finally(() => {
      loadingComponentDevices.value = false
    })
}

function closeDialog() {
  emit('update:modelValue', false)
}

async function confirmDeleteDevice() {
  const id = props.device?.id
  if (!id) return
  if (!(await confirmDeviceDelete($q, t, props.device, store.devices))) return
  try {
    await store.deleteDevice(id)
    $q.notify({ type: 'positive', message: t('inventory.deviceDeleted') })
    emit('update:modelValue', false)
    emit('deleted', id)
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('app.actions.deleteFailed') })
  }
}

async function generateDeviceAssetTag() {
  generatingDeviceAssetTag.value = true
  try {
    const productType = getProductTypeForDeviceProductId(deviceForm.value.product_id)
    if (deviceAssetTagPrefix.value) {
      rememberAssetPrefixForType(productType, deviceAssetTagPrefix.value)
    }
    const assetTag = await store.generateDeviceAssetTag({
      productId: deviceForm.value.product_id || null,
      prefix: deviceAssetTagPrefix.value || null,
    })
    if (assetTag) {
      deviceForm.value.asset_tag = assetTag
      const inferredPrefix = String(assetTag).replace(/-\d+$/, '')
      rememberAssetPrefixForType(productType, inferredPrefix)
      if (!deviceAssetTagPrefix.value) {
        deviceAssetTagPrefix.value = inferredPrefix
      }
    }
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('inventory.deviceDialog.failedGenerateAssetTag') })
  } finally {
    generatingDeviceAssetTag.value = false
  }
}

const VERIFIED_TEXT_FIELDS = ['asset_tag', 'serial_number', 'barcode', 'qr_code', 'rfid', 'notes']

function savedMismatch(saved, payload) {
  if (!saved) return false
  const norm = (value) => {
    if (typeof value === 'string') return value.trim() || null
    return value ?? null
  }
  return VERIFIED_TEXT_FIELDS.some(field => norm(saved[field]) !== norm(payload[field]))
}

async function saveDevice() {
  const valid = await deviceFormRef.value?.validate()
  if (!valid) return
  if (deviceEditing.value?.id) await autoForm.flush('manual-save')

  saving.value = true
  deviceDialogError.value = ''
  try {
    const payload = {
      product_id: deviceForm.value.product_id,
      asset_tag: deviceForm.value.asset_tag.trim(),
      serial_number: deviceForm.value.serial_number || null,
      barcode: deviceForm.value.barcode || null,
      qr_code: deviceForm.value.qr_code || null,
      rfid: deviceForm.value.rfid || null,
      location_zone_id: deviceForm.value.location_zone_id,
      case_device_id: deviceForm.value.case_device_id,
      status: deviceForm.value.status,
      condition: deviceForm.value.condition,
      purchase_date: normalizeOptionalDate(deviceForm.value.purchase_date),
      purchase_price: deviceForm.value.purchase_price === '' || deviceForm.value.purchase_price === null || deviceForm.value.purchase_price === undefined ? null : Number(deviceForm.value.purchase_price),
      supplier_id: deviceForm.value.supplier_id,
      purchased_from: deviceForm.value.purchased_from || null,
      sold_price: deviceForm.value.sold_price === '' || deviceForm.value.sold_price === null || deviceForm.value.sold_price === undefined ? null : Number(deviceForm.value.sold_price),
      finance_upto: deviceForm.value.finance_upto || null,
      finance_company: deviceForm.value.finance_company || null,
      finance_ref: deviceForm.value.finance_ref || null,
      pre_prep: deviceForm.value.pre_prep || null,
      warranty_end_date: normalizeOptionalDate(deviceForm.value.warranty_end_date),
      retire_date: normalizeOptionalDate(deviceForm.value.retire_date),
      usage_hours: deviceForm.value.usage_hours,
      notes: deviceForm.value.notes || null,
      owner_crew_id: deviceForm.value.owner_crew_id ?? null,
    }

    // An empty price that is waiting for an exchange rate may have been filled in meanwhile.
    if (deviceEditing.value && payload.purchase_price === null && deviceEditing.value.purchase_price == null) {
      delete payload.purchase_price
    }

    let savedDevice
    if (deviceEditing.value) {
      savedDevice = await store.updateDevice(deviceEditing.value.id, payload)
      // Verify the server really stored what was typed; retry once if not.
      if (savedMismatch(savedDevice, payload)) {
        savedDevice = await store.updateDevice(deviceEditing.value.id, payload)
        if (savedMismatch(savedDevice, payload)) throw new Error(t('inventory.deviceDialog.failedSaveDevice'))
      }
      $q.notify({ type: 'positive', message: t('inventory.deviceDialog.deviceUpdated') })
    } else {
      savedDevice = await store.createDevice(payload)
      $q.notify({ type: 'positive', message: t('inventory.deviceDialog.deviceCreated') })
    }
    if (savedDevice?.id || deviceEditing.value?.id) {
      const id = savedDevice?.id || deviceEditing.value?.id
      await api.put(`/api/v1/inventory/devices/${id}/component-devices`, componentDeviceIds.value)
    }
    emit('update:modelValue', false)
    emit('saved', savedDevice)
  } catch (error) {
    deviceDialogError.value = error?.response?.data?.detail || error?.message || t('inventory.deviceDialog.failedSaveDevice')
  } finally {
    saving.value = false
  }
}

function addYearsToDateString(dateString, yearsToAdd) {
  if (!dateString) return ''
  const dateObj = new Date(`${dateString}T00:00:00`)
  if (Number.isNaN(dateObj.getTime())) return ''
  dateObj.setFullYear(dateObj.getFullYear() + yearsToAdd)
  return dateObj.toISOString().slice(0, 10)
}

function onPurchaseDateChanged(value) {
  const purchaseDate = String(value || '').trim()
  if (!purchaseDate) return
  if (warrantyManuallyEdited.value && deviceForm.value.warranty_end_date) return
  const prefetchedWarrantyDate = addYearsToDateString(purchaseDate, 3)
  if (prefetchedWarrantyDate) {
    deviceForm.value.warranty_end_date = prefetchedWarrantyDate
    // Derived value is set in code, so tell auto-save about it explicitly.
    autoForm.markDirty('warranty_end_date', prefetchedWarrantyDate, 'discrete', null)
  }
}

function onWarrantyEndDateChanged() {
  warrantyManuallyEdited.value = true
}

function normalizeOptionalDate(value) {
  return value ? value : null
}

function setCapturedDeviceFieldValue(field, value) {
  if (!field) return
  const normalized = String(value || '').trim()
  if (!normalized) return
  if (field === 'location_zone_id') {
    const zoneId = resolveZoneByCode(normalized)
    if (zoneId == null) {
      $q.notify({ type: 'warning', message: t('inventory.deviceDialog.zoneNotFound') })
      return
    }
    deviceForm.value.location_zone_id = zoneId
    autoForm.markDirty('location_zone_id', zoneId, 'discrete', null)
    $q.notify({ type: 'positive', message: t('inventory.deviceDialog.fieldCaptured', { field: deviceFieldCaptureLabel.value || '' }) })
    return
  }
  if (!Object.prototype.hasOwnProperty.call(deviceForm.value, field)) return
  deviceForm.value[field] = normalized
  // Set in code, so v-model never fires: tell auto-save explicitly, otherwise a
  // scanned value is invisible to it and can be overwritten by a stale save.
  autoForm.markDirty(field, normalized, 'discrete', null)
  $q.notify({ type: 'positive', message: t('inventory.deviceDialog.fieldCaptured', { field: deviceFieldCaptureLabel.value || '' }) })
}

function openDeviceFieldCapture(field, label) {
  deviceFieldCaptureTarget.value = field
  deviceFieldCaptureLabel.value = label
  deviceFieldCaptureInitialValue.value = deviceForm.value[field] || ''
  deviceFieldCaptureDialogOpen.value = true
}

function onFieldCaptured(value) {
  setCapturedDeviceFieldValue(deviceFieldCaptureTarget.value, value)
}

watch(() => deviceForm.value.product_id, (nextProductId) => {
  if (!props.modelValue) return
  applyAssetPrefixForType(getProductTypeForDeviceProductId(nextProductId))
})

watch(() => props.modelValue, (open) => {
  if (open) {
    loadPrefixMemory()
    if (props.device && props.device.id) {
      openEditDevice(props.device)
      fetchProductImageForDevice(props.device.product_id)
    } else {
      openCreateDevice()
      // A device-less `device` prop is a create-mode prefill (e.g. from
      // receiving): preselect the product and suggest an asset tag so the
      // label isn't empty like it is for a blank create.
      if (props.device && props.device.product_id) {
        deviceForm.value.product_id = props.device.product_id
        if (props.device.purchase_price != null) {
          deviceForm.value.purchase_price = props.device.purchase_price
        }
        applyAssetPrefixForType(getProductTypeForDeviceProductId(props.device.product_id))
        generateDeviceAssetTag()
      }
      cleanupProductImage()
    }
  } else {
    cleanupProductImage()
  }
})

watch(() => deviceForm.value.product_id, (productId) => {
  if (productId) {
    fetchProductImageForDevice(productId)
  } else {
    cleanupProductImage()
  }
})


</script>

<style lang="scss" scoped>
.device-capture-card {
  background: var(--q-dark-page, #1d1d1d) !important;
}
.device-capture-icon-wrap {
  width: 60px;
  height: 60px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--q-primary, #1976d2);
}
.device-capture-camera-wrap {
  border-radius: 8px;
  overflow: hidden;
  background: #000;
  max-width: 100%;
}
.device-capture-video {
  width: 100%;
  display: block;
}
</style>

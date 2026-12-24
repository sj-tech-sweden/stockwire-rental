<template>
  <q-dialog v-model="dialog" persistent>
    <q-card style="width: 640px; max-width: 95vw" class="ec-card">
      <q-card-section><div class="text-h6">{{ t('inventory.bulkEditProducts') }}</div></q-card-section>
      <q-card-section class="q-pt-none scroll" style="max-height: 70vh">
        <div class="text-caption text-grey-7 q-mb-sm">{{ t('inventory.updatingProductsCount', { count: props.selectedProducts.length }) }} {{ t('inventory.bulkEmptyUnchanged') }}</div>
        <div class="row q-col-gutter-sm">
          <div class="col-12 col-md-6"><q-select v-model="form.category_id" :options="allCategorySelectOptions" :label="t('inventory.category')" outlined dense clearable emit-value map-options /></div>
          <div class="col-12 col-md-6"><q-select v-model="form.product_type" :options="productTypeOptions" :label="t('inventory.type')" outlined dense clearable emit-value map-options /></div>
          <div class="col-12 col-md-6">
            <q-select
              v-model="form.tracking_mode" :options="trackingModeOptions" :label="t('bulkStock.trackingMode')"
              :disable="form.product_type === 'consumable'" :hint="form.product_type === 'consumable' ? t('bulkStock.consumableAlwaysBulk') : undefined"
              outlined dense clearable emit-value map-options
            />
          </div>
          <div class="col-12 col-md-6"><q-input v-model="form.supplier_name" :label="t('customers.supplier')" outlined dense clearable /></div>
          <div class="col-12 col-md-6">
            <q-select
              v-model="form.brand"
              :options="brandOptions"
              :label="t('inventory.brand')"
              outlined
              dense
              clearable
              use-input
              fill-input
              input-debounce="0"
              emit-value
              map-options
              @new-value="onNewBrandValue"
            >
              <template #prepend>
                <q-icon name="storefront" color="grey-6" />
              </template>
            </q-select>
          </div>
          <div class="col-12 col-md-6">
            <q-select
              v-model="form.manufacturer"
              :options="manufacturerOptions"
              :label="t('inventory.manufacturer')"
              outlined
              dense
              clearable
              use-input
              fill-input
              input-debounce="0"
              emit-value
              map-options
              @new-value="onNewManufacturerValue"
            >
              <template #prepend>
                <q-icon name="factory" color="grey-6" />
              </template>
            </q-select>
          </div>
          <div class="col-12 col-md-6"><CalcInput live integer nullable v-model="form.maintenance_interval_days" :min="1" :label="t('inventory.maintenanceInterval', { unit: t('inventory.unitDays') })" outlined dense clearable /></div>
          <div v-if="authStore.canSeeFinances" class="col-12 col-md-6">
            <CalcInput live nullable
              v-model="form.daily_rate"
              :min="0"
              :label="t('inventory.dailyRate')"
              :suffix="activeCurrencyCode"
              :hint="currencyHelperText"
              outlined
              dense
              clearable
            />
          </div>
          <div v-if="authStore.canSeeFinances" class="col-12 col-md-6">
            <CalcInput live nullable
              v-model="form.replace_cost"
              :min="0"
              :label="t('inventory.replacementCost')"
              :suffix="activeCurrencyCode"
              :hint="currencyHelperText"
              outlined
              dense
              clearable
            />
          </div>
          <div class="col-12 col-md-6"><CalcInput live nullable :min="0" v-model="form.power_consumption_watts" :label="t('inventory.power', { unit: t('inventory.unitWatts') })" outlined dense clearable /></div>
          <div class="col-12 col-md-6"><CalcInput live integer nullable :min="0" v-model="form.min_stock_level" :label="t('inventory.minStockLevel')" outlined dense clearable /></div>
          <div class="col-12 col-md-6"><CalcInput live integer nullable :min="1" v-model="form.min_order_qty" :label="t('inventory.minOrderQty')" outlined dense clearable /></div>
          <div class="col-6 col-md-3"><CalcInput live nullable v-model="form.weight_kg" :min="0" :label="t('inventory.weight', { unit: t('inventory.unitKg') })" outlined dense clearable /></div>
          <div class="col-6 col-md-3"><CalcInput live nullable v-model="form.width_cm" :min="0" :label="t('inventory.width', { unit: t('inventory.unitCm') })" outlined dense clearable /></div>
          <div class="col-6 col-md-3"><CalcInput live nullable v-model="form.depth_cm" :min="0" :label="t('inventory.depth', { unit: t('inventory.unitCm') })" outlined dense clearable /></div>
          <div class="col-6 col-md-3"><CalcInput live nullable v-model="form.height_cm" :min="0" :label="t('inventory.height', { unit: t('inventory.unitCm') })" outlined dense clearable /></div>
          <div class="col-12">
            <q-select
              v-model="form.product_model" :options="modelOptions" :label="t('inventory.models.title')" outlined dense clearable emit-value map-options
              data-test="bulk-model"
            >
              <template #prepend><q-icon name="view_in_ar" color="grey-6" /></template>
            </q-select>
            <div v-if="removedFiles" class="text-caption text-orange-9 q-mt-xs" data-test="bulk-model-files">{{ t('inventory.models.bulkRemovesFiles', { count: removedFiles }) }}</div>
          </div>
          <div class="col-12">
            <q-btn-toggle
              v-model="form.owner_mode"
              spread
              no-caps
              unelevated
              toggle-color="primary"
              :options="[
                { label: t('inventory.leaveUnchanged'), value: 'keep' },
                { label: t('inventory.setOwner'), value: 'set' },
                { label: t('inventory.clearOwner'), value: 'clear' },
              ]"
            />
            <q-select
              v-if="form.owner_mode === 'set'"
              v-model="form.owner_crew_id"
              class="q-mt-sm"
              :options="ownerCrewSearch.options.value"
              :label="t('inventory.owner')"
              :hint="t('inventory.ownerHint')"
              outlined
              dense
              clearable
              use-input
              input-debounce="0"
              emit-value
              map-options
              @filter="ownerCrewSearch.onFilter"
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
          <div class="col-12">
            <q-btn-toggle
              v-model="form.is_public"
              spread
              no-caps
              unelevated
              toggle-color="primary"
              :options="[
                { label: t('inventory.leaveUnchanged'), value: null },
                { label: t('inventory.public'), value: true },
                { label: t('inventory.isPrivate'), value: false },
              ]"
            />
            <div class="text-caption text-grey-7">{{ t('inventory.publicBulkHint') }}</div>
          </div>
          <div class="col-12">
            <div class="text-caption q-mb-xs">{{ t('returns.inspectOnReturn') }}</div>
            <q-btn-toggle
              v-model="form.inspect_on_return"
              spread
              no-caps
              unelevated
              toggle-color="primary"
              :aria-label="t('returns.inspectOnReturn')"
              :options="[
                { label: t('inventory.leaveUnchanged'), value: null },
                { label: t('common.yes'), value: true },
                { label: t('common.no'), value: false },
              ]"
            />
            <div class="text-caption text-grey-7">{{ t('returns.inspectOnReturnHint') }}</div>
          </div>
        </div>
      </q-card-section>
      <q-card-section v-if="error" class="q-py-sm">
        <q-banner class="bg-negative text-white rounded-borders" dense>{{ error }}</q-banner>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn flat :label="t('app.actions.cancel')" @click="dialog = false" />
        <q-btn color="primary" unelevated :label="t('inventory.apply')" :loading="saving" @click="save" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useInventoryStore } from '../stores/inventory'
import { useSettingsStore } from '../stores/settings'
import { useAuthStore } from '../stores/auth'
import { useCrewStore } from '../stores/crew'
import { useProductModelsStore } from '../stores/productModels'
import { useSearchableOptions } from '../composables/useSearchableOptions'
import { normalizeCurrencyCode } from '../constants/currencies'
import { BASE_MODELS } from '../utils/base-models'
import { INHERIT } from '../composables/useModelChoice'
import { translateCategory } from '../utils/translate-helpers'

const { t } = useI18n()
const $q = useQuasar()
const store = useInventoryStore()
const settingsStore = useSettingsStore()
const crewStore = useCrewStore()
const authStore = useAuthStore()
const modelsStore = useProductModelsStore()

const props = defineProps({
  modelValue: Boolean,
  selectedProducts: { type: Array, default: () => [] },
})

const emit = defineEmits(['update:modelValue', 'saved'])

const dialog = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value),
})

const emptyForm = () => ({
  owner_mode: 'keep',
  owner_crew_id: null,
  category_id: null,
  product_type: null,
  brand: '',
  manufacturer: '',
  maintenance_interval_days: null,
  daily_rate: null,
  replace_cost: null,
  tracking_mode: null,
  supplier_name: '',
  power_consumption_watts: null,
  min_stock_level: null,
  min_order_qty: null,
  weight_kg: null,
  width_cm: null,
  depth_cm: null,
  height_cm: null,
  product_model: null,
  is_public: null,
  inspect_on_return: null,
})

const form = ref(emptyForm())

watch(() => props.modelValue, (val) => {
  if (val) {
    form.value = emptyForm()
    error.value = ''
    modelsStore.ensureLoaded().catch(() => {})
    if (!crewStore.members.length) crewStore.fetchMembers().catch(() => {})
  }
})

const error = ref('')
const saving = ref(false)

const activeCurrencyCode = computed(() => normalizeCurrencyCode(settingsStore.companyProfile?.currency, 'SEK'))
const currencyHelperText = computed(() => `${t('settings.company.currencyIso')}: ${activeCurrencyCode.value}`)

const productTypeOptions = [
  { label: t('inventory.productTypeEquipment'), value: 'equipment' },
  { label: t('inventory.productTypeAccessory'), value: 'accessory' },
  { label: t('inventory.productTypeConsumable'), value: 'consumable' },
  { label: t('inventory.productTypeCase'), value: 'case' },
]

const trackingModeOptions = [
  { label: t('bulkStock.trackingSerialized'), value: 'serialized' },
  { label: t('bulkStock.trackingBulk'), value: 'bulk' },
]

const modelOptions = computed(() => [
  { label: t('inventory.models.follow'), value: INHERIT },
  ...BASE_MODELS.map(key => ({ label: t(`inventory.models.base_${key}`), value: key })),
])
// Choosing a model deletes the files uploaded for these products, so say how many.
const removedFiles = computed(() => (form.value.product_model == null
  ? 0
  : selectedRowIds(props.selectedProducts).filter(id => modelsStore.find('product', id)?.source === 'file').length))

const ownerCrewOptions = computed(() =>
  (crewStore.members || []).map(m => ({
    label: m.name || `#${m.id}`,
    value: m.id,
    company: m.company_name || null,
  }))
)
const ownerCrewSearch = useSearchableOptions(ownerCrewOptions)

const brandOptions = computed(() => settingsStore.brandOptions.map(value => ({ label: value, value })))
const manufacturerOptions = computed(() => settingsStore.manufacturerOptions.map(value => ({ label: value, value })))

const allCategorySelectOptions = computed(() => {
  const flat = []
  const walk = (nodes, prefix) => {
    for (const node of nodes || []) {
      const translatedName = translateCategory(node.name, t)
      const label = prefix ? `${prefix} / ${translatedName}` : translatedName
      flat.push({ label, value: node.id })
      walk(node.children || [], label)
    }
  }
  walk(store.categoryTree)
  return flat
})

function selectedRowIds(rows) {
  return [...new Set((rows || []).map(row => Number(row?.id || 0)).filter(Boolean))]
}

function onNewBrandValue(val, done) {
  done(val, 'add-unique')
}

function onNewManufacturerValue(val, done) {
  done(val, 'add-unique')
}

// Sent as they are once filled in.
const PLAIN_FIELDS = [
  'maintenance_interval_days', 'daily_rate', 'replace_cost', 'power_consumption_watts', 'min_stock_level', 'min_order_qty',
  'weight_kg', 'width_cm', 'depth_cm', 'height_cm', 'is_public', 'inspect_on_return',
]

async function save() {
  const ids = selectedRowIds(props.selectedProducts)
  if (!ids.length) return

  const patch = {}
  if (form.value.category_id != null) patch.category_id = form.value.category_id
  if (form.value.product_type) patch.product_type = form.value.product_type
  if (String(form.value.brand || '').trim()) patch.brand = String(form.value.brand).trim()
  if (String(form.value.manufacturer || '').trim()) patch.manufacturer = String(form.value.manufacturer).trim()
  if (String(form.value.supplier_name || '').trim()) patch.supplier_name = String(form.value.supplier_name).trim()
  if (form.value.tracking_mode && form.value.product_type !== 'consumable') patch.tracking_mode = form.value.tracking_mode
  for (const field of PLAIN_FIELDS) {
    if (form.value[field] != null) patch[field] = form.value[field]
  }
  if (form.value.owner_mode === 'set' && form.value.owner_crew_id == null) {
    error.value = t('inventory.bulkOwnerRequired')
    return
  }
  if (form.value.owner_mode === 'set') {
    patch.owner_crew_id = form.value.owner_crew_id
  } else if (form.value.owner_mode === 'clear') {
    patch.owner_crew_id = null
  }
  const model = form.value.product_model
  if (!Object.keys(patch).length && model == null) {
    error.value = t('inventory.bulkNothingChosen')
    return
  }

  saving.value = true
  error.value = ''
  try {
    const result = await store.bulkUpdateProducts(ids, patch, model == null ? {} : { productModel: model || null })
    dialog.value = false
    $q.notify({ type: 'positive', message: t('inventory.bulkProductsUpdated', { count: result?.updated || 0 }) })
    emit('saved')
  } catch (err) {
    error.value = err?.response?.data?.detail || t('inventory.bulkProductsFailed')
  } finally {
    saving.value = false
  }
}
</script>

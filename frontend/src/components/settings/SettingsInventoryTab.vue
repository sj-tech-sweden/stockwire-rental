<template>
  <q-card class="ec-card q-pa-md">
     <div class="ec-card-title q-mb-sm">{{ t('settings.inventory.title') }}</div>
    <div class="text-body2 q-mb-md">{{ t('settings.inventory.description') }}</div>

    <div class="text-subtitle2 q-mb-sm">{{ t('settings.inventory.locationTypeOptions') }}</div>
    <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.inventory.locationTypeOptionsHint') }}</div>

    <div class="row q-col-gutter-sm q-mb-sm">
      <div class="col-12 col-md-6">
        <q-input
          v-model="locationTypeInput"
            :label="t('settings.inventory.addLocationType')"
          outlined
          dense
          @keyup.enter="addLocationType"
        />
      </div>
      <div class="col-12 col-md-6 row items-center q-gutter-sm">
        <q-btn color="primary" icon="add" :label="t('users.create')" unelevated @click="addLocationType" />
        <q-btn color="secondary" :label="t('settings.inventory.resetDefaults')" @click="resetLocationTypesToDefaults" />
        <q-btn color="positive" :label="t('app.actions.save')" unelevated @click="saveLocationTypes" />
      </div>
    </div>

    <div class="q-gutter-xs q-mb-md">
      <q-chip
        v-for="option in locationTypeDraft"
        :key="option"
        removable
        color="grey-3"
        text-color="dark"
        @remove="removeLocationType(option)"
      >
        {{ option }}
      </q-chip>
    </div>
  </q-card>

  <q-card class="ec-card q-pa-md q-mt-md" data-test="type-models">
    <div class="ec-card-title q-mb-sm">{{ t('inventory.models.title') }}</div>
    <div class="text-caption ec-text-muted q-mb-md">{{ t('inventory.models.settingsHint') }}</div>
    <q-select
      v-model="modelType" :options="modelTypeOptions" :label="t('inventory.type')" outlined dense emit-value map-options
      class="q-mb-md" style="max-width: 320px"
    />
    <ProductModelField :key="modelType" scope="product_type" :ref-id="modelType" />
  </q-card>

  <CategoryModelsCard class="q-mt-md" />

  <q-card class="ec-card q-pa-md q-mt-md">
    <div class="ec-card-title q-mb-sm">{{ t('settings.inventory.productBrandManufacturerDefaults') }}</div>
    <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.inventory.productBrandManufacturerDefaultsHint') }}</div>

    <div class="row q-col-gutter-sm q-mb-sm">
      <div class="col-12 col-md-6">
        <q-input
          v-model="brandOptionInput"
            :label="t('settings.inventory.addBrandOption')"
          outlined
          dense
          @keyup.enter="addBrandOption"
        />
      </div>
      <div class="col-12 col-md-6 row items-center q-gutter-sm">
        <q-btn color="primary" icon="add" :label="t('settings.inventory.addBrand')" unelevated @click="addBrandOption" />
        <q-select
          v-model="defaultBrandDraft"
          :options="brandOptionsDraft.map(value => ({ label: value, value }))"
          :label="t('settings.inventory.defaultBrand')"
          outlined
          dense
          emit-value
          map-options
          style="min-width: 200px"
        />
      </div>
    </div>

    <div class="q-gutter-xs q-mb-sm">
      <q-chip
        v-for="option in brandOptionsDraft"
        :key="`brand-${option}`"
        removable
        color="grey-3"
        text-color="dark"
        @remove="removeBrandOption(option)"
      >
        {{ option }}
      </q-chip>
    </div>

    <div class="row q-col-gutter-sm q-mb-sm">
      <div class="col-12 col-md-6">
        <q-input
          v-model="manufacturerOptionInput"
            :label="t('settings.inventory.addManufacturerOption')"
          outlined
          dense
          @keyup.enter="addManufacturerOption"
        />
      </div>
      <div class="col-12 col-md-6 row items-center q-gutter-sm">
        <q-btn color="primary" icon="add" :label="t('settings.inventory.addManufacturer')" unelevated @click="addManufacturerOption" />
        <q-select
          v-model="defaultManufacturerDraft"
          :options="manufacturerOptionsDraft.map(value => ({ label: value, value }))"
          :label="t('settings.inventory.defaultManufacturer')"
          outlined
          dense
          emit-value
          map-options
          style="min-width: 220px"
        />
      </div>
    </div>

    <div class="q-gutter-xs q-mb-sm">
      <q-chip
        v-for="option in manufacturerOptionsDraft"
        :key="`manufacturer-${option}`"
        removable
        color="grey-3"
        text-color="dark"
        @remove="removeManufacturerOption(option)"
      >
        {{ option }}
      </q-chip>
    </div>

    <div class="text-subtitle2 q-mb-sm">{{ t('settings.inventory.brandLinksPreferredManufacturer') }}</div>
    <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.inventory.brandLinksPreferredManufacturerHint') }}</div>
    <q-table
      :rows="brandRows"
      :columns="brandLinkColumns"
      row-key="brand"
      :grid="compactGrid"
      :hide-header="compactGrid"
      flat
      bordered
      dense
      class="q-mb-md"
      :pagination="{ rowsPerPage: 0 }"
      hide-pagination
    >
      <template #body-cell-brand="props">
        <q-td :props="props">{{ props.row.brand }}</q-td>
      </template>
      <template #body-cell-manufacturer="props">
        <q-td :props="props">
          <q-select
            :model-value="brandManufacturerMapDraft[props.row.brand] || null"
            :options="manufacturerOptionsDraft.map(value => ({ label: value, value }))"
            outlined
            dense
            clearable
            emit-value
            map-options
            @update:model-value="value => updateBrandManufacturerMap(props.row.brand, value)"
          />
        </q-td>
      </template>
      <template #body-cell-link="props">
        <q-td :props="props">
          <q-input
            :model-value="brandLinksDraft[props.row.brand] || ''"
            type="url"
            outlined
            dense
            placeholder="https://..."
            @update:model-value="value => updateBrandLink(props.row.brand, value)"
          />
        </q-td>
      </template>
      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered>
            <q-card-section class="q-pb-sm">
              <div class="text-subtitle2">{{ props.row.brand }}</div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <q-select
                :model-value="brandManufacturerMapDraft[props.row.brand] || null"
                :options="manufacturerOptionsDraft.map(value => ({ label: value, value }))"
                :label="t('settings.inventory.preferredManufacturer')"
                outlined
                dense
                clearable
                emit-value
                map-options
                class="q-mb-sm"
                @update:model-value="value => updateBrandManufacturerMap(props.row.brand, value)"
              />
              <q-input
                :model-value="brandLinksDraft[props.row.brand] || ''"
                type="url"
                :label="t('settings.inventory.brandLink')"
                outlined
                dense
                :placeholder="t('settings.inventory.urlPlaceholder')"
                @update:model-value="value => updateBrandLink(props.row.brand, value)"
              />
            </q-card-section>
          </q-card>
        </div>
      </template>
    </q-table>

    <div class="text-subtitle2 q-mb-sm">{{ t('settings.inventory.manufacturerLinks') }}</div>
    <q-table
      :rows="manufacturerRows"
      :columns="manufacturerLinkColumns"
      row-key="manufacturer"
      :grid="compactGrid"
      :hide-header="compactGrid"
      flat
      bordered
      dense
      class="q-mb-sm"
      :pagination="{ rowsPerPage: 0 }"
      hide-pagination
    >
      <template #body-cell-manufacturer="props">
        <q-td :props="props">{{ props.row.manufacturer }}</q-td>
      </template>
      <template #body-cell-link="props">
        <q-td :props="props">
          <q-input
            :model-value="manufacturerLinksDraft[props.row.manufacturer] || ''"
            type="url"
            outlined
            dense
            :placeholder="t('settings.inventory.urlPlaceholder')"
            @update:model-value="value => updateManufacturerLink(props.row.manufacturer, value)"
          />
        </q-td>
      </template>
      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered>
            <q-card-section class="q-pb-sm">
              <div class="text-subtitle2">{{ props.row.manufacturer }}</div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <q-input
                :model-value="manufacturerLinksDraft[props.row.manufacturer] || ''"
                type="url"
                :label="t('settings.inventory.manufacturerLink')"
                outlined
                dense
                :placeholder="t('settings.inventory.urlPlaceholder')"
                @update:model-value="value => updateManufacturerLink(props.row.manufacturer, value)"
              />
            </q-card-section>
          </q-card>
        </div>
      </template>
    </q-table>

    <q-banner
      v-if="productDefaultsValidationErrors.length"
      class="bg-warning text-dark rounded-borders q-mb-sm"
      dense
    >
      <div class="text-weight-medium q-mb-xs">{{ t('settings.inventory.fixProductDefaultsBeforeSaving') }}</div>
      <div v-for="error in productDefaultsValidationErrors" :key="error" class="text-caption">• {{ error }}</div>
    </q-banner>

    <q-btn
      color="positive"
      :label="t('settings.inventory.saveProductDefaults')"
      unelevated
      :disable="!canSaveProductDefaults"
      @click="saveProductDefaults"
    />
    <q-btn
      class="q-ml-sm"
      color="secondary"
      :label="t('settings.inventory.resetProductDefaults')"
      @click="resetProductDefaultsToDefaults"
    />

  </q-card>

  <q-card class="ec-card q-pa-md q-mt-md">
    <div class="ec-card-title q-mb-sm">{{ t('settings.inventory.categoryPrefillTitle') }}</div>
    <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.inventory.categoryPrefillHint') }}</div>
    <q-input
      v-model="categoryPrefillDraftText"
      type="textarea"
      autogrow
      outlined
      dense
      :rows="8"
      class="q-mb-sm"
      :label="t('settings.inventory.categoryPrefillPaths')"
      :error="categoryPrefillValidationErrors.length > 0"
      :error-message="categoryPrefillValidationErrors[0] || ''"
    />
    <q-banner
      v-if="categoryPrefillValidationErrors.length"
      class="bg-warning text-dark rounded-borders q-mb-sm"
      dense
    >
      <div class="text-weight-medium q-mb-xs">{{ t('settings.inventory.categoryPrefillIssues') }}</div>
      <div v-for="error in categoryPrefillValidationErrors" :key="error" class="text-caption">• {{ error }}</div>
    </q-banner>
    <q-banner class="bg-grey-2 text-dark rounded-borders q-mb-sm" dense>
      <div class="text-weight-medium q-mb-xs">{{ t('settings.inventory.categoryPrefillLocalizedPreview') }}</div>
      <div v-for="line in localizedCategoryPrefillPreviewLines" :key="line" class="text-caption">• {{ line }}</div>
    </q-banner>
    <div class="row q-gutter-sm q-mb-md">
      <q-btn color="secondary" :label="t('settings.inventory.resetCategoryDefaults')" @click="resetCategoryPrefillToDefaults" />
      <q-btn
        color="positive"
        :label="t('settings.inventory.saveCategoryPrefill')"
        unelevated
        :disable="!canSaveCategoryPrefill"
        @click="saveCategoryPrefill"
      />
    </div>
  </q-card>
</template>

<script setup>
import ProductModelField from '../ProductModelField.vue'
import CategoryModelsCard from './CategoryModelsCard.vue'
// Settings > Inventory: location types, category prefill and product defaults.
import { computed, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../../stores/inventory'
import {
  DEFAULT_BRAND_LINKS,
  DEFAULT_BRAND_MANUFACTURER_MAP,
  DEFAULT_BRAND_OPTIONS,
  DEFAULT_CATEGORY_PREFILL_PATHS,
  DEFAULT_LOCATION_TYPES,
  DEFAULT_MANUFACTURER_LINKS,
  DEFAULT_MANUFACTURER_OPTIONS,
  useSettingsStore,
} from '../../stores/settings'
import { useCompactGrid } from '../../composables/useCompactGrid'
import { translatePrefillCategoryLine } from '../../i18n/prefillContent'

const $q = useQuasar()
const { t } = useI18n()

// The 3D model a whole product type is drawn with.
const modelType = ref('equipment')
const modelTypeOptions = computed(() => [
  { label: t('inventory.productTypeEquipment'), value: 'equipment' },
  { label: t('inventory.productTypeAccessory'), value: 'accessory' },
  { label: t('inventory.productTypeConsumable'), value: 'consumable' },
  { label: t('inventory.productTypeCase'), value: 'case' },
  { label: t('inventory.productTypeBundle'), value: 'bundle' },
])
const compactGrid = useCompactGrid(1024)

const inventoryStore = useInventoryStore()

const settingsStore = useSettingsStore()

const locationTypeInput = ref('')
const locationTypeDraft = ref([...DEFAULT_LOCATION_TYPES])
const brandOptionInput = ref('')
const manufacturerOptionInput = ref('')
const brandOptionsDraft = ref([...DEFAULT_BRAND_OPTIONS])
const manufacturerOptionsDraft = ref([...DEFAULT_MANUFACTURER_OPTIONS])
const defaultBrandDraft = ref(DEFAULT_BRAND_OPTIONS[0])
const defaultManufacturerDraft = ref(DEFAULT_MANUFACTURER_OPTIONS[0])
const brandManufacturerMapDraft = ref({ ...DEFAULT_BRAND_MANUFACTURER_MAP })
const brandLinksDraft = ref({ ...DEFAULT_BRAND_LINKS })
const manufacturerLinksDraft = ref({ ...DEFAULT_MANUFACTURER_LINKS })
const categoryPrefillDraftText = ref('')

const productDefaultsValidationErrors = computed(() => {
  const errors = []
  if (!brandOptionsDraft.value.length) {
    errors.push(t('settings.inventory.brandOptionsCannotBeEmpty'))
  }
  if (!manufacturerOptionsDraft.value.length) {
    errors.push(t('settings.inventory.manufacturerOptionsCannotBeEmpty'))
  }

  const defaultBrand = String(defaultBrandDraft.value || '').trim().toLowerCase()
  const defaultManufacturer = String(defaultManufacturerDraft.value || '').trim().toLowerCase()
  const brands = brandOptionsDraft.value.map(option => String(option || '').trim().toLowerCase())
  const manufacturers = manufacturerOptionsDraft.value.map(option => String(option || '').trim().toLowerCase())

  if (!defaultBrand) {
    errors.push(t('settings.inventory.defaultBrandRequired'))
  } else if (!brands.includes(defaultBrand)) {
    errors.push(t('settings.inventory.defaultBrandMustExist'))
  }

  if (!defaultManufacturer) {
    errors.push(t('settings.inventory.defaultManufacturerRequired'))
  } else if (!manufacturers.includes(defaultManufacturer)) {
    errors.push(t('settings.inventory.defaultManufacturerMustExist'))
  }

  return errors
})

const canSaveProductDefaults = computed(() => productDefaultsValidationErrors.value.length === 0)

const brandRows = computed(() => brandOptionsDraft.value.map(brand => ({ brand })))
const manufacturerRows = computed(() => manufacturerOptionsDraft.value.map(manufacturer => ({ manufacturer })))

const brandLinkColumns = [
  { name: 'brand', label: t('inventory.brand'), field: 'brand', align: 'left' },
  { name: 'manufacturer', label: t('settings.inventory.preferredManufacturer'), field: 'manufacturer', align: 'left' },
  { name: 'link', label: t('settings.inventory.brandLink'), field: 'link', align: 'left' },
]

const manufacturerLinkColumns = [
  { name: 'manufacturer', label: t('inventory.manufacturer'), field: 'manufacturer', align: 'left' },
  { name: 'link', label: t('settings.inventory.manufacturerLink'), field: 'link', align: 'left' },
]

const categoryPrefillValidationErrors = computed(() => {
  const errors = []
  const lines = String(categoryPrefillDraftText.value || '')
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean)

  if (!lines.length) {
    errors.push(t('settings.inventory.categoryPathRequired'))
    return errors
  }

  const malformed = []
  const duplicateLines = []
  const seen = new Set()

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]
    const parts = line.split('>').map(part => part.trim())
    const hasEmptySegment = parts.some(part => !part)
    if (hasEmptySegment) {
      malformed.push(i + 1)
      continue
    }

    const key = parts.map(part => part.toLowerCase()).join(' > ')
    if (seen.has(key)) {
      duplicateLines.push(i + 1)
      continue
    }
    seen.add(key)
  }

  if (malformed.length) {
    errors.push(t('settings.inventory.categoryMalformedLines', { lines: malformed.join(', ') }))
  }
  if (duplicateLines.length) {
    errors.push(t('settings.inventory.categoryDuplicateLines', { lines: duplicateLines.join(', ') }))
  }

  return errors
})

const canSaveCategoryPrefill = computed(() => categoryPrefillValidationErrors.value.length === 0)

const localizedCategoryPrefillPreviewLines = computed(() => {
  const lines = String(categoryPrefillDraftText.value || '')
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean)
  return lines.map(line => translatePrefillCategoryLine(line, t))
})

function addLocationType() {
  const value = String(locationTypeInput.value || '').trim().toLowerCase()
  if (!value) return
  if (!locationTypeDraft.value.includes(value)) {
    locationTypeDraft.value = [...locationTypeDraft.value, value]
  }
  locationTypeInput.value = ''
}

function removeLocationType(value) {
  locationTypeDraft.value = locationTypeDraft.value.filter(item => item !== value)
}

function resetLocationTypesToDefaults() {
  locationTypeDraft.value = [...DEFAULT_LOCATION_TYPES]
}

async function saveLocationTypes() {
  try {
    const saved = await settingsStore.updateLocationTypes(locationTypeDraft.value)
    locationTypeDraft.value = [...saved]
    inventoryStore.locationTypes = [...saved]
    $q.notify({ type: 'positive', message: t('settings.inventory.locationTypesUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.inventory.failedUpdateLocationTypes') })
  }
}

function addBrandOption() {
  const value = String(brandOptionInput.value || '').trim()
  if (!value) return
  const exists = brandOptionsDraft.value.some(option => option.toLowerCase() === value.toLowerCase())
  if (!exists) {
    brandOptionsDraft.value = [...brandOptionsDraft.value, value]
  }
  if (!defaultBrandDraft.value) {
    defaultBrandDraft.value = value
  }
  brandOptionInput.value = ''
}

function removeBrandOption(value) {
  brandOptionsDraft.value = brandOptionsDraft.value.filter(item => item !== value)
  if (brandManufacturerMapDraft.value[value]) {
    const nextMap = { ...brandManufacturerMapDraft.value }
    delete nextMap[value]
    brandManufacturerMapDraft.value = nextMap
  }
  if (brandLinksDraft.value[value]) {
    const nextLinks = { ...brandLinksDraft.value }
    delete nextLinks[value]
    brandLinksDraft.value = nextLinks
  }
  if (!brandOptionsDraft.value.some(item => item === defaultBrandDraft.value)) {
    defaultBrandDraft.value = brandOptionsDraft.value[0] || null
  }
}

function addManufacturerOption() {
  const value = String(manufacturerOptionInput.value || '').trim()
  if (!value) return
  const exists = manufacturerOptionsDraft.value.some(option => option.toLowerCase() === value.toLowerCase())
  if (!exists) {
    manufacturerOptionsDraft.value = [...manufacturerOptionsDraft.value, value]
  }
  if (!defaultManufacturerDraft.value) {
    defaultManufacturerDraft.value = value
  }
  manufacturerOptionInput.value = ''
}

function removeManufacturerOption(value) {
  manufacturerOptionsDraft.value = manufacturerOptionsDraft.value.filter(item => item !== value)
  if (manufacturerLinksDraft.value[value]) {
    const nextLinks = { ...manufacturerLinksDraft.value }
    delete nextLinks[value]
    manufacturerLinksDraft.value = nextLinks
  }
  const nextMap = { ...brandManufacturerMapDraft.value }
  let changed = false
  for (const [brand, manufacturer] of Object.entries(nextMap)) {
    if (manufacturer === value) {
      delete nextMap[brand]
      changed = true
    }
  }
  if (changed) {
    brandManufacturerMapDraft.value = nextMap
  }
  if (!manufacturerOptionsDraft.value.some(item => item === defaultManufacturerDraft.value)) {
    defaultManufacturerDraft.value = manufacturerOptionsDraft.value[0] || null
  }
}

function updateBrandManufacturerMap(brand, manufacturer) {
  const next = { ...brandManufacturerMapDraft.value }
  if (!manufacturer) {
    delete next[brand]
  } else {
    next[brand] = manufacturer
  }
  brandManufacturerMapDraft.value = next
}

function updateBrandLink(brand, value) {
  const next = { ...brandLinksDraft.value }
  const normalized = String(value || '').trim()
  if (!normalized) {
    delete next[brand]
  } else {
    next[brand] = normalized
  }
  brandLinksDraft.value = next
}

function updateManufacturerLink(manufacturer, value) {
  const next = { ...manufacturerLinksDraft.value }
  const normalized = String(value || '').trim()
  if (!normalized) {
    delete next[manufacturer]
  } else {
    next[manufacturer] = normalized
  }
  manufacturerLinksDraft.value = next
}

function categoryPathsToText(paths) {
  return (paths || []).map(path => path.join(' > ')).join('\n')
}

function textToCategoryPaths(text) {
  return String(text || '')
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean)
    .map(line => line.split('>').map(part => part.trim()).filter(Boolean))
    .filter(parts => parts.length)
}

function resetCategoryPrefillToDefaults() {
  categoryPrefillDraftText.value = categoryPathsToText(DEFAULT_CATEGORY_PREFILL_PATHS)
}

async function saveCategoryPrefill() {
  if (!canSaveCategoryPrefill.value) {
    $q.notify({ type: 'warning', message: t('settings.inventory.fixCategoryPrefillValidation') })
    return
  }
  try {
    const paths = textToCategoryPaths(categoryPrefillDraftText.value)
    const saved = await settingsStore.updateCategoryPrefillPaths(paths)
    categoryPrefillDraftText.value = categoryPathsToText(saved)
    $q.notify({ type: 'positive', message: t('settings.inventory.categoryPrefillUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.inventory.failedCategoryPrefillUpdate') })
  }
}

async function saveProductDefaults() {
  if (!canSaveProductDefaults.value) {
    $q.notify({ type: 'warning', message: t('settings.inventory.fixProductDefaultsValidation') })
    return
  }
  try {
    const saved = await settingsStore.updateProductDefaults({
      brand_options: brandOptionsDraft.value,
      manufacturer_options: manufacturerOptionsDraft.value,
      default_brand: defaultBrandDraft.value,
      default_manufacturer: defaultManufacturerDraft.value,
      brand_manufacturer_map: brandManufacturerMapDraft.value,
      brand_links: brandLinksDraft.value,
      manufacturer_links: manufacturerLinksDraft.value,
    })
    brandOptionsDraft.value = [...saved.brand_options]
    manufacturerOptionsDraft.value = [...saved.manufacturer_options]
    defaultBrandDraft.value = saved.default_brand
    defaultManufacturerDraft.value = saved.default_manufacturer
    brandManufacturerMapDraft.value = { ...(saved.brand_manufacturer_map || {}) }
    brandLinksDraft.value = { ...(saved.brand_links || {}) }
    manufacturerLinksDraft.value = { ...(saved.manufacturer_links || {}) }
    $q.notify({ type: 'positive', message: t('settings.inventory.productDefaultsUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.inventory.failedUpdateProductDefaults') })
  }
}

function resetProductDefaultsToDefaults() {
  brandOptionsDraft.value = [...DEFAULT_BRAND_OPTIONS]
  manufacturerOptionsDraft.value = [...DEFAULT_MANUFACTURER_OPTIONS]
  defaultBrandDraft.value = DEFAULT_BRAND_OPTIONS[0] || null
  defaultManufacturerDraft.value = DEFAULT_MANUFACTURER_OPTIONS[0] || null
  brandManufacturerMapDraft.value = { ...DEFAULT_BRAND_MANUFACTURER_MAP }
  brandLinksDraft.value = { ...DEFAULT_BRAND_LINKS }
  manufacturerLinksDraft.value = { ...DEFAULT_MANUFACTURER_LINKS }
}

onMounted(async () => {
  await Promise.allSettled([
    inventoryStore.fetchAll(),
    settingsStore.fetchLocationTypes(),
    settingsStore.fetchCategoryPrefillPaths(),
    settingsStore.fetchProductDefaults(),
  ])
  locationTypeDraft.value = [...settingsStore.locationTypes]
  brandOptionsDraft.value = [...settingsStore.brandOptions]
  manufacturerOptionsDraft.value = [...settingsStore.manufacturerOptions]
  defaultBrandDraft.value = settingsStore.defaultBrand
  defaultManufacturerDraft.value = settingsStore.defaultManufacturer
  brandManufacturerMapDraft.value = { ...(settingsStore.brandManufacturerMap || {}) }
  brandLinksDraft.value = { ...(settingsStore.brandLinks || {}) }
  manufacturerLinksDraft.value = { ...(settingsStore.manufacturerLinks || {}) }
  categoryPrefillDraftText.value = categoryPathsToText(settingsStore.categoryPrefillPaths)
})
</script>

<template>
  <div>
        <div class="row q-col-gutter-sm q-mb-sm">
          <div :class="compact ? 'col-12' : 'col-12 col-md-3'">
            <q-input
              v-model="requirementProductSearch"
              :label="t('jobs.searchProducts')"
              outlined
              dense
              clearable
            >
              <template #prepend>
                <q-icon name="search" />
              </template>
            </q-input>
          </div>
          <div :class="compact ? 'col-12 col-sm-6' : 'col-12 col-md-2'">
            <q-select
              v-model="requirementCategoryFilter"
              :options="requirementCategoryFilterOptions"
              :label="t('jobs.categoryFilter')"
              outlined
              dense
              clearable
              emit-value
              map-options
            />
          </div>
          <div :class="compact ? 'col-12 col-sm-6' : 'col-12 col-md-2'">
            <q-select
              v-model="requirementBrandFilter"
              :options="requirementBrandFilterOptions"
              :label="t('jobs.brandFilter')"
              outlined
              dense
              clearable
              emit-value
              map-options
            />
          </div>
          <div :class="compact ? 'col-12 col-sm-6' : 'col-12 col-md-2'">
            <q-select
              v-model="requirementManufacturerFilter"
              :options="requirementManufacturerFilterOptions"
              :label="t('jobs.manufacturerFilter')"
              outlined
              dense
              clearable
              emit-value
              map-options
            />
          </div>
          <div :class="compact ? 'col-12 col-sm-6' : 'col-12 col-md-1'">
            <q-select
              v-model="requirementTypeFilter"
              :options="requirementTypeFilterOptions"
              :label="t('jobs.typeFilter')"
              outlined
              dense
              clearable
              emit-value
              map-options
            />
          </div>
          <div :class="compact ? 'col-12 col-sm-6' : 'col-12 col-md-2'">
            <q-select
              v-model="requirementSort"
              :options="requirementSortOptions"
              :label="t('jobs.sort')"
              outlined
              dense
              emit-value
              map-options
            />
          </div>
        </div>

        <slot name="help" />

        <q-list v-if="requirementCategoryGroups.length" bordered separator class="rounded-borders">
          <q-expansion-item
            v-for="group in requirementCategoryGroups"
            :key="group.key"
            :label="`${group.label} (${group.subtreeCount})`"
            :default-opened="group.depth === 0 || !!requirementProductSearch"
            expand-separator
            dense
            :header-style="{ paddingLeft: `${Math.min(group.depth * 14, 56)}px` }"
          >
            <div class="q-pa-sm">
              <div v-if="!group.products.length && !group.subtreeCount" class="text-caption text-grey-6 q-mb-sm">
                {{ t('jobs.noProductsInCategory') }}
              </div>
              <div v-for="product in group.products" :key="product.id">
                <slot name="product" :product="product" />
              </div>
            </div>
          </q-expansion-item>
        </q-list>
        <EcEmptyState v-else :text="emptyLabel || t('jobs.noRequirements')" dense />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import { useInventoryStore } from '../stores/inventory'
import { useStockLevels } from '../composables/useStockLevels'
import { useProductHelpers } from '../utils/product-picker'
import { translateCategory } from '../utils/translate-helpers'

// The product filter used to add products to a job, a transfer or a stocktake: search, category,
// brand, manufacturer and type filters, a sort, and the products grouped under the category tree.
// What is shown for each product is up to the parent (the "product" slot).
const props = defineProps({
  products: { type: Array, default: () => [] },
  emptyLabel: { type: String, default: '' },
  // Stack the filters (search on its own row, the dropdowns two per row) for a narrow dialog.
  compact: Boolean,
})

const { t } = useI18n()
const inventoryStore = useInventoryStore()
const { productCategoryPath, compareProducts } = useProductHelpers(inventoryStore, t)
const requirementSourceProducts = computed(() => props.products)

const requirementProductSearch = ref('')
const requirementCategoryFilter = ref(null)
const requirementBrandFilter = ref(null)
const requirementManufacturerFilter = ref(null)
const requirementTypeFilter = ref(null)
const requirementSort = ref('category_name')
useStockLevels(() => requirementSort.value === 'location')
const requirementSortOptions = computed(() => [
  { label: t('jobs.sortCategoryThenName'), value: 'category_name' },
  { label: t('jobs.sortName'), value: 'name' },
  { label: t('jobs.sortSku'), value: 'sku' },
  { label: t('jobs.sortInStoreFirst'), value: 'in_store' },
  { label: t('jobs.sortByLocation'), value: 'location' },
])

const requirementTypeFilterOptions = computed(() => [
  { label: t('jobs.typeEquipment'), value: 'equipment' },
  { label: t('jobs.typeAccessory'), value: 'accessory' },
  { label: t('jobs.typeConsumable'), value: 'consumable' },
  { label: t('jobs.typeCase'), value: 'case' },
])
const requirementBrandFilterOptions = computed(() => {
  const unique = Array.from(new Set(requirementSourceProducts.value.map(product => String(product.brand || '').trim()).filter(Boolean)))
  return unique.sort((a, b) => a.localeCompare(b)).map(value => ({ label: value, value }))
})

const requirementManufacturerFilterOptions = computed(() => {
  const unique = Array.from(new Set(requirementSourceProducts.value.map(product => String(product.manufacturer || '').trim()).filter(Boolean)))
  return unique.sort((a, b) => a.localeCompare(b)).map(value => ({ label: value, value }))
})

const requirementCategoryFilterOptions = computed(() => {
  const unique = Array.from(new Set(requirementSourceProducts.value.map(product => productCategoryPath(product))))
  return unique.sort((a, b) => a.localeCompare(b)).map(value => ({ label: value, value }))
})

const filteredRequirementProducts = computed(() => {
  const term = String(requirementProductSearch.value || '').trim().toLowerCase()
  const categoryFilter = requirementCategoryFilter.value
  const brandFilter = requirementBrandFilter.value
  const manufacturerFilter = requirementManufacturerFilter.value
  const typeFilter = requirementTypeFilter.value

  const filtered = requirementSourceProducts.value.filter((product) => {
    if (categoryFilter && productCategoryPath(product) !== categoryFilter) return false
    if (brandFilter && String(product.brand || '').trim() !== brandFilter) return false
    if (manufacturerFilter && String(product.manufacturer || '').trim() !== manufacturerFilter) return false
    if (typeFilter && product.product_type !== typeFilter) return false
    if (!term) return true
    return [
      product.sku,
      product.name,
      product.brand,
      product.manufacturer,
      productCategoryPath(product),
      product.product_type,
    ]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(term))
  })

  return [...filtered].sort((a, b) => compareProducts(a, b, requirementSort.value))
})

const requirementCategoryGroups = computed(() => {
  const byCategoryId = new Map()
  const uncategorized = []

  for (const product of filteredRequirementProducts.value) {
    const categoryId = Number(product.category_id || 0)
    if (!categoryId) {
      uncategorized.push(product)
      continue
    }
    if (!byCategoryId.has(categoryId)) byCategoryId.set(categoryId, [])
    byCategoryId.get(categoryId).push(product)
  }

  for (const products of byCategoryId.values()) {
    products.sort((a, b) => compareProducts(a, b, requirementSort.value))
  }
  uncategorized.sort((a, b) => compareProducts(a, b, requirementSort.value))

  const groups = []
  const hasCategoryTree = Array.isArray(inventoryStore.categoryTree) && inventoryStore.categoryTree.length > 0

  if (hasCategoryTree) {
    const countDescendants = (node) => {
      const directProducts = (byCategoryId.get(node.id) || []).length
      const childCount = (node.children || []).reduce((sum, child) => sum + countDescendants(child), 0)
      return directProducts + childCount
    }

    const traverse = (nodes, depth = 0, pathPrefix = '') => {
      for (const node of nodes || []) {
        const nodeName = node?.name ? translateCategory(node, t) : t('jobs.uncategorized')
        const labelPath = pathPrefix ? `${pathPrefix} / ${nodeName}` : nodeName
        const directProducts = byCategoryId.get(node.id) || []

        let descendantCount = directProducts.length
        for (const child of node.children || []) {
          descendantCount += countDescendants(child)
        }

        if (descendantCount > 0) {
          groups.push({
            key: `cat-${node.id}`,
            label: labelPath,
            depth,
            products: directProducts,
            subtreeCount: descendantCount,
          })
        }

        traverse(node.children || [], depth + 1, labelPath)
      }
    }

    traverse(inventoryStore.categoryTree)
  } else {
    const fallbackGrouped = new Map()
    for (const product of filteredRequirementProducts.value) {
      const key = productCategoryPath(product)
      if (!fallbackGrouped.has(key)) fallbackGrouped.set(key, [])
      fallbackGrouped.get(key).push(product)
    }
    for (const [label, products] of [...fallbackGrouped.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
      groups.push({ key: label, label, depth: 0, products, subtreeCount: products.length })
    }
  }

  if (uncategorized.length) {
    groups.push({
      key: 'cat-uncategorized',
      label: t('jobs.uncategorized'),
      depth: 0,
      products: uncategorized,
      subtreeCount: uncategorized.length,
    })
  }

  return groups
})
</script>

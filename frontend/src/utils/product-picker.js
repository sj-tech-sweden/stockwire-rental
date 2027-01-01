import { computed } from 'vue'
import { isBulkProduct } from './bulk-stock'
import { translateCategory, translatePrefillCategoryLine } from './translate-helpers'

// How many are in store: devices, or units on the shelf of a product counted by quantity.
const inStore = product => Number((isBulkProduct(product) ? product.on_hand_quantity : product.in_store_devices) || 0)

// Category path, location path and ordering of products, shared by the product picker and the
// dialogs that list the picked products (job requirements, transfers, stocktake).
export function useProductHelpers(inventoryStore, t) {
  const categoryById = computed(() => {
    const map = new Map()
    for (const category of inventoryStore.categories || []) map.set(category.id, category)
    return map
  })

  function productCategoryPath(product) {
    if (!product) return t('jobs.uncategorized')
    const categoryId = Number(product.category_id || 0)
    if (categoryId > 0 && categoryById.value.size) {
      const names = []
      let current = categoryById.value.get(categoryId)
      let guard = 0
      while (current && guard < 20) {
        names.unshift(translateCategory(current, t))
        current = current.parent_id ? categoryById.value.get(current.parent_id) : null
        guard += 1
      }
      if (names.length) return names.join(' / ')
    }
    return translatePrefillCategoryLine(product.category, t) || t('jobs.uncategorized')
  }

  function productLocationPath(product) {
    const zoneIds = isBulkProduct(product)
      ? (inventoryStore.stockLevels || []).filter(level => level.product_id === product.id && level.on_hand > 0).map(level => level.zone_id)
      : [...new Set((inventoryStore.devices || []).filter(d => d.product_id === product.id && d.location_zone_id).map(d => d.location_zone_id))]
    if (zoneIds.length === 0) return ''
    const zones = (inventoryStore.zones || []).filter(z => zoneIds.includes(z.id))
    if (zones.length === 0) return ''
    const zonePaths = zones.map(zone => {
      const parts = []
      let current = zone
      while (current) {
        parts.unshift(current.code || current.name || '')
        current = (inventoryStore.zones || []).find(z => z.id === current.parent_id)
      }
      return parts.join('/')
    })
    return [...new Set(zonePaths)].sort()[0] || ''
  }

  function compareProducts(a, b, sortMode) {
    const categoryA = productCategoryPath(a)
    const categoryB = productCategoryPath(b)
    const nameA = String(a.name || '').toLowerCase()
    const nameB = String(b.name || '').toLowerCase()
    const skuA = String(a.sku || '').toLowerCase()
    const skuB = String(b.sku || '').toLowerCase()

    if (sortMode === 'name') return nameA.localeCompare(nameB)
    if (sortMode === 'sku') return skuA.localeCompare(skuB)
    if (sortMode === 'in_store') {
      const inStoreDiff = inStore(b) - inStore(a)
      if (inStoreDiff !== 0) return inStoreDiff
      return nameA.localeCompare(nameB)
    }
    if (sortMode === 'location') {
      const locA = productLocationPath(a)
      const locB = productLocationPath(b)
      const locCompare = locA.localeCompare(locB)
      if (locCompare !== 0) return locCompare
      return nameA.localeCompare(nameB)
    }

    const categoryCompare = categoryA.localeCompare(categoryB)
    if (categoryCompare !== 0) return categoryCompare
    return nameA.localeCompare(nameB)
  }


  return { categoryById, productCategoryPath, productLocationPath, compareProducts }
}

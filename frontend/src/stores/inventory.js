import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '../boot/axios'
import {
  changeHeaders,
  newChangeId,
  cacheSnapshot,
  isOnline,
  listQueuedMutations,
  queueMutation,
  readSnapshot,
  realId,
} from '../services/offline/orbitSync'
import { withAutoSaveMeta } from '../services/autosave/meta'
import { fetchAllPages } from '../utils/fetch-all-pages'
import { buildCategoryTree, moveInList, moveZoneInList, withDescendants } from '../utils/categories'
import { mergeById } from '../utils/merge-by-id'
import { applyStockChangeLocally } from '../utils/bulk-stock'
import { useCrewStore } from './crew'
import { useProductModelsStore } from './productModels'

// The fixed list of device statuses. Keep it in step with DeviceStatus in
// backend/app/domain/inventory/device_status.py, which also holds the changes
// allowed between them.
export const DEVICE_STATUSES = [
  { label: 'Available', value: 'available', tone: 'success', labelKey: 'inventory.deviceStatusAvailable' },
  { label: 'Reserved', value: 'reserved', tone: 'warning', labelKey: 'inventory.deviceStatusReserved' },
  { label: 'In Use', value: 'in_use', tone: 'info', labelKey: 'inventory.deviceStatusInUse', scanOnly: true },
  { label: 'In transit', value: 'in_transit', tone: 'info', labelKey: 'inventory.deviceStatusInTransit', scanOnly: true },
  { label: 'Maintenance', value: 'maintenance', tone: 'danger', labelKey: 'inventory.deviceStatusMaintenance' },
  { label: 'Quarantine', value: 'quarantine', tone: 'warning', labelKey: 'inventory.deviceStatusQuarantine' },
  { label: 'Missing', value: 'missing', tone: 'danger', labelKey: 'inventory.deviceStatusMissing' },
  { label: 'Retired', value: 'retired', tone: 'neutral', labelKey: 'inventory.deviceStatusRetired' },
  { label: 'Sold', value: 'sold', tone: 'neutral', labelKey: 'inventory.deviceStatusSold' },
]

// Statuses a person can pick by hand. In use is set only by scanning a device
// out to a job, and in transit only by packing a transfer, so the server refuses
// both from a form.
export const MANUAL_DEVICE_STATUSES = DEVICE_STATUSES.filter(item => !item.scanOnly)

export const useInventoryStore = defineStore('inventory', () => {
  const products = ref([])
  const devices = ref([])
  const zones = ref([])
  const zoneTree = ref([])
  // [{ product_id, zone_id, on_hand }]: where counted (bulk) products are. Only labels need it, so they fetch it.
  const stockLevels = ref([])
  const maintenances = ref([])
  const schedules = ref([])
  const defectReports = ref([])
  const auditLogs = ref([])
  const checkedOutDevices = ref([])
  const locationTypes = ref(['rack', 'shelf', 'bin', 'pallet', 'stage', 'truck', 'warehouse', 'workshop', 'floor', 'stairs', 'elevator'])
  const categories = ref([])
  const categoryTree = ref([])
  const categoryById = computed(() => new Map(categories.value.map(category => [category.id, category])))
  const loading = ref(false)
  const fetchSource = ref('none')

  // True once the collections hold real data, from a live fetchAll or a
  // restored snapshot. Before that they are the empty initial arrays.
  let hydrated = false

  async function persistFetchAllSnapshot() {
    await ensureHydrated()
    await cacheSnapshot('inventory.fetchAll', {
      products: products.value,
      devices: devices.value,
      zones: zones.value,
      zoneTree: zoneTree.value,
      categories: categories.value,
      categoryTree: categoryTree.value,
      maintenances: maintenances.value,
      schedules: schedules.value,
      locationTypes: locationTypes.value,
      defectReports: defectReports.value,
    })
  }

  // A fetch or change made before the inventory was loaded this session (a
  // maintenance or defect fetch, a realtime refresh, an offline edit) must be
  // applied on top of the cached collections. Otherwise the snapshot is saved
  // with empty or one-row lists, and a later failed fetchAll restores an empty
  // product list. Rows already in memory win over cached copies.
  async function ensureHydrated() {
    if (hydrated) return
    const cached = await readSnapshot('inventory.fetchAll')
    // A live fetchAll may have finished while the snapshot was being read.
    if (hydrated) return
    hydrated = true
    if (!cached || typeof cached !== 'object') return
    products.value = mergeById(cached.products, products.value)
    devices.value = mergeById(cached.devices, devices.value)
    zones.value = mergeById(cached.zones, zones.value)
    zoneTree.value = mergeById(cached.zoneTree, zoneTree.value)
    categories.value = mergeById(cached.categories, categories.value)
    categoryTree.value = mergeById(cached.categoryTree, categoryTree.value)
    maintenances.value = mergeById(cached.maintenances, maintenances.value)
    schedules.value = mergeById(cached.schedules, schedules.value)
    defectReports.value = mergeById(cached.defectReports, defectReports.value)
    if (Array.isArray(cached.locationTypes) && cached.locationTypes.length) {
      locationTypes.value = cached.locationTypes
    }
  }

  async function restoreFetchAllSnapshot() {
    const cached = await readSnapshot('inventory.fetchAll')
    if (!cached || typeof cached !== 'object') {
      return false
    }
    products.value = Array.isArray(cached.products) ? cached.products : []
    devices.value = Array.isArray(cached.devices) ? cached.devices : []
    zones.value = Array.isArray(cached.zones) ? cached.zones : []
    zoneTree.value = Array.isArray(cached.zoneTree) ? cached.zoneTree : []
    categories.value = Array.isArray(cached.categories) ? cached.categories : []
    categoryTree.value = Array.isArray(cached.categoryTree) ? cached.categoryTree : []
    maintenances.value = Array.isArray(cached.maintenances) ? cached.maintenances : []
    schedules.value = Array.isArray(cached.schedules) ? cached.schedules : []
    defectReports.value = Array.isArray(cached.defectReports) ? cached.defectReports : defectReports.value
    locationTypes.value = Array.isArray(cached.locationTypes) && cached.locationTypes.length
      ? cached.locationTypes
      : locationTypes.value
    hydrated = true
    return true
  }

  async function fetchStockLevels() {
    try {
      const { data } = await api.get('/api/v1/inventory/stock-levels')
      stockLevels.value = Array.isArray(data) ? data : []
      await cacheSnapshot('inventory.stockLevels', stockLevels.value)
    } catch {
      // Offline, the last known ones are better than none.
      const cached = await readSnapshot('inventory.stockLevels')
      if (Array.isArray(cached) && !stockLevels.value.length) stockLevels.value = cached
    }
  }

  async function fetchAll() {
    loading.value = true
    try {
      let results
      try {
        results = await Promise.all([
          fetchAllPages('/api/v1/inventory/products'),
          fetchAllPages('/api/v1/inventory/devices'),
          api.get('/api/v1/inventory/zones'),
          api.get('/api/v1/inventory/zones/tree'),
          api.get('/api/v1/inventory/categories'),
          api.get('/api/v1/inventory/categories/tree'),
          api.get('/api/v1/settings/location-types'),
          api.get('/api/v1/inventory/maintenance'),
          api.get('/api/v1/inventory/maintenance-schedules'),
        ])
      } catch (error) {
        // One failed request (a network blip, a timeout, a restarting backend)
        // must not swap the list on screen for an older snapshot: what is
        // already loaded is at least as fresh.
        if (hydrated) {
          fetchSource.value = 'snapshot'
          return
        }
        const restored = await restoreFetchAllSnapshot()
        if (restored) {
          fetchSource.value = 'snapshot'
          return
        }
        throw error
      }
      const [productsAll, devicesAll, zonesRes, zoneTreeRes, categoriesRes, categoryTreeRes, locationTypesRes, maintenanceRes, schedulesRes] = results
      const zonesData = Array.isArray(zonesRes?.data) ? zonesRes.data : []
      const zoneTreeData = Array.isArray(zoneTreeRes?.data) ? zoneTreeRes.data : []
      const categoriesData = Array.isArray(categoriesRes?.data) ? categoriesRes.data : []
      const categoryTreeData = Array.isArray(categoryTreeRes?.data) ? categoryTreeRes.data : []
      const locationTypesData = locationTypesRes?.data
      const maintenanceData = Array.isArray(maintenanceRes?.data) ? maintenanceRes.data : []
      const schedulesData = Array.isArray(schedulesRes?.data) ? schedulesRes.data : []
      products.value = productsAll
      devices.value = devicesAll
      zones.value = zonesData
      zoneTree.value = zoneTreeData.length ? zoneTreeData : zonesData
      categories.value = categoriesData
      categoryTree.value = categoryTreeData.length ? categoryTreeData : buildCategoryTree(categoriesData)
      maintenances.value = maintenanceData
      schedules.value = schedulesData
      if (Array.isArray(locationTypesData?.options) && locationTypesData.options.length) {
        locationTypes.value = locationTypesData.options
      }
      hydrated = true
      fetchSource.value = 'live'
      try {
        await persistFetchAllSnapshot()
      } catch {
        // A failed cache write (storage full, private mode) must not replace
        // the live data that was just loaded.
      }
    } finally {
      loading.value = false
    }
  }

  async function fetchCategories() {
    await ensureHydrated()
    const [categoriesRes, categoryTreeRes] = await Promise.all([
      api.get('/api/v1/inventory/categories'),
      api.get('/api/v1/inventory/categories/tree'),
    ])
    const categoriesData = Array.isArray(categoriesRes?.data) ? categoriesRes.data : []
    const categoryTreeData = Array.isArray(categoryTreeRes?.data) ? categoryTreeRes.data : []
    categories.value = categoriesData
    categoryTree.value = categoryTreeData.length ? categoryTreeData : buildCategoryTree(categoriesData)
    await persistFetchAllSnapshot()
    return categories.value
  }

  // Without paths, the suggestions saved in Settings > Inventory are created.
  async function prefillCategories(paths = null) {
    await api.post('/api/v1/inventory/categories/prefill', paths ? { paths } : undefined)
    const productModels = useProductModelsStore() // new suggested categories come with a 3D model
    await Promise.all([fetchCategories(), productModels.loaded ? productModels.fetchAll() : null])
  }

  function setCategories(list) {
    categories.value = list
    categoryTree.value = buildCategoryTree(list)
  }

  async function createCategory(payload) {
    await ensureHydrated()
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), translations: {}, ...payload, _offline_queued: true }
      setCategories([...categories.value, optimistic])
      await queueMutation({ method: 'post', url: '/api/v1/inventory/categories', data: payload, clientTempId: optimistic.id })
      await persistFetchAllSnapshot()
      return optimistic
    }
    const { data } = await api.post('/api/v1/inventory/categories', payload)
    await fetchCategories()
    return data
  }

  async function updateCategory(id, payload) {
    await ensureHydrated()
    // Products hold a copy of the name.
    const oldName = categoryById.value.get(id)?.name
    const renameOnProducts = () => {
      if (!payload.name || payload.name === oldName) return
      products.value = products.value.map(product => (
        product.category_id === id && product.category === oldName ? { ...product, category: payload.name } : product
      ))
    }
    if (!isOnline()) {
      renameOnProducts()
      setCategories(categories.value.map(item => (item.id === id ? { ...item, ...payload, _offline_queued: true } : item)))
      await queueMutation({ method: 'put', url: `/api/v1/inventory/categories/${id}`, data: payload })
      await persistFetchAllSnapshot()
      return categories.value.find(item => item.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/inventory/categories/${id}`, payload)
    renameOnProducts()
    await fetchCategories()
    return data
  }

  // Also deletes the categories in it. The server refuses while products use any of them.
  async function deleteCategory(id) {
    await ensureHydrated()
    const url = `/api/v1/inventory/categories/${id}`
    const params = { include_children: true }
    if (!isOnline()) {
      const gone = withDescendants(categories.value, id)
      setCategories(categories.value.filter(item => !gone.has(item.id)))
      await queueMutation({ method: 'delete', url, params })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(url, { params })
    await fetchCategories()
  }

  // names: { sv: 'Högtalare' }
  async function saveCategoryTranslations(id, names) {
    await ensureHydrated()
    const url = `/api/v1/inventory/categories/${id}/translations`
    const requests = Object.entries(names).map(([locale, name]) => ({ locale, name }))
    if (!requests.length) return
    if (!isOnline()) {
      setCategories(categories.value.map(item => (
        item.id === id ? { ...item, translations: { ...item.translations, ...names }, _offline_queued: true } : item
      )))
      for (const data of requests) await queueMutation({ method: 'post', url, data })
      await persistFetchAllSnapshot()
      return
    }
    try {
      for (const data of requests) await api.post(url, data)
    } finally {
      await fetchCategories()
    }
  }

  async function moveCategory(id, payload) {
    await ensureHydrated()
    const url = `/api/v1/inventory/categories/${id}/move`
    if (!isOnline()) {
      setCategories(moveInList(categories.value, id, payload))
      await queueMutation({ method: 'post', url, data: payload })
      await persistFetchAllSnapshot()
      return
    }
    await api.post(url, payload)
    await fetchCategories()
  }

  async function createProduct(payload) {
    await ensureHydrated()
    if (!isOnline()) {
      const tempId = -Date.now()
      const optimistic = { id: tempId, ...payload, _offline_queued: true }
      products.value = [...products.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/inventory/products', data: payload, clientTempId: tempId })
      await persistFetchAllSnapshot()
      return optimistic
    }
    const { data } = await api.post('/api/v1/inventory/products', payload)
    products.value = [...products.value, data]
    await persistFetchAllSnapshot()
    return data
  }

  async function updateProduct(id, payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      products.value = products.value.map(product => (product.id === id ? { ...product, ...payload, _offline_queued: true } : product))
      await queueMutation({ method: 'put', url: `/api/v1/inventory/products/${id}`, data: payload, headers: config.headers })
      await persistFetchAllSnapshot()
      return products.value.find(product => product.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/inventory/products/${id}`, payload, config)
    products.value = products.value.map(product => (product.id === id ? data : product))
    await persistFetchAllSnapshot()
    return data
  }

  // Clone an existing product as a new starting point: copy the definition + the
  // specs JSON, generate a fresh SKU (or use overrides), reset stock and clear
  // barcode / external linkage. Related rows (suppliers, accessories, components,
  // certifications) are intentionally not copied. Mirrors the backend
  // POST /api/v1/inventory/products/{id}/clone endpoint.
  async function cloneProduct(productId, overrides = {}) {
    await ensureHydrated()
    if (!isOnline()) {
      const source = products.value.find(p => p.id === productId)
      if (source) {
        const { id: _id, created_at: _c, total_devices: _t, in_store_devices: _i, on_site_devices: _o, damaged_devices: _d, on_hand_quantity: _oh, out_quantity: _oq, packed_quantity: _pq, eventory_packlists: _p, accessories: _a, components: _co, suppliers: _s, _offline_queued: _q, ...rest } = source
        const sku = overrides.sku || await generateProductSku('PRD-')
        const payload = {
          ...rest,
          name: overrides.name || `${source.name} (Copy)`,
          sku,
          eventory_available_qty: 0,
          barcode: null,
          external_source: null,
          external_reference: null,
        }
        return await createProduct(payload)
      }
    }
    const { data } = await api.post(`/api/v1/inventory/products/${productId}/clone`, overrides)
    products.value = [...products.value, data]
    await persistFetchAllSnapshot()
    return data
  }

  async function bulkUpdateProducts(ids, patch, { productModel } = {}) {
    await ensureHydrated()
    // productModel: the name of a 3D model, null to follow the category or type, left out to keep.
    const data = { ids, patch, ...(productModel === undefined ? {} : { product_model: { base_model: productModel } }) }
    const showModel = () => (productModel === undefined ? null : useProductModelsStore().choseForProducts(ids, productModel))
    if (!isOnline()) {
      await queueMutation({
        method: 'post',
        url: '/api/v1/inventory/products/bulk-update',
        data,
        conflictPolicy: 'lww',
      })
      const idSet = new Set((ids || []).map(id => Number(id)))
      const localPatch = { ...patch }
      if (patch.category_id != null) {
        const category = categories.value.find(c => Number(c.id) === Number(patch.category_id))
        if (category?.name) localPatch.category = category.name
      } else if ('category_id' in patch) {
        localPatch.category = null
      }
      products.value = products.value.map(product => (
        idSet.has(Number(product.id)) ? { ...product, ...localPatch } : product
      ))
      await persistFetchAllSnapshot()
      await showModel()
      return { updated: idSet.size, skipped: 0 }
    }
    const { data: result } = await api.post('/api/v1/inventory/products/bulk-update', data)
    await showModel()
    await fetchAll()
    return result
  }

  async function bulkDeleteProducts(ids, options = {}) {
    const { data } = await api.post('/api/v1/inventory/products/bulk-delete', { ids }, {
      params: {
        delete_linked_devices: !!options.deleteLinkedDevices,
      },
    })
    await fetchAll()
    return data
  }

  // Delete a single product. When the product still has linked devices the server
  // rejects the request (409) unless `deleteLinkedDevices` is set; callers should
  // confirm with the user before passing it.
  async function deleteProduct(id, options = {}) {
    await ensureHydrated()
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/inventory/products/${id}` })
      products.value = products.value.filter(p => p.id !== id)
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/inventory/products/${id}`, {
      params: { delete_linked_devices: !!options.deleteLinkedDevices },
    })
    await fetchAll()
  }

  async function fetchProductAccessories(productId) {
    const { data } = await api.get(`/api/v1/inventory/products/${productId}/accessories`)
    return Array.isArray(data) ? data : []
  }

  async function fetchProductComponents(productId) {
    const { data } = await api.get(`/api/v1/inventory/products/${productId}/components`)
    return Array.isArray(data) ? data : []
  }

  async function updateProductComponents(productId, items) {
    await ensureHydrated()
    if (!isOnline()) {
      products.value = products.value.map(product => (
        product.id === productId
          ? { ...product, components: Array.isArray(items) ? items : [], _offline_queued: true }
          : product
      ))
      if (Number(productId) > 0) {
        await queueMutation({ method: 'put', url: `/api/v1/inventory/products/${productId}/components`, data: { items } })
      }
      await persistFetchAllSnapshot()
      return Array.isArray(items) ? items : []
    }
    const { data } = await api.put(`/api/v1/inventory/products/${productId}/components`, { items })
    await fetchAll()
    return Array.isArray(data) ? data : []
  }

  async function updateProductAccessories(productId, items) {
    await ensureHydrated()
    if (!isOnline()) {
      products.value = products.value.map(product => (
        product.id === productId
          ? { ...product, accessories: Array.isArray(items) ? items : [], _offline_queued: true }
          : product
      ))
      if (Number(productId) > 0) {
        await queueMutation({ method: 'put', url: `/api/v1/inventory/products/${productId}/accessories`, data: { items } })
      }
      await persistFetchAllSnapshot()
      return Array.isArray(items) ? items : []
    }
    const { data } = await api.put(`/api/v1/inventory/products/${productId}/accessories`, { items })
    await fetchAll()
    return Array.isArray(data) ? data : []
  }

  async function createDevicesForProduct(productId, payload) {
    await ensureHydrated()
    const hasTempProductId = Number(realId(productId)) < 0
    if (!isOnline() || hasTempProductId) {
      const count = Math.max(Number(payload?.quantity || 1), 1)
      const selectedProduct = (products.value || []).find(item => item.id === productId) || null
      const normalizedPrefix = String(payload?.asset_tag_prefix || selectedProduct?.sku || 'ASSET').trim().toUpperCase().replace(/-+$/, '') || 'ASSET'
      const nextAssetTagNumber = payload?.auto_generate === false
        ? 0
        : getNextAssetTagNumberForPrefix(normalizedPrefix)
      const optimisticRows = Array.from({ length: count }).map((_, index) => ({
        id: -(Date.now() + index),
        product_id: productId,
        asset_tag: payload?.auto_generate === false
          ? (payload?.asset_tag || `OFFLINE-${Math.abs(productId)}-${index + 1}`)
          : `${normalizedPrefix}-${String(nextAssetTagNumber + index).padStart(3, '0')}`,
        status: payload?.status || 'available',
        condition: payload?.condition || 'good',
        location_zone_id: payload?.location_zone_id ?? null,
        _offline_queued: true,
      }))
      devices.value = [...devices.value, ...optimisticRows]
      await queueMutation({
        method: 'post',
        url: `/api/v1/inventory/products/${productId}/devices`,
        data: payload,
        clientTempIds: optimisticRows.map(row => row.id),
      })
      await persistFetchAllSnapshot()
      return optimisticRows
    }
    const { data } = await api.post(`/api/v1/inventory/products/${productId}/devices`, payload)
    await fetchAll()
    return data
  }

  function getNextAssetTagNumberForPrefix(prefix) {
    const normalizedPrefix = String(prefix || '').trim().toUpperCase().replace(/-+$/, '') || 'ASSET'
    const matcher = new RegExp(`^${normalizedPrefix.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}-(\\d+)$`, 'i')
    let maxNumber = 0

    for (const device of devices.value || []) {
      const tag = String(device?.asset_tag || '').trim()
      if (!tag) continue
      const matched = tag.match(matcher)
      if (!matched) continue
      maxNumber = Math.max(maxNumber, Number(matched[1] || 0))
    }

    return maxNumber + 1
  }

  async function createDevice(payload) {
    await ensureHydrated()
    const hasTempProductId = Number(realId(payload?.product_id)) < 0
    if (!isOnline() || hasTempProductId) {
      const optimistic = {
        id: -Date.now(),
        ...payload,
        _offline_queued: true,
      }
      devices.value = [...devices.value, optimistic]
      await queueMutation({
        method: 'post',
        url: '/api/v1/inventory/devices',
        data: payload,
        clientTempId: optimistic.id,
      })
      await persistFetchAllSnapshot()
      return optimistic
    }
    const { data } = await api.post('/api/v1/inventory/devices', payload)
    devices.value = [...devices.value, data]
    await persistFetchAllSnapshot()
    return data
  }

  async function updateDevice(id, payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      devices.value = devices.value.map(device => (device.id === id ? { ...device, ...payload, _offline_queued: true } : device))
      await queueMutation({ method: 'put', url: `/api/v1/inventory/devices/${id}`, data: payload, headers: config.headers })
      await persistFetchAllSnapshot()
      return devices.value.find(device => device.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/inventory/devices/${id}`, payload, config)
    devices.value = devices.value.map(device => (device.id === id ? data : device))
    await persistFetchAllSnapshot()
    return data
  }

  async function bulkUpdateDevices(ids, patch) {
    if (!isOnline()) {
      // Queued as one change and shown straight away; the server applies it when back online.
      const picked = new Set(ids)
      const moved = 'location_zone_id' in patch ? { map_x: null, map_y: null, map_rotation: null, map_z: null, map_on_device_id: null } : {} // a move puts it back in the middle
      devices.value = devices.value.map(device => (picked.has(device.id) ? { ...device, ...patch, ...moved, _offline_queued: true } : device))
      await queueMutation({ method: 'post', url: '/api/v1/inventory/devices/bulk-update', data: { ids, patch } })
      await persistFetchAllSnapshot()
      return { updated: ids.length, queued: true }
    }
    const { data } = await api.post('/api/v1/inventory/devices/bulk-update', { ids, patch })
    await fetchAll()
    return data
  }

  async function bulkDeleteDevices(ids) {
    const { data } = await api.post('/api/v1/inventory/devices/bulk-delete', { ids })
    await fetchAll()
    return data
  }

  async function deleteDevice(id) {
    await ensureHydrated()
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/inventory/devices/${id}` })
      devices.value = (devices.value || []).filter(d => d.id !== id)
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/inventory/devices/${id}`)
    await fetchAll()
  }

  async function fetchZones() {
    await ensureHydrated()
    const [zonesRes, zoneTreeRes] = await Promise.all([
      api.get('/api/v1/inventory/zones'),
      api.get('/api/v1/inventory/zones/tree'),
    ])
    const zonesData = Array.isArray(zonesRes?.data) ? zonesRes.data : []
    const zoneTreeData = Array.isArray(zoneTreeRes?.data) ? zoneTreeRes.data : []
    zones.value = zonesData
    zoneTree.value = zoneTreeData.length ? zoneTreeData : zonesData
    await persistFetchAllSnapshot()
    return zones.value
  }

  async function fetchMaintenance(status = null) {
    await ensureHydrated()
    const query = status ? { params: { status } } : undefined
    const response = await api.get('/api/v1/inventory/maintenance', query)
    maintenances.value = response?.data || []
    await persistFetchAllSnapshot()
    return maintenances.value
  }

  async function fetchMaintenanceSchedules() {
    await ensureHydrated()
    const response = await api.get('/api/v1/inventory/maintenance-schedules')
    schedules.value = Array.isArray(response?.data) ? response.data : []
    await persistFetchAllSnapshot()
    return schedules.value
  }

  async function createMaintenance(payload) {
    await ensureHydrated()
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), ...payload, _offline_queued: true }
      maintenances.value = [...maintenances.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/inventory/maintenance', data: payload, clientTempId: optimistic.id })
      await persistFetchAllSnapshot()
      return optimistic
    }
    const { data } = await api.post('/api/v1/inventory/maintenance', payload)
    maintenances.value = [...maintenances.value, data]
    await persistFetchAllSnapshot()
    return data
  }

  async function bulkScheduleMaintenance(payload) {
    await ensureHydrated()
    if (!isOnline()) {
      const count = Math.max(
        Number(payload?.device_ids?.length || 0),
        Number(payload?.product_ids?.length || 0),
        1
      )
      const optimisticRows = Array.from({ length: count }).map((_, index) => ({
        id: -(Date.now() + index),
        ...payload,
        _offline_queued: true,
      }))
      maintenances.value = [...maintenances.value, ...optimisticRows]
      await queueMutation({ method: 'post', url: '/api/v1/inventory/maintenance/bulk-schedule', data: payload })
      await persistFetchAllSnapshot()
      return optimisticRows
    }
    const { data } = await api.post('/api/v1/inventory/maintenance/bulk-schedule', payload)
    await fetchMaintenance()
    await fetchMaintenanceSchedules()
    return data
  }

  async function updateMaintenance(id, payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      maintenances.value = maintenances.value.map(item => (item.id === id ? { ...item, ...payload, _offline_queued: true } : item))
      await queueMutation({ method: 'put', url: `/api/v1/inventory/maintenance/${id}`, data: payload, headers: config.headers })
      await persistFetchAllSnapshot()
      return maintenances.value.find(item => item.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/inventory/maintenance/${id}`, payload, config)
    maintenances.value = maintenances.value.map(item => (item.id === id ? data : item))
    await persistFetchAllSnapshot()
    return data
  }

  async function completeMaintenance(id, payload = {}) {
    await ensureHydrated()
    if (!isOnline()) {
      maintenances.value = maintenances.value.map(item => (
        item.id === id
          ? { ...item, ...payload, status: 'completed', _offline_queued: true }
          : item
      ))
      await queueMutation({ method: 'post', url: `/api/v1/inventory/maintenance/${id}/complete`, data: payload })
      await persistFetchAllSnapshot()
      return maintenances.value.find(item => item.id === id) || { id, ...payload, status: 'completed', _offline_queued: true }
    }
    const { data } = await api.post(`/api/v1/inventory/maintenance/${id}/complete`, payload)
    maintenances.value = maintenances.value.map(item => (item.id === id ? data : item))
    await persistFetchAllSnapshot()
    return data
  }

  async function bulkUpdateMaintenance(ids, patch) {
    const { data } = await api.post('/api/v1/inventory/maintenance/bulk-update', { ids, patch })
    await fetchMaintenance()
    return data
  }

  async function bulkDeleteMaintenance(ids) {
    const { data } = await api.post('/api/v1/inventory/maintenance/bulk-delete', { ids })
    await fetchMaintenance()
    return data
  }

  async function bulkUpdateMaintenanceSchedules(ids, patch) {
    const { data } = await api.post('/api/v1/inventory/maintenance-schedules/bulk-update', { ids, patch })
    await fetchMaintenance()
    await fetchMaintenanceSchedules()
    return data
  }

  async function bulkDeleteMaintenanceSchedules(ids) {
    const { data } = await api.post('/api/v1/inventory/maintenance-schedules/bulk-delete', { ids })
    await fetchMaintenance()
    await fetchMaintenanceSchedules()
    return data
  }

  async function fetchMaintenanceSchedule(scheduleId) {
    const { data } = await api.get(`/api/v1/inventory/maintenance-schedules/${scheduleId}`)
    return data
  }

  async function updateMaintenanceSchedule(scheduleId, payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    const { data } = await api.put(`/api/v1/inventory/maintenance-schedules/${scheduleId}`, payload, config)
    await fetchMaintenance()
    await fetchMaintenanceSchedules()
    await persistFetchAllSnapshot()
    return data
  }

  // Defect reports are reported on the floor, often without signal, so every
  // defect write works offline: it is queued and applied optimistically (#954).
  async function fetchDefectReports(params = undefined) {
    await ensureHydrated()
    try {
      const response = await api.get('/api/v1/inventory/defect-reports', params ? { params } : undefined)
      const rows = response?.data || []
      if (params) return withQueuedDefects(rows, params)
      defectReports.value = await withQueuedDefects(rows)
      await persistFetchAllSnapshot()
      return defectReports.value
    } catch (error) {
      if (isOnline()) throw error
      // fetchAll does not load defect reports, so the store can be hydrated
      // without them; fall back to the ones cached in the snapshot.
      if (!defectReports.value.length) {
        const cached = await readSnapshot('inventory.fetchAll')
        if (Array.isArray(cached?.defectReports)) defectReports.value = cached.defectReports
      }
      const rows = params?.device_id != null
        ? defectReports.value.filter(item => item.device_id === params.device_id)
        : defectReports.value
      return rows
    }
  }

  // Keep reports that were created offline (negative id) visible until their
  // queued create has synced; after that the live row replaces them.
  async function withQueuedDefects(rows, params) {
    const queuedTempIds = new Set((await listQueuedMutations())
      .map(row => Number(row?.meta?.tempDefectId))
      .filter(id => Number.isFinite(id) && id < 0))
    const pending = defectReports.value
      .filter(item => item.id < 0 && queuedTempIds.has(item.id))
      .filter(item => params?.device_id == null || item.device_id === params.device_id)
    return [...rows, ...pending]
  }

  async function createDefectReport(payload, { photos = [] } = {}) {
    await ensureHydrated()
    if (!isOnline()) {
      const tempId = -Date.now()
      const optimistic = {
        id: tempId,
        status: 'open',
        created_at: new Date().toISOString(),
        ...payload,
        _offline_queued: true,
        _queued_photos: photos.length,
      }
      await queueMutation({ method: 'post', url: '/api/v1/inventory/defect-reports', data: payload, meta: { tempDefectId: tempId } })
      for (const photo of photos) {
        await queueDefectPhoto(tempId, photo)
      }
      defectReports.value = [...defectReports.value, optimistic]
      await persistFetchAllSnapshot()
      return { report: optimistic, uploadFailed: false, queued: true }
    }
    const { data } = await api.post('/api/v1/inventory/defect-reports', payload)
    defectReports.value = [...defectReports.value, data]
    await persistFetchAllSnapshot()
    let uploadFailed = false
    for (const photo of photos) {
      try {
        await uploadDefectPhoto(data.id, photo)
      } catch (error) {
        console.error('Photo upload failed:', error)
        uploadFailed = true
      }
    }
    return { report: data, uploadFailed, queued: false }
  }

  function defectPhotoFields(defectId, photo) {
    return { file: photo, entity_type: 'defect_report', entity_id: String(defectId), category: 'photo' }
  }

  async function uploadDefectPhoto(defectId, photo) {
    const form = new FormData()
    for (const [key, value] of Object.entries(defectPhotoFields(defectId, photo))) form.append(key, value)
    return api.post('/api/v1/storage/files', form, { headers: { 'Content-Type': 'multipart/form-data' } })
  }

  // Photos are stored in IndexedDB with the queued row and uploaded once the
  // report exists on the server (see the defect temp-id handling in orbitSync).
  async function queueDefectPhoto(defectId, photo) {
    await queueMutation({
      method: 'post',
      url: '/api/v1/storage/files',
      data: defectPhotoFields(defectId, photo),
      multipart: true,
      fileName: photo?.name,
    })
  }

  async function updateDefectReport(id, payload, opts = {}) {
    await ensureHydrated()
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      defectReports.value = defectReports.value.map(item => (item.id === id ? { ...item, ...payload, _offline_queued: true } : item))
      await queueMutation({ method: 'put', url: `/api/v1/inventory/defect-reports/${id}`, data: payload, headers: config.headers })
      await persistFetchAllSnapshot()
      return defectReports.value.find(item => item.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/inventory/defect-reports/${id}`, payload, config)
    defectReports.value = defectReports.value.map(item => (item.id === id ? data : item))
    await persistFetchAllSnapshot()
    return data
  }

  async function deleteDefectReport(id) {
    await ensureHydrated()
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/inventory/defect-reports/${id}` })
    } else {
      await api.delete(`/api/v1/inventory/defect-reports/${id}`)
    }
    defectReports.value = defectReports.value.filter(item => item.id !== id)
    await persistFetchAllSnapshot()
  }

  async function bulkDeleteDefectReports(ids) {
    const results = []
    for (const id of ids) {
      try {
        await deleteDefectReport(id)
        results.push({ id, success: true })
      } catch (e) {
        results.push({ id, success: false, error: e })
      }
    }
    return { deleted: results.filter(r => r.success).length, skipped: results.filter(r => !r.success).length }
  }

  async function fetchDefectComments(defectId) {
    const key = `inventory.defectComments.${defectId}`
    if (defectId < 0) return (await readSnapshot(key)) || []
    try {
      const { data } = await api.get(`/api/v1/inventory/defect-reports/${defectId}/comments`)
      const queued = ((await readSnapshot(key)) || []).filter(item => item._offline_queued)
      const rows = [...(data || []), ...(isOnline() ? [] : queued)]
      await cacheSnapshot(key, rows)
      return rows
    } catch (error) {
      if (isOnline()) throw error
      return (await readSnapshot(key)) || []
    }
  }

  async function createDefectComment(defectId, comment) {
    const key = `inventory.defectComments.${defectId}`
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), defect_report_id: defectId, comment, created_at: new Date().toISOString(), _offline_queued: true }
      await queueMutation({ method: 'post', url: `/api/v1/inventory/defect-reports/${defectId}/comments`, data: { comment } })
      await cacheSnapshot(key, [...((await readSnapshot(key)) || []), optimistic])
      return optimistic
    }
    const { data } = await api.post(`/api/v1/inventory/defect-reports/${defectId}/comments`, { comment })
    await cacheSnapshot(key, [...((await readSnapshot(key)) || []).filter(item => !item._offline_queued), data])
    return data
  }


  // --- Bulk (quantity-tracked) stock ------------------------------------------
  // Bulk products have no devices: units on the shelf per location, and units
  // out per job. Snapshots keep the last read for offline viewing.

  async function fetchProductStock(productId) {
    const key = `inventory.productStock.${productId}`
    try {
      const { data } = await api.get(`/api/v1/inventory/products/${productId}/stock`)
      await cacheSnapshot(key, data)
      return data
    } catch (error) {
      if (error?.response) throw error
      return (await readSnapshot(key)) || null
    }
  }

  // Offline, a stock change is queued and the cached stock is updated as the
  // server will, so the panel shows it right away.
  async function changeProductStock(productId, kind, payload) {
    const url = `/api/v1/inventory/products/${productId}/stock/${kind}`
    const key = `inventory.productStock.${productId}`
    if (!isOnline()) {
      await queueMutation({ method: 'post', url, data: payload, conflictPolicy: 'guarded' })
      const cached = (await readSnapshot(key)) || { product_id: productId, tracking_mode: 'bulk', on_hand: 0, out: 0, levels: [], out_on_jobs: [] }
      const next = applyStockChangeLocally(cached, kind, payload, {
        zones: zones.value,
        crew: useCrewStore().members,
        productOwner: products.value.find(product => product.id === productId)?.owner_crew_id,
      })
      await cacheSnapshot(key, next)
      await patchStockLevels(productId, next)
      return { ...next, _offline_queued: true }
    }
    const { data } = await api.post(url, payload)
    await cacheSnapshot(key, data)
    await patchStockLevels(productId, data)
    patchProductQuantities(productId, data)
    return data
  }

  // The same change in the list of every product's units per location, which the maps show.
  async function patchStockLevels(productId, stock) {
    if (!Array.isArray(stock?.levels)) return
    if (!stockLevels.value.length) {
      const cached = await readSnapshot('inventory.stockLevels')
      if (!Array.isArray(cached)) return // never read here, so one product would pass for all of them
      stockLevels.value = cached
    }
    const placed = new Map(stockLevels.value.filter(level => level.product_id === productId).map(level => [level.zone_id, level]))
    stockLevels.value = [
      ...stockLevels.value.filter(level => level.product_id !== productId),
      ...stock.levels.map((level) => {
        const { map_x = null, map_y = null, map_rotation = null } = placed.get(level.zone_id) || {}
        return { product_id: productId, zone_id: level.zone_id, on_hand: level.on_hand, map_x, map_y, map_rotation }
      }),
    ]
    await cacheSnapshot('inventory.stockLevels', stockLevels.value)
  }

  // Where the 3D map draws the units of a product in one location.
  async function placeBulkStock(productId, zoneId, position) {
    const url = `/api/v1/inventory/products/${productId}/stock/position`
    const data = { zone_id: zoneId, ...position }
    const patch = (values) => {
      stockLevels.value = stockLevels.value.map(level => (level.product_id === productId && level.zone_id === zoneId ? { ...level, ...values } : level))
      return cacheSnapshot('inventory.stockLevels', stockLevels.value)
    }
    if (!isOnline()) {
      await queueMutation({ method: 'put', url, data })
      await patch(position)
      return
    }
    await patch((await api.put(url, data)).data)
  }

  function patchProductQuantities(productId, stock) {
    products.value = products.value.map(product => (
      product.id === productId ? { ...product, on_hand_quantity: stock.on_hand, out_quantity: stock.out, packed_quantity: stock.packed ?? 0 } : product
    ))
  }

  const receiveBulkStock = (productId, payload) => changeProductStock(productId, 'receive', payload)
  const countBulkStock = (productId, payload) => changeProductStock(productId, 'count', payload)
  const moveBulkStock = (productId, payload) => changeProductStock(productId, 'move', payload)
  const changeBulkStockOwner = (productId, payload) => changeProductStock(productId, 'change-owner', payload)

  // Whose gear went out on a job and how much came back.
  async function fetchJobOwners(jobId) {
    const key = `inventory.jobOwners.${jobId}`
    try {
      const { data } = await api.get(`/api/v1/inventory/jobs/${jobId}/owners`)
      await cacheSnapshot(key, data)
      return data
    } catch (error) {
      if (error?.response) throw error
      return (await readSnapshot(key)) || []
    }
  }

  async function fetchJobBulkStock(jobId) {
    const key = `inventory.jobBulkStock.${jobId}`
    try {
      const { data } = await api.get(`/api/v1/inventory/jobs/${jobId}/bulk-stock`)
      await cacheSnapshot(key, data)
      return data
    } catch (error) {
      if (error?.response) throw error
      return (await readSnapshot(key)) || []
    }
  }

  // Count consumables back in from a job: what comes back goes on the shelf,
  // the rest is booked as used.
  async function returnJobConsumables(jobId, items) {
    const url = `/api/v1/inventory/jobs/${jobId}/consumables/return`
    const key = `inventory.jobBulkStock.${jobId}`
    if (!isOnline()) {
      await queueMutation({ method: 'post', url, data: { items }, conflictPolicy: 'guarded' })
      const lines = (await readSnapshot(key)) || []
      await cacheSnapshot(key, lines.map(line => {
        // One item for the product, or one for each owner.
        const booked = items.filter(item => item.product_id === line.product_id)
        if (!booked.length) return line
        const back = booked.reduce((sum, item) => sum + (Number(item.returned_quantity) || 0), 0)
        const returned = Math.min(back, line.out_quantity)
        return { ...line, out_quantity: 0, owners: [], consumed_quantity: line.consumed_quantity + line.out_quantity - returned, _offline_queued: true }
      }))
      return { job_id: jobId, lines: [], queued: true }
    }
    const { data } = await api.post(url, { items })
    return data
  }

  // Queued scans carry no server message; the page shows its own localized
  // "saved offline" text when `queued` is set.
  async function queueScan(payload, id = newChangeId()) {
    await queueMutation({ id, method: 'post', url: '/api/v1/inventory/scan/process', data: payload })
    return {
      success: true,
      queued: true,
      action: payload.action || 'lookup',
      message: '',
      asset_tag: payload.scan_code,
    }
  }

  async function processScan(payload) {
    if (!isOnline()) return queueScan(payload)
    const id = newChangeId()
    let data
    try {
      ({ data } = await api.post('/api/v1/inventory/scan/process', payload, { headers: changeHeaders(id) }))
    } catch (error) {
      // No response means the request never got an answer (flaky venue wifi):
      // keep the scan instead of dropping it, with the same id because the server
      // may have saved it. A lookup has nothing to replay.
      if (error?.response || (payload?.action || 'lookup') === 'lookup') throw error
      return queueScan(payload, id)
    }
    // The scan is saved at this point: show its result right away and refresh
    // in the background. A failed refresh must not turn it into an error, or
    // the user rescans and gets "already scanned out".
    void refreshAfterScan(payload, data)
    return data
  }

  // Reload only what a scan can have changed. A full fetchAll pages through
  // every product and device and was the slowest part of each scan.
  async function refreshAfterScan(payload, data) {
    const action = payload?.action || 'lookup'
    const JOB_ACTIONS = ['job_in', 'job_out', 'rental_job_in', 'rental_job_out']
    const tasks = [fetchNewAuditLogs(100)]
    if (action !== 'lookup') {
      const ids = data?.affected_device_ids?.length
        ? data.affected_device_ids
        : (JOB_ACTIONS.includes(action) && data?.device_id ? [data.device_id] : [])
      tasks.push(ids.length ? refreshDevicesAndProducts(ids) : fetchAll())
      if (JOB_ACTIONS.includes(action)) tasks.push(fetchCheckedOutDevices(payload?.job_code || null))
    }
    await Promise.allSettled(tasks)
  }

  // Products carry server-computed counts (in store / on site) that change
  // when their devices do; refresh the products of the changed devices too.
  async function refreshDevicesAndProducts(ids) {
    const wanted = new Set((ids || []).map(Number))
    // Remember the products of devices that may turn out deleted.
    const before = devices.value.filter(device => wanted.has(device.id)).map(device => device.product_id)
    const fresh = await refreshDevicesByIds(ids)
    await refreshProductsByIds([...before, ...fresh.map(device => device.product_id)])
  }

  async function refreshProductsByIds(ids) {
    const unique = [...new Set((ids || []).map(Number).filter(id => id > 0))].slice(0, 500)
    if (!unique.length) return
    await ensureHydrated()
    const { data } = await api.get('/api/v1/inventory/products', { params: { ids: unique.join(','), limit: unique.length } })
    const fresh = data?.items ?? []
    const byId = new Map(fresh.map(product => [product.id, product]))
    // A requested id the server no longer returns was deleted, with its devices.
    const gone = new Set(unique.filter(id => !byId.has(id)))
    const known = new Set(products.value.map(product => product.id))
    products.value = [
      ...products.value.filter(product => !gone.has(product.id)).map(product => byId.get(product.id) || product),
      ...fresh.filter(product => !known.has(product.id)),
    ]
    if (gone.size) devices.value = devices.value.filter(device => !gone.has(device.product_id))
    try {
      await persistFetchAllSnapshot()
    } catch {
      // A failed cache write must not undo the refresh.
    }
  }

  async function refreshMaintenanceLists() {
    await Promise.all([fetchMaintenance(), fetchMaintenanceSchedules()])
  }

  // Replace the given devices with their current server copies.
  async function refreshDevicesByIds(ids) {
    const unique = [...new Set((ids || []).map(Number).filter(id => id > 0))].slice(0, 500)
    if (!unique.length) return []
    await ensureHydrated()
    const { data } = await api.get('/api/v1/inventory/devices', { params: { ids: unique.join(','), limit: unique.length } })
    const fresh = data?.items ?? []
    const byId = new Map(fresh.map(device => [device.id, device]))
    const known = new Set(devices.value.map(device => device.id))
    // A requested id the server no longer returns was deleted.
    const gone = new Set(unique.filter(id => !byId.has(id)))
    devices.value = [
      ...devices.value.filter(device => !gone.has(device.id)).map(device => byId.get(device.id) || device),
      ...fresh.filter(device => !known.has(device.id)),
    ]
    try {
      await persistFetchAllSnapshot()
    } catch {
      // A failed cache write must not undo the refresh.
    }
    return fresh
  }

  // The last checked-out list a page asked for (undefined: none), so a
  // realtime scan can refresh the same list.
  let checkedOutJobCode

  async function refreshCheckedOutDevices() {
    if (checkedOutJobCode === undefined) return
    await fetchCheckedOutDevices(checkedOutJobCode)
  }

  async function fetchCheckedOutDevices(jobCode = null) {
    checkedOutJobCode = jobCode || null
    const query = jobCode ? { params: { job_code: jobCode } } : undefined
    const { data } = await api.get('/api/v1/inventory/checked-out-devices', query)
    checkedOutDevices.value = Array.isArray(data) ? data : []
    return checkedOutDevices.value
  }

  async function fetchAuditLogs(limit = 100) {
    const { data } = await api.get('/api/v1/inventory/audit', { params: { limit } })
    auditLogs.value = Array.isArray(data) ? data : []
    return auditLogs.value
  }

  // After a scan only a few rows are new; fetch just those and keep the rest.
  async function fetchNewAuditLogs(limit = 100) {
    const newestId = Math.max(0, ...auditLogs.value.map(row => Number(row.id) || 0))
    if (!newestId) return fetchAuditLogs(limit)
    const { data } = await api.get('/api/v1/inventory/audit', { params: { limit, after_id: newestId } })
    const fresh = Array.isArray(data) ? data : []
    if (fresh.length >= limit) {
      auditLogs.value = fresh
    } else if (fresh.length) {
      // Overlapping refreshes can return the same rows; keep each id once.
      const freshIds = new Set(fresh.map(row => row.id))
      auditLogs.value = [...fresh, ...auditLogs.value.filter(row => !freshIds.has(row.id))]
        .slice(0, Math.max(limit, auditLogs.value.length))
    }
    return auditLogs.value
  }

  async function fetchDeviceAuditLogs(deviceId, limit = 200) {
    const { data } = await api.get('/api/v1/inventory/audit', { params: { limit, device_id: deviceId } })
    return Array.isArray(data) ? data : []
  }

  async function createZone(payload) {
    await ensureHydrated()
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), ...payload, _offline_queued: true }
      zones.value = [...zones.value, optimistic]
      zoneTree.value = [...zones.value]
      await queueMutation({ method: 'post', url: '/api/v1/inventory/zones', data: payload, clientTempId: optimistic.id })
      await persistFetchAllSnapshot()
      return optimistic
    }
    const { data } = await api.post('/api/v1/inventory/zones', payload)
    await fetchZones()
    return data
  }

  async function createZonesBulk(parentId, items) {
    await ensureHydrated()
    // items: array of ZoneCreate-like objects (name, code, zone_type, etc.)
    if (!isOnline()) {
      // optimistic: add temporary entries
      const optimisticRows = (items || []).map((item, idx) => ({ id: -(Date.now() + idx), parent_id: parentId, ...item, _offline_queued: true }))
      zones.value = [...zones.value, ...optimisticRows]
      zoneTree.value = [...zones.value]
      await queueMutation({ method: 'post', url: `/api/v1/inventory/locations/${parentId}/subzones/bulk`, data: items, clientTempIds: optimisticRows.map(row => row.id) })
      await persistFetchAllSnapshot()
      return optimisticRows
    }
    const { data } = await api.post(`/api/v1/inventory/locations/${parentId}/subzones/bulk`, items)
    await fetchZones()
    return data
  }

  async function updateZone(id, payload) {
    await ensureHydrated()
    if (!isOnline()) {
      zones.value = zones.value.map(item => (item.id === id ? { ...item, ...payload, _offline_queued: true } : item))
      zoneTree.value = [...zones.value]
      await queueMutation({ method: 'put', url: `/api/v1/inventory/zones/${id}`, data: payload })
      await persistFetchAllSnapshot()
      return zones.value.find(item => item.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/inventory/zones/${id}`, payload)
    await fetchZones()
    return data
  }

  async function moveZone(id, payload) {
    await ensureHydrated()
    const url = `/api/v1/inventory/zones/${id}/move`
    if (!isOnline()) {
      zones.value = moveZoneInList(zones.value, id, payload)
      zoneTree.value = buildCategoryTree(zones.value)
      await queueMutation({ method: 'post', url, data: payload })
      await persistFetchAllSnapshot()
      return
    }
    await api.post(url, payload)
    await fetchZones()
  }

  async function updateZoneLayout(id, layout) {
    await ensureHydrated()
    if (!isOnline()) {
      zones.value = zones.value.map(item => (item.id === id ? { ...item, ...layout, _offline_queued: true } : item))
      zoneTree.value = updateLayoutInTree(zoneTree.value, id, layout)
      await queueMutation({ method: 'put', url: `/api/v1/inventory/zones/${id}/layout`, data: layout })
      await persistFetchAllSnapshot()
      return zones.value.find(item => item.id === id) || { id, ...layout, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/inventory/zones/${id}/layout`, layout)
    await fetchZones()
    return data
  }

  // The reference image of the map this top-level location is on (null removes it: the one in `removedFileId`,
  // so that a late removal does not take another).
  async function setZoneFloorPlan(id, plan, removedFileId = null) {
    const params = plan == null && removedFileId != null ? { file_id: removedFileId } : undefined
    await ensureHydrated()
    const url = `/api/v1/inventory/zones/${id}/floor-plan`
    if (!isOnline()) {
      zones.value = zones.value.map(item => (item.id === id ? { ...item, floor_plan: plan, _offline_queued: true } : item))
      await queueMutation({ method: 'put', url, data: plan, params, conflictPolicy: 'lww' })
      await persistFetchAllSnapshot()
      return zones.value.find(item => item.id === id)
    }
    const { data } = await api.put(url, plan == null ? 'null' : plan, { params, headers: { 'Content-Type': 'application/json' } })
    zones.value = zones.value.map(item => (item.id === id ? { ...item, ...data } : item))
    await persistFetchAllSnapshot()
    return data
  }

  async function bulkUpdateZoneLayout(items) {
    await ensureHydrated()
    if (!isOnline()) {
      for (const item of items) {
        zones.value = zones.value.map(z => (z.id === item.id ? { ...z, ...item, _offline_queued: true } : z))
      }
      await queueMutation({ method: 'put', url: '/api/v1/inventory/zones/layout/bulk', data: { items } })
      await persistFetchAllSnapshot()
      return items
    }
    const { data } = await api.put('/api/v1/inventory/zones/layout/bulk', { items })
    await fetchZones()
    return data
  }

  // New locations and layout edits in one all-or-nothing request: `create` items carry a negative
  // temp_id (and parent_ref, a real id or another temp_id), `update` items are layout changes.
  // Resolves with { created: [{ temp_id, id }], zones }; offline, the request is queued and the new
  // locations show up in the list at once under ids of their own, until the real ones arrive.
  async function saveZoneLayoutBatch({ create = [], update = [] }) {
    if (!create.length) return { created: [], zones: await bulkUpdateZoneLayout(update) }
    await ensureHydrated()
    if (!isOnline()) {
      const ids = new Map(create.map((item, index) => [item.temp_id, -(Date.now() + index)]))
      const made = create.map(({ temp_id: tempId, parent_ref: parentRef, ...rest }) => ({
        ...rest, id: ids.get(tempId), parent_id: parentRef == null ? null : (ids.get(parentRef) ?? parentRef), _offline_queued: true,
      }))
      for (const item of update) {
        zones.value = zones.value.map(z => (z.id === item.id ? { ...z, ...item, _offline_queued: true } : z))
      }
      zones.value = [...zones.value, ...made]
      await queueMutation({ method: 'post', url: '/api/v1/inventory/zones/layout/batch', data: { create, update }, clientTempIds: [...ids.values()] })
      await persistFetchAllSnapshot()
      return { created: create.map(item => ({ temp_id: item.temp_id, id: ids.get(item.temp_id) })), zones: made }
    }
    const { data } = await api.post('/api/v1/inventory/zones/layout/batch', { create, update })
    await fetchZones()
    return data
  }

  function updateLayoutInTree(nodes, zoneId, layout) {
    return nodes.map(node => {
      if (node.id === zoneId) {
        return { ...node, ...layout }
      }
      if (node.children && node.children.length) {
        return { ...node, children: updateLayoutInTree(node.children, zoneId, layout) }
      }
      return node
    })
  }

  async function deleteZonesBulk(ids) {
    if (!Array.isArray(ids) || !ids.length) return { deleted: 0, skipped: 0 }
    const { data } = await api.post('/api/v1/inventory/locations/bulk-delete', { ids })
    await fetchZones()
    return data
  }

  async function bulkUpdateZones(ids, patch) {
    await ensureHydrated()
    if (!isOnline()) {
      for (const id of ids) {
        zones.value = zones.value.map(z => (z.id === id ? { ...z, ...patch, _offline_queued: true } : z))
      }
      await queueMutation({ method: 'put', url: '/api/v1/inventory/zones/bulk', data: { ids, ...patch } })
      await persistFetchAllSnapshot()
      return ids
    }
    const { data } = await api.put('/api/v1/inventory/zones/bulk', { ids, ...patch })
    await fetchZones()
    return data
  }

  async function generateShelves(config) {
    if (!isOnline()) {
      throw new Error('Shelf generation requires online mode')
    }
    const { data } = await api.post('/api/v1/inventory/zones/generate-shelves', config)
    await fetchZones()
    return data
  }

  async function generateProductSku(prefix = 'PRD-') {
    const cleanedPrefix = String(prefix || '').trim() || 'PRD-'
    if (!isOnline()) {
      const existing = (products.value || []).map(item => String(item?.sku || ''))
      let maxNumber = 0
      let width = 4
      for (const sku of existing) {
        if (!sku.startsWith(cleanedPrefix)) continue
        const suffix = sku.slice(cleanedPrefix.length)
        if (!/^\d+$/.test(suffix)) continue
        maxNumber = Math.max(maxNumber, Number(suffix))
        width = Math.max(width, suffix.length)
      }
      return `${cleanedPrefix}${String(maxNumber + 1).padStart(width, '0')}`
    }

    const { data } = await api.get('/api/v1/inventory/products/generate-sku', { params: { prefix: cleanedPrefix } })
    return data?.sku || ''
  }

  async function generateDeviceAssetTag({ productId = null, prefix = null } = {}) {
    const chosenProduct = (products.value || []).find(item => item.id === productId) || null
    const cleanedPrefix = String(prefix || '').trim() || String(chosenProduct?.sku || '').trim() || 'ASSET'

    if (!isOnline()) {
      const normalizedPrefix = cleanedPrefix.toUpperCase().replace(/-+$/, '') || 'ASSET'
      const existing = (devices.value || []).map(item => String(item?.asset_tag || ''))
      let maxNumber = 0
      for (const tag of existing) {
        if (!tag.startsWith(`${normalizedPrefix}-`)) continue
        const suffix = tag.slice(normalizedPrefix.length + 1)
        if (!/^\d+$/.test(suffix)) continue
        maxNumber = Math.max(maxNumber, Number(suffix))
      }
      return `${normalizedPrefix}-${String(maxNumber + 1).padStart(3, '0')}`
    }

    const params = {}
    if (productId != null) params.product_id = productId
    if (prefix) params.prefix = prefix
    const { data } = await api.get('/api/v1/inventory/devices/generate-asset-tag', { params })
    return data?.asset_tag || ''
  }

  const lowStockItems = ref([])

  async function fetchLowStock() {
    const { data } = await api.get('/api/v1/inventory/low-stock')
    lowStockItems.value = data
    return data
  }

  async function fetchProductSuppliers(productId) {
    const { data } = await api.get(`/api/v1/inventory/products/${productId}/suppliers`)
    return data
  }

  async function updateProductSuppliers(productId, suppliers) {
    const { data } = await api.put(`/api/v1/inventory/products/${productId}/suppliers`, suppliers)
    return data
  }

  async function reorderProductSupplier(productId, linkId, body) {
    const { data } = await api.post(
      `/api/v1/inventory/products/${productId}/suppliers/${linkId}/reorder`,
      body || {}
    )
    return data
  }

  async function receivingLookup(code) {
    const { data } = await api.get(`/api/v1/purchasing/receiving/lookup`, { params: { code } })
    return data
  }

  async function receivePurchaseOrder(poId, lines) {
    await ensureHydrated()
    if (!isOnline()) {
      await queueMutation({
        method: 'post',
        url: `/api/v1/purchasing/purchase-orders/${poId}/receive`,
        data: { lines },
      })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post(`/api/v1/purchasing/purchase-orders/${poId}/receive`, { lines })
    await persistFetchAllSnapshot()
    return data
  }

  async function getPurchaseOrder(poId) {
    const { data } = await api.get(`/api/v1/purchasing/purchase-orders/${poId}`)
    return data
  }

  async function listPurchaseOrders() {
    const { data } = await api.get(`/api/v1/purchasing/purchase-orders`)
    return data
  }

  return {
    products,
    devices,
    zones,
    zoneTree,
    stockLevels,
    maintenances,
    schedules,
    defectReports,
    auditLogs,
    checkedOutDevices,
    locationTypes,
    categories,
    categoryById,
    categoryTree,
    fetchSource,
    loading,
    lowStockItems,
    fetchAll,
    fetchStockLevels,
    placeBulkStock,
    fetchCategories,
    prefillCategories,
    createCategory,
    updateCategory,
    deleteCategory,
    saveCategoryTranslations,
    moveCategory,
    createProduct,
    updateProduct,
    cloneProduct,
    bulkUpdateProducts,
    bulkDeleteProducts,
    deleteProduct,
    fetchProductAccessories,
    updateProductAccessories,
    fetchProductComponents,
    updateProductComponents,
    createDevicesForProduct,
    createDevice,
    updateDevice,
    bulkUpdateDevices,
    bulkDeleteDevices,
    deleteDevice,
    fetchZones,
    fetchMaintenance,
    fetchMaintenanceSchedules,
    createMaintenance,
    bulkScheduleMaintenance,
    updateMaintenance,
    completeMaintenance,
    bulkUpdateMaintenance,
    bulkDeleteMaintenance,
    bulkUpdateMaintenanceSchedules,
    bulkDeleteMaintenanceSchedules,
    fetchMaintenanceSchedule,
    updateMaintenanceSchedule,
    processScan,
    fetchProductStock,
    receiveBulkStock,
    countBulkStock,
    moveBulkStock,
    changeBulkStockOwner,
    fetchJobOwners,
    fetchJobBulkStock,
    returnJobConsumables,
    fetchCheckedOutDevices,
    refreshDevicesByIds,
    refreshDevicesAndProducts,
    refreshProductsByIds,
    refreshMaintenanceLists,
    refreshCheckedOutDevices,
    fetchNewAuditLogs,
    fetchAuditLogs,
    fetchDeviceAuditLogs,
    createZone,
    createZonesBulk,
    deleteZonesBulk,
    updateZone,
    moveZone,
    updateZoneLayout,
    setZoneFloorPlan,
    bulkUpdateZoneLayout,
    saveZoneLayoutBatch,
    bulkUpdateZones,
    generateShelves,
    generateProductSku,
    generateDeviceAssetTag,
    fetchDefectReports,
    createDefectReport,
    updateDefectReport,
    deleteDefectReport,
    bulkDeleteDefectReports,
    fetchDefectComments,
    createDefectComment,
    fetchLowStock,
    fetchProductSuppliers,
    updateProductSuppliers,
    reorderProductSupplier,
    receivingLookup,
    receivePurchaseOrder,
    getPurchaseOrder,
    listPurchaseOrders,
  }
})

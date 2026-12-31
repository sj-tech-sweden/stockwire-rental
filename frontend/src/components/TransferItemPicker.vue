<template>
  <div data-test="transfer-picker">
    <q-input
      v-model="search"
      :label="t('transfers.pick.searchDevices')"
      outlined
      dense
      clearable
      class="q-mb-sm"
      data-test="transfer-pick-search"
    >
      <template #prepend><q-icon name="search" /></template>
      <template #append>
        <q-btn flat dense round icon="qr_code_scanner" :title="t('transfers.scan')" data-test="transfer-pick-scan" @click="scanOpen = true" />
      </template>
    </q-input>

    <q-list bordered separator dense class="rounded-borders transfer-pick-list">
      <q-item
        v-for="row in deviceRows"
        :key="row.device.id"
        clickable
        :active="row.selected"
        active-class="bg-blue-1"
        data-test="transfer-pick-device"
        @click="toggleDevice(row.device)"
      >
        <q-item-section avatar><q-checkbox :model-value="row.selected" dense @click.stop="toggleDevice(row.device)" /></q-item-section>
        <q-item-section>
          <q-item-label>{{ row.device.asset_tag || row.device.serial_number || `#${row.device.id}` }}</q-item-label>
          <q-item-label caption>{{ row.productName }} · {{ row.zonePath }}</q-item-label>
        </q-item-section>
      </q-item>
      <q-item v-if="!deviceRows.length"><q-item-section class="text-grey-7">{{ t('transfers.pick.noDevices') }}</q-item-section></q-item>
    </q-list>
    <div v-if="note" class="text-caption q-mt-xs" :class="note.ok ? 'text-positive' : 'text-negative'" data-test="transfer-pick-note">{{ note.text }}</div>

    <FieldScanDialog v-model="scanOpen" :field-label="t('transfers.scanDevice')" @captured="onCaptured" />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import FieldScanDialog from './FieldScanDialog.vue'
import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { zonePaths } from '../utils/inventory-helpers'
import { deviceForCode, deviceText, isTransferable, matchesQuery, packableDevices } from '../utils/transfers'

// Pick single devices at the sending site, by searching or scanning, to be packed at once.
// `lines` is [{ product_id, quantity }]: picking a device makes sure its product is on a line.
// A scanned barcode or sku that names a product (not a device) adds one unit of it.
const props = defineProps({
  fromSiteId: { type: Number, default: null },
  lines: { type: Array, default: () => [] },
  deviceIds: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:lines', 'update:deviceIds'])

const { t } = useI18n()
const inventory = useInventoryStore()
const sites = useSitesStore()

const LIMIT = 40
const search = ref('')
const scanOpen = ref(false)
const note = ref(null)

const defaultSiteId = computed(() => sites.defaultSite?.id ?? null)
const atSite = computed(() => packableDevices(inventory.devices, inventory.zones, props.fromSiteId, defaultSiteId.value))
const productById = id => (inventory.products || []).find(product => product.id === id)

const paths = computed(() => zonePaths(inventory.zones))
const deviceRows = computed(() => atSite.value
  .filter(device => matchesQuery(deviceText(device, productById(device.product_id)), search.value))
  .slice(0, LIMIT)
  .map(device => ({
    device,
    selected: props.deviceIds.includes(device.id),
    productName: productById(device.product_id)?.name || '',
    zonePath: paths.value.get(device.location_zone_id) || '',
  })))

function setLine(productId, quantity) {
  const exists = props.lines.some(line => line.product_id === productId)
  emit('update:lines', exists
    ? props.lines.map(line => (line.product_id === productId ? { ...line, quantity } : line))
    : [...props.lines.filter(line => line.product_id != null), { product_id: productId, quantity, packed: 0 }])
}

function addProduct(product) {
  const current = props.lines.find(line => line.product_id === product.id)?.quantity || 0
  setLine(product.id, current + 1)
  note.value = null
}

function toggleDevice(device) {
  const selected = props.deviceIds.includes(device.id)
  const ids = selected ? props.deviceIds.filter(id => id !== device.id) : [...props.deviceIds, device.id]
  emit('update:deviceIds', ids)
  if (!selected) {
    const picked = ids.filter(id => (inventory.devices.find(item => item.id === id)?.product_id) === device.product_id).length
    const current = props.lines.find(line => line.product_id === device.product_id)?.quantity || 0
    if (current < picked) setLine(device.product_id, picked)
  }
  note.value = null
}

// A scanned code names a device, or failing that a product by barcode or sku.
function onCaptured(value) {
  const code = String(value || '').trim()
  const device = deviceForCode(atSite.value, code)
  if (device) {
    if (!props.deviceIds.includes(device.id)) toggleDevice(device)
    note.value = { ok: true, text: t('transfers.pick.picked', { code }) }
    return
  }
  const product = (inventory.products || []).filter(isTransferable)
    .find(item => [item.barcode, item.sku].some(field => field && String(field).toLowerCase() === code.toLowerCase()))
  if (product) {
    addProduct(product)
    note.value = { ok: true, text: t('transfers.pick.picked', { code }) }
    return
  }
  note.value = { ok: false, text: t('transfers.pick.notFound', { code }) }
}
</script>

<style scoped>
.transfer-pick-list { max-height: 260px; overflow-y: auto; }
</style>

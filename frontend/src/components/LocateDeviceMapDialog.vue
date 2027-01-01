<template>
  <EcDialog
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
    persistent
    :title="t('inventory.locateDeviceMap.title')"
    icon="place"
    :close-label="t('app.actions.close')"
    size="lg"
  >
    <div v-if="device">
      <div class="q-mb-sm">
        <EcStatusChip :label="deviceLabel" tone="info" class="q-mr-sm" />
        <EcStatusChip v-if="zone" :label="zonePath" tone="success" />
        <EcStatusChip v-else :label="t('inventory.deviceDialog.noLocationSet')" tone="warning" />
        <EcStatusChip v-if="carrier" :label="t('inventory.warehouse3d.inCase', { case: labelOf(carrier) })" class="q-ml-sm" />
      </div>
      <div class="text-caption text-grey-6 q-mb-sm">
        {{ t('inventory.locateDeviceMap.devicesInZone', { count: devicesInZoneCount }) }}
      </div>
      <EcBanner v-if="zone && !isPlaced(device)" tone="warning" :text="t('inventory.locateDeviceMap.notInStore')" data-test="not-in-store" />
    </div>
    <div v-if="zone" style="height: 420px" class="q-mt-md">
      <WarehouseMapSwitch
        :zones="store.zones"
        :zone-tree="store.zoneTree"
        :devices="store.devices"
        :products="store.products"
        :highlight-zone-ids="highlightZoneIds"
        :target-zone-ids="targetZoneIds"
        :target-device-ids="targetDeviceIds"
        :focus-zone-id="currentFocusZoneId"
        :breadcrumb="currentBreadcrumb"
        @drill-down="onDrillDown"
        @drill-up="onDrillUp"
      />
    </div>
    <div v-else>
      <EcBanner tone="warning" :text="t('inventory.locateDeviceMap.noZone')" />
    </div>
  </EcDialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { useInventoryStore } from '../stores/inventory'
import { carrierOf, effectiveZoneId, isPlaced } from '../utils/warehouse-scene'
import WarehouseMapSwitch from './WarehouseMapSwitch.vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  device: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const store = useInventoryStore()

const labelOf = (device) => {
  const tag = String(device?.asset_tag || '').trim()
  const serial = String(device?.serial_number || '').trim()
  if (tag) return tag
  if (serial) return serial
  return device?.id ? `Device #${device.id}` : ''
}
const deviceLabel = computed(() => labelOf(props.device))

// The same rules as the map draws by: a packed device is where its case is.
const devicesById = computed(() => new Map(store.devices.map(d => [d.id, d])))
const carrier = computed(() => (props.device ? carrierOf(props.device, devicesById.value) : null))
const zone = computed(() => {
  const id = props.device ? effectiveZoneId(props.device, devicesById.value) : null
  return store.zones.find(z => z.id === id) || null
})

const zonePath = computed(() => {
  if (!zone.value) return ''
  const parts = []
  let current = zone.value
  while (current) {
    parts.unshift(current.name || '')
    current = store.zones.find(z => z.id === current.parent_id)
  }
  return parts.join(' / ')
})

const highlightZoneIds = computed(() => {
  if (!zone.value) return []
  const ids = [zone.value.id]
  const ancestors = []
  let current = zone.value
  while (current?.parent_id) {
    const parent = store.zones.find(z => z.id === current.parent_id)
    if (parent) {
      ancestors.push(parent.id)
      current = parent
    } else break
  }
  return [...ids, ...ancestors.reverse()]
})

const targetZoneIds = computed(() => (zone.value ? [zone.value.id] : []))
const targetDeviceIds = computed(() => (props.device?.id ? [props.device.id] : []))

const drillDownFocusId = ref(null)

function getTopAncestorId(z) {
  let current = z
  while (current?.parent_id) {
    const parent = store.zones.find(p => p.id === current.parent_id)
    if (parent) current = parent
    else break
  }
  return current?.id || null
}

const initialFocusId = computed(() => {
  if (!zone.value) return null
  // With nothing above or inside it, the location is only marked among the other top locations
  if (!zone.value.parent_id && !store.zones.some(z => z.parent_id === zone.value.id)) return null
  return getTopAncestorId(zone.value)
})

const currentFocusZoneId = computed(() => drillDownFocusId.value ?? initialFocusId.value)

const currentBreadcrumb = computed(() => {
  const focusId = currentFocusZoneId.value
  if (!focusId) return []
  const parts = []
  let current = store.zones.find(z => z.id === focusId)
  while (current) {
    parts.unshift({ id: current.id, name: current.name || '' })
    current = store.zones.find(z => z.id === current.parent_id)
  }
  return parts
})

function onDrillDown(treeNode) {
  drillDownFocusId.value = treeNode?.id ?? null
}

function onDrillUp(treeNode) {
  drillDownFocusId.value = treeNode?.id ?? null
}

watch(() => props.modelValue, (open) => {
  if (open) drillDownFocusId.value = null
})

const devicesInZoneCount = computed(() => {
  if (!zone.value) return 0
  return store.devices.filter(d => isPlaced(d) && effectiveZoneId(d, devicesById.value) === zone.value.id).length
})
</script>

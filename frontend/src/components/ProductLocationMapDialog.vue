<template>
  <EcDialog
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
    persistent
    :title="t('inventory.productLocationMap.title')"
    icon="inventory_2"
    :close-label="t('app.actions.close')"
    size="lg"
  >
    <div v-if="product">
      <div class="q-mb-sm">
        <EcStatusChip :label="product.name" tone="info" class="q-mr-sm" />
        <EcStatusChip v-if="product.sku" :label="product.sku" class="q-mr-sm" />
      </div>
      <div class="row q-col-gutter-xs q-mb-sm">
        <div class="col-auto">
          <EcStatusChip :label="t('inventory.productLocationMap.totalDevices', { count: product.total_devices || 0 })" tone="info" />
        </div>
        <div class="col-auto">
          <EcStatusChip :label="t('inventory.productLocationMap.inStoreDevices', { count: product.in_store_devices || 0 })" tone="success" />
        </div>
        <div class="col-auto">
          <EcStatusChip :label="t('inventory.productLocationMap.onSiteDevices', { count: product.on_site_devices || 0 })" tone="warning" />
        </div>
        <div class="col-auto">
          <EcStatusChip :label="t('inventory.productLocationMap.locationsCount', { count: zoneDeviceCounts.length })" />
        </div>
      </div>
    </div>
    <div v-if="zoneDeviceCounts.length" style="min-height: 300px" class="q-mt-md">
      <WarehouseMapSwitch
        :zones="store.zones"
        :zone-tree="store.zoneTree"
        :devices="store.devices"
        :products="store.products"
        :highlight-zone-ids="highlightZoneIds"
        :target-zone-ids="targetZoneIds"
        :focus-zone-id="drillDownFocusId"
        @drill-down="onDrillDown"
        @drill-up="onDrillUp"
      />
    </div>
    <div v-else>
      <EcBanner tone="warning" :text="t('inventory.productLocationMap.noLocations')" />
    </div>
    <div v-if="zoneDeviceCounts.length" style="max-height: 200px; overflow: auto" class="q-mt-md">
      <div class="text-subtitle2 q-mb-xs">Locations</div>
      <q-list dense bordered separator class="rounded-borders">
        <q-item v-for="zc in zoneDeviceCounts" :key="zc.zone.id">
          <q-item-section avatar>
            <q-icon name="place" color="primary" />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ zc.path }}</q-item-label>
            <q-item-label caption>{{ zc.zone.name }} ({{ zc.zone.zone_type }})</q-item-label>
          </q-item-section>
          <q-item-section side>
            <EcStatusChip :label="`${zc.count} device${zc.count !== 1 ? 's' : ''}`" tone="info" />
          </q-item-section>
        </q-item>
      </q-list>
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
import WarehouseMapSwitch from './WarehouseMapSwitch.vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  product: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const store = useInventoryStore()

const drillDownFocusId = ref(null)

function onDrillDown(treeNode) {
  drillDownFocusId.value = treeNode?.id ?? null
}

function onDrillUp(treeNode) {
  drillDownFocusId.value = treeNode?.id ?? null
}

watch(() => props.modelValue, (open) => {
  if (open) drillDownFocusId.value = null
})

const zoneDeviceCounts = computed(() => {
  if (!props.product) return []
  const devices = store.devices.filter(d => d.product_id === props.product.id && d.location_zone_id)
  const counts = {}
  for (const d of devices) {
    const zid = d.location_zone_id
    counts[zid] = (counts[zid] || 0) + 1
  }
  return Object.entries(counts)
    .map(([zid, count]) => {
      const zone = store.zones.find(z => z.id === Number(zid))
      if (!zone) return null
      const parts = []
      let current = zone
      while (current) {
        parts.unshift(current.name || '')
        current = store.zones.find(z => z.id === current.parent_id)
      }
      return { zone, count, path: parts.join(' / ') }
    })
    .filter(Boolean)
    .sort((a, b) => a.path.localeCompare(b.path))
})

const targetZoneIds = computed(() => zoneDeviceCounts.value.map(zc => zc.zone.id))

const highlightZoneIds = computed(() => {
  const ids = new Set()
  for (const zc of zoneDeviceCounts.value) {
    ids.add(zc.zone.id)
    let current = zc.zone
    while (current?.parent_id) {
      const parent = store.zones.find(z => z.id === current.parent_id)
      if (parent) {
        ids.add(parent.id)
        current = parent
      } else break
    }
  }
  return [...ids]
})
</script>

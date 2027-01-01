<template>
  <div class="column no-wrap full-height warehouse-switch">
    <div class="row items-center q-mb-xs">
      <q-btn-toggle
        v-model="mode" dense no-caps unelevated toggle-color="primary" size="sm"
        :options="[{ label: t('inventory.warehouse3d.view2d'), value: '2d' }, { label: t('inventory.warehouse3d.view3d'), value: '3d' }]"
        data-test="view-toggle"
      />
      <MapAreaSelect v-if="mode === '3d'" :areas="areas" :area="area" class="col q-ml-sm" @show="showArea" />
      <FloorSelect v-if="mode === '3d'" all :levels="levels" :level="level" class="col q-ml-sm" @show="showLevel" />
      <span v-if="fellBack" class="text-caption text-orange q-ml-sm" data-test="view-fallback">{{ t('inventory.warehouse3d.unsupported') }}</span>
    </div>
    <div class="col" style="min-height: 0">
      <Warehouse3DView
        v-if="mode === '3d'"
        v-bind="threeProps" :scope="areas.length > 1 ? area.key : ''" :level="level?.key ?? null"
        @unsupported="onUnsupported"
      />
      <WarehouseMap v-else v-bind="$attrs" />
    </div>
  </div>
</template>

<script setup>
import { computed, ref, useAttrs, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import FloorSelect from './FloorSelect.vue'
import MapAreaSelect from './MapAreaSelect.vue'
import WarehouseMap from './WarehouseMap.vue'
import Warehouse3DView from './Warehouse3DView.vue'
import { useMapArea } from '../composables/useMapArea'
import { useMapLevel } from '../composables/useMapLevel'

defineOptions({ inheritAttrs: false })

// What the 3D view looks at. The 2D map highlights a location together with its parents, but the
// 3D view wants only the location itself (it turns the parents see-through), so callers say
// which locations and devices are the target. Without these it uses the 2D highlight.
const props = defineProps({
  targetZoneIds: { type: Array, default: null },
  targetDeviceIds: { type: Array, default: () => [] },
  targetStockKeys: { type: Array, default: () => [] },
})

const STORAGE_KEY = 'warehouseViewMode'
const attrs = useAttrs()
const { t } = useI18n()

function stored() {
  try { return localStorage.getItem(STORAGE_KEY) === '3d' ? '3d' : '2d' } catch { return '2d' }
}
const mode = ref(stored())
const fellBack = ref(false)

let falling = false
watch(mode, (value) => {
  if (falling) { falling = false; return } // a fallback is not the user's choice, so keep what they chose
  fellBack.value = false
  try { localStorage.setItem(STORAGE_KEY, value) } catch { /* private mode: not remembered */ }
})

function onUnsupported() {
  // Show the 2D map without forgetting the choice for browsers that can do 3D.
  fellBack.value = true
  falling = true
  mode.value = '2d'
}

// The 3D view takes the same data as the 2D map, under the names the map uses.
const targets = computed(() => props.targetZoneIds || attrs.highlightZoneIds || attrs['highlight-zone-ids'] || [])
const { areas, area, areaZones, showArea } = useMapArea({ zones: () => attrs.zones || [], highlightIds: () => targets.value })
const { levels, level, showLevel } = useMapLevel({ zones: () => areaZones.value, highlightIds: () => targets.value, all: true })
const threeProps = computed(() => ({
  zones: areaZones.value,
  devices: attrs.devices || [],
  products: attrs.products || [],
  // Only what is on this map: the camera would otherwise go to where the others would be.
  highlightZoneIds: areas.value.length > 1 ? targets.value.filter(id => areaZones.value.some(z => z.id === id)) : targets.value,
  selectedDeviceIds: props.targetDeviceIds,
  selectedStockKeys: props.targetStockKeys,
  siteId: attrs.siteId ?? attrs['site-id'] ?? null,
}))
</script>

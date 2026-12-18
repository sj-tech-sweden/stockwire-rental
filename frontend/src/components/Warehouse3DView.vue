<template>
  <div class="warehouse-3d">
    <div ref="host" class="warehouse-3d__canvas" data-test="warehouse-3d-canvas" />
    <q-inner-loading :showing="loading" />
    <q-chip v-if="plan && plan.total > plan.shown" dense class="warehouse-3d__cap" data-test="warehouse-3d-cap">
      {{ t('inventory.warehouse3d.showingOf', { shown: plan.shown, total: plan.total }) }}
    </q-chip>
    <q-btn
      v-if="!loading" dense flat round icon="center_focus_strong" class="warehouse-3d__reset"
      :aria-label="t('inventory.warehouse3d.recenter')" @click="frame(true)"
    >
      <q-tooltip>{{ t('inventory.warehouse3d.recenter') }}</q-tooltip>
    </q-btn>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useSitesStore } from '../stores/sites'
import { buildWarehouseScene, framingFor } from '../utils/warehouse-scene'
import { drawPlan } from '../utils/warehouse-plan'
import { webglSupported } from '../utils/warehouse-renderer'

const props = defineProps({
  zones: { type: Array, default: () => [] },
  devices: { type: Array, default: () => [] },
  products: { type: Array, default: () => [] },
  highlightZoneIds: { type: Array, default: () => [] },
  selectedDeviceIds: { type: Array, default: () => [] },
  openCaseIds: { type: Array, default: () => [] },
  siteId: { type: Number, default: null },
})
const emit = defineEmits(['unsupported', 'pick'])

const { t } = useI18n()
const sitesStore = useSitesStore()
let unmounted = false
const host = ref(null)
const loading = ref(true)
const view = shallowRef(null)
const plan = shallowRef(null)

const scene = computed(() => buildWarehouseScene({
  zones: props.zones, devices: props.devices, products: props.products, siteId: props.siteId,
  defaultSiteId: sitesStore.defaultSite?.id ?? null,
}))

function draw() {
  plan.value = drawPlan(scene.value, {
    highlightZoneIds: props.highlightZoneIds,
    selectedDeviceIds: props.selectedDeviceIds,
    openCaseIds: props.openCaseIds,
    devices: props.devices,
    products: props.products,
  })
  view.value?.setPlan(plan.value)
}

// Orbit to what is highlighted, or to the whole site when nothing is.
function frame(animate) {
  const ids = props.highlightZoneIds.length ? props.highlightZoneIds : scene.value.boxes.filter(b => b.depth === 0).map(b => b.zoneId)
  view.value?.flyTo(framingFor(scene.value, ids), animate)
}

onMounted(async () => {
  if (!webglSupported()) {
    emit('unsupported')
    return
  }
  try {
    const { createWarehouseRenderer } = await import('../utils/warehouse-renderer')
    const created = await createWarehouseRenderer(host.value, {
      onPick: picked => emit('pick', picked),
      onContextLost: () => emit('unsupported'),
    })
    if (unmounted) {
      // Closed while the chunk was loading: do not leave a WebGL context behind.
      created.dispose()
      return
    }
    view.value = created
    draw()
    frame(false)
  } catch {
    // The chunk could not load (offline, never cached) or WebGL failed: the 2D map takes over.
    if (!unmounted) emit('unsupported')
    return
  } finally {
    loading.value = false
  }
})

watch(scene, () => { draw() })
watch(() => [props.selectedDeviceIds, props.openCaseIds], draw)
// Compared by content: callers often pass a fresh array with the same ids on every render, and
// that must not throw the camera back to the default view.
watch(() => props.highlightZoneIds.join(','), () => { draw(); frame(true) })
// A different site, or zones arriving after the view opened, need the camera to find them.
watch(() => `${props.siteId}:${scene.value.boxes.length ? 1 : 0}`, () => { frame(false) })

onBeforeUnmount(() => {
  unmounted = true
  view.value?.dispose()
})
</script>

<style scoped>
.warehouse-3d { position: relative; width: 100%; height: 100%; min-height: 300px; }
.warehouse-3d__canvas { position: absolute; inset: 0; }
.warehouse-3d__cap { position: absolute; left: 8px; bottom: 8px; }
.warehouse-3d__reset { position: absolute; right: 8px; top: 8px; }
</style>

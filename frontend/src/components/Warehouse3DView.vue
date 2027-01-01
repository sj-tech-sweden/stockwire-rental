<template>
  <div class="warehouse-3d">
    <div ref="host" class="warehouse-3d__canvas" data-test="warehouse-3d-canvas" />
    <q-inner-loading :showing="loading" />
    <svg v-if="!loading && !walking" class="warehouse-3d__compass" viewBox="-30 -30 60 60" data-test="axes-compass" aria-hidden="true">
      <g v-for="axis in compass" :key="axis.name">
        <line x1="0" y1="0" :x2="axis.x" :y2="axis.y" :stroke="axis.color" stroke-width="2.5" stroke-linecap="round" />
        <text :x="axis.x * 1.3" :y="axis.y * 1.3" :fill="axis.color" text-anchor="middle" dominant-baseline="middle" font-size="10" font-weight="700">{{ axis.name.toUpperCase() }}</text>
      </g>
    </svg>
    <q-chip v-if="plan && plan.total > plan.shown" dense class="warehouse-3d__cap" data-test="warehouse-3d-cap">
      {{ t('inventory.warehouse3d.showingOf', { shown: plan.shown, total: plan.total }) }}
    </q-chip>
    <div v-if="!loading" class="warehouse-3d__buttons column items-end q-gutter-xs">
      <q-btn
        v-if="!walking" dense flat round icon="center_focus_strong"
        :aria-label="t('inventory.warehouse3d.recenter')" @click="frame(true)"
      >
        <q-tooltip>{{ t('inventory.warehouse3d.recenter') }}</q-tooltip>
      </q-btn>
      <q-btn
        dense :flat="!walking" round :color="walking ? 'primary' : undefined" icon="directions_walk"
        :aria-label="walking ? t('inventory.warehouse3d.walkExit') : t('inventory.warehouse3d.walk')"
        data-test="walk-toggle" :disable="editing && !walking" @click="toggleWalk"
      >
        <q-tooltip>{{ walking ? t('inventory.warehouse3d.walkExit') : t('inventory.warehouse3d.walk') }}</q-tooltip>
      </q-btn>
    </div>
    <div v-if="walking && elevator" class="warehouse-3d__elevator column q-gutter-xs" data-test="elevator">
      <q-btn
        v-for="stop in elevator.stops" :key="stop.z" dense no-caps unelevated icon="elevator" :label="stop.label"
        :color="stop.here ? 'primary' : 'grey-9'" text-color="white" @click="ride(stop.z)"
      />
    </div>
    <template v-if="walking">
      <div class="warehouse-3d__hint text-caption" data-test="walk-hint">{{ t('inventory.warehouse3d.walkHint') }}</div>
      <div class="warehouse-3d__pad" data-test="walk-pad">
        <q-btn
          v-for="b in padButtons" :key="b.name" round dense color="grey-9" text-color="white" :icon="b.icon"
          :class="`warehouse-3d__pad-${b.name}`" :aria-label="t(`inventory.warehouse3d.${b.label}`)"
          @pointerdown.prevent="hold(b.name)" @pointerup="release(b.name)" @pointerleave="release(b.name)" @pointercancel="release(b.name)"
        />
        <q-btn
          round dense :color="running ? 'primary' : 'grey-9'" text-color="white" icon="bolt" class="warehouse-3d__pad-run"
          :aria-label="t('inventory.warehouse3d.run')" @click="running = !running; applyPad()"
        />
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../stores/inventory'
import { useProductModelsStore } from '../stores/productModels'
import { useStockLevels } from '../composables/useStockLevels'
import { useSitesStore } from '../stores/sites'
import { modelToDraw } from '../utils/product-models'
import { isConnector, levelChoiceOf, levelName, levelParts, levelWith, levelsOf } from '../utils/building-floors'
import { buildWarehouseScene, framingFor } from '../utils/warehouse-scene'
import { drawPlan } from '../utils/warehouse-plan'
import { elevatorAt, walkBounds, walkColliders, walkStartFor, walkSurfaces, walkWalls } from '../utils/warehouse-walk'
import { webglSupported } from '../utils/warehouse-renderer'

const props = defineProps({
  zones: { type: Array, default: () => [] },
  devices: { type: Array, default: () => [] },
  products: { type: Array, default: () => [] },
  stockLevels: { type: Array, default: null }, // those of the store, unless a draft changes them
  highlightZoneIds: { type: Array, default: () => [] },
  selectedDeviceIds: { type: Array, default: () => [] },
  selectedStockKeys: { type: Array, default: () => [] }, // piles counted by quantity, see stockKey()
  openCaseIds: { type: Array, default: () => [] },
  siteId: { type: Number, default: null },
  scope: { type: String, default: '' }, // which part of the site the caller passes: another one moves the camera
  level: { type: String, default: null }, // the floor shown (see levelsOf); all of them when null
  drawZ: { type: Number, default: 0 }, // the height of the floor that is drawn on
  // Editing the layout: the location being edited and where its drag handles stand.
  editing: Boolean,
  editZoneId: { type: Number, default: null },
  editHandles: { type: Array, default: () => [] },
  editBaseZ: { type: Number, default: 0 },
  editItemId: { type: String, default: null }, // a drawn device being edited (its parts are grabbed, not the location's)
  drawing: Boolean,
  drawKind: { type: String, default: 'rect' },
  sketch: { type: Object, default: null }, // the outline being drawn: { points, hover }
  reference: { type: Object, default: null }, // the picture to trace over: { url, x, y, width, rotation, opacity }
  measures: { type: Array, default: () => [] }, // lines with a label to draw: { from, to, label }
})
const emit = defineEmits(['unsupported', 'pick', 'edit-drag', 'axes', 'models-failed'])

const { t } = useI18n()
const sitesStore = useSitesStore()
const modelsStore = useProductModelsStore()
const inventoryStore = useInventoryStore()
useStockLevels()
let unmounted = false
const host = ref(null)
const loading = ref(true)
const view = shallowRef(null)
const plan = shallowRef(null)
const walking = ref(false)
const axes = ref({ x: [1, 0], y: [0, 1], z: [0, -1] })
const compass = computed(() => [
  { name: 'x', color: '#d32f2f', x: axes.value.x[0] * 20, y: axes.value.x[1] * 20 },
  { name: 'y', color: '#2e7d32', x: axes.value.y[0] * 20, y: axes.value.y[1] * 20 },
  { name: 'z', color: '#1976d2', x: axes.value.z[0] * 20, y: axes.value.z[1] * 20 },
])
const running = ref(false)

const padButtons = [
  { name: 'forward', icon: 'keyboard_arrow_up', label: 'moveForward', state: { forward: 1 } },
  { name: 'back', icon: 'keyboard_arrow_down', label: 'moveBack', state: { forward: -1 } },
  { name: 'left', icon: 'keyboard_arrow_left', label: 'moveLeft', state: { right: -1 } },
  { name: 'right', icon: 'keyboard_arrow_right', label: 'moveRight', state: { right: 1 } },
]
// Each held button counts on its own, so two thumbs can walk forward and turn at once.
const pressed = new Set()
function applyPad() {
  let forward = 0
  let right = 0
  for (const name of pressed) {
    const state = padButtons.find(b => b.name === name).state
    forward += state.forward || 0
    right += state.right || 0
  }
  view.value?.setMove({ forward: Math.max(-1, Math.min(1, forward)), right: Math.max(-1, Math.min(1, right)), run: running.value })
}
function hold(name) {
  pressed.add(name)
  applyPad()
}
function release(name) {
  pressed.delete(name)
  applyPad()
}

function beginWalk() {
  // What is highlighted on another floor than the one shown, or the building itself, would hold you there.
  const levels = levelsOf(props.zones)
  // Stairs and elevators are on every floor they reach.
  const passing = new Set(props.zones.filter(zone => isConnector(zone) && shownParts.value?.own.has(zone.id)).map(zone => zone.id))
  const isHere = id => passing.has(id) || levelWith(levels, levelChoiceOf(props.zones, id))?.key === shownLevel.value.key
  const highlights = shownLevel.value ? props.highlightZoneIds.filter(isHere) : props.highlightZoneIds
  const start = walkStartFor(scene.value, highlights, (shownLevel.value?.floors || []).map(zone => zone.id))
  const surfaces = walkSurfaces(scene.value)
  view.value?.startWalk(start, walkColliders(scene.value), walkBounds(scene.value, start), walkWalls(scene.value, { all: true }), surfaces)
  walkingIn = surfaces
  onWalk(start)
}
// In an elevator you choose where to go.
const elevator = shallowRef(null)
let walkingIn = null
let walkedTo = null
function onWalk(at) {
  walkedTo = at
  const found = walkingIn && elevatorAt(walkingIn, at)
  if (!found) { elevator.value = null; return }
  const here = found.stops.reduce((best, stop) => (Math.abs(stop.z - at.z) < Math.abs(best.z - at.z) ? stop : best))
  if (elevator.value?.id === found.zoneId && elevator.value.at === here.z) return
  elevator.value = {
    id: found.zoneId, at: here.z,
    stops: [...found.stops].reverse().map(stop => ({ z: stop.z, here: stop === here, label: levelName({ floors: stop.floor ? [stop.floor] : [] }, t) })),
  }
}
function ride(z) {
  view.value?.rideTo(z)
  onWalk({ ...walkedTo, z })
}
function toggleWalk() {
  if (walking.value) {
    view.value?.stopWalk()
    pressed.clear()
    walking.value = false
    running.value = false
    elevator.value = null
    draw()
    frame(true)
  } else {
    walking.value = true
    draw() // every floor, so there is something at the top of the stairs
    beginWalk()
  }
}

const scene = computed(() => buildWarehouseScene({
  zones: props.zones, devices: props.devices, products: props.products, stockLevels: props.stockLevels || inventoryStore.stockLevels, siteId: props.siteId,
  defaultSiteId: sitesStore.defaultSite?.id ?? null,
}))

const shownLevel = computed(() => levelWith(levelsOf(props.zones), props.level))
const shownParts = computed(() => (shownLevel.value ? levelParts(props.zones, shownLevel.value) : null))

// The model each product is drawn with; a new function when a model or category changes, to draw again.
const modelFor = computed(() => {
  const index = modelsStore.index
  const categoriesById = new Map((inventoryStore.categories || []).map(category => [category.id, category]))
  return product => modelToDraw(product, index, categoriesById)
})

function draw() {
  plan.value = drawPlan(scene.value, {
    highlightZoneIds: props.highlightZoneIds,
    selectedDeviceIds: props.selectedDeviceIds,
    selectedStockKeys: props.selectedStockKeys,
    openCaseIds: props.openCaseIds,
    devices: props.devices,
    products: props.products,
    modelFor: modelFor.value,
    ...(walking.value ? { solidFloors: true } : { level: shownParts.value, levelZ: shownLevel.value?.z ?? 0 }),
  })
  view.value?.setPlan(plan.value, scene.value.bounds)
}

// Orbit to what is highlighted, or to the whole site when nothing is.
function frame(animate) {
  const ids = props.highlightZoneIds.length ? props.highlightZoneIds : scene.value.boxes.filter(b => b.depth === 0).map(b => b.zoneId)
  view.value?.flyTo(framingFor(scene.value, ids, props.selectedDeviceIds, { stockKeys: props.selectedStockKeys }), animate)
}

watch(() => modelsStore.connections, () => view.value?.retryModels())

onMounted(async () => {
  if (!webglSupported()) {
    emit('unsupported')
    return
  }
  // Without the list of models everything is still drawn, as boxes and flight cases.
  modelsStore.ensureLoaded().catch(() => {})
  try {
    const { createWarehouseRenderer } = await import('../utils/warehouse-renderer')
    const created = await createWarehouseRenderer(host.value, {
      onWalk,
      onPick: picked => emit('pick', picked),
      onEditDrag: event => emit('edit-drag', event),
      onAxes: value => { axes.value = value; emit('axes', value) },
      onContextLost: () => emit('unsupported'),
      loadModel: modelsStore.loadFile,
      onModelsFailed: ids => emit('models-failed', ids),
    })
    if (unmounted) {
      // Closed while the chunk was loading: do not leave a WebGL context behind.
      created.dispose()
      return
    }
    view.value = created
    pushEdit()
    view.value.setDraw(props.drawing, props.drawKind, props.drawZ)
    pushOverlay()
    view.value.setReference(props.reference)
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

function pushEdit() {
  view.value?.setEdit(props.editZoneId == null ? null : { zoneId: props.editZoneId, itemId: props.editItemId, handles: props.editHandles, baseZ: props.editBaseZ })
}
watch(() => [props.editZoneId, props.editItemId, props.editHandles, props.editBaseZ], pushEdit)
watch(() => [props.drawing, props.drawKind, props.drawZ], ([on, kind, z]) => view.value?.setDraw(on, kind, z))
function pushOverlay() {
  view.value?.setOverlay({ sketch: props.sketch, measures: props.measures })
}
watch(() => [props.sketch, props.measures], pushOverlay)
watch(() => props.reference, value => view.value?.setReference(value))
// Several things can change in one go (the zones, the selection) and a drag changes them many times
// a second: draw once per frame, with the latest.
let drawQueued = false
function scheduleDraw() {
  if (drawQueued) return
  drawQueued = true
  const run = () => {
    drawQueued = false
    if (!unmounted) draw()
  }
  if (typeof requestAnimationFrame === 'function') requestAnimationFrame(run)
  else Promise.resolve().then(run)
}
watch([scene, modelFor, shownParts], scheduleDraw)
// Another floor chosen while walking: go there.
watch(() => props.level, () => {
  if (!walking.value) return
  if (shownLevel.value || !props.highlightZoneIds.length) beginWalk()
})
watch(() => [props.selectedDeviceIds, props.selectedStockKeys, props.openCaseIds], scheduleDraw)
// Selecting devices or piles: orbit to them, not to the (maybe much larger) location they are in.
watch(() => [...props.selectedDeviceIds, ...props.selectedStockKeys].join(','), (ids) => {
  if (!ids) return
  if (walking.value) beginWalk()
  else frame(true)
})
// Editing needs the orbit view: walking stops when the editor opens.
watch(() => props.editing, (on) => {
  if (on && walking.value) toggleWalk()
})
// Compared by content: callers often pass a fresh array with the same ids on every render, and
// that must not throw the camera back to the default view.
watch(() => props.highlightZoneIds.join(','), () => {
  draw()
  // Walking: go and stand in front of what was picked. Otherwise orbit to it.
  if (walking.value) beginWalk()
  else frame(true)
})
// A different site or warehouse, or zones arriving after the view opened, need the camera to find them.
watch(() => `${props.siteId}:${props.scope}:${scene.value.boxes.length ? 1 : 0}`, () => {
  if (walking.value) beginWalk()
  else frame(false)
})

onBeforeUnmount(() => {
  unmounted = true
  view.value?.dispose()
})
</script>

<style scoped>
.warehouse-3d { position: relative; width: 100%; height: 100%; min-height: 300px; }
.warehouse-3d__canvas { position: absolute; inset: 0; }
.warehouse-3d__compass { position: absolute; left: 8px; top: 8px; width: 60px; height: 60px; pointer-events: none; background: rgba(255, 255, 255, 0.55); border-radius: 50%; }
.body--dark .warehouse-3d__compass { background: rgba(0, 0, 0, 0.35); }
.warehouse-3d__cap { position: absolute; left: 8px; bottom: 8px; }
.warehouse-3d__buttons { position: absolute; right: 8px; top: 8px; }
.warehouse-3d__hint { position: absolute; left: 50%; transform: translateX(-50%); bottom: 8px; background: rgba(17, 24, 29, 0.7); color: #fff; padding: 2px 10px; border-radius: 10px; pointer-events: none; max-width: 90%; text-align: center; }
.warehouse-3d__elevator { position: absolute; right: 8px; bottom: 40px; max-height: 60%; overflow: auto; flex-wrap: nowrap; }
.warehouse-3d__pad { position: absolute; left: 12px; bottom: 40px; width: 132px; height: 132px; touch-action: none; user-select: none; }
.warehouse-3d__pad .q-btn { position: absolute; opacity: 0.85; }
.warehouse-3d__pad-forward { left: 44px; top: 0; }
.warehouse-3d__pad-back { left: 44px; bottom: 0; }
.warehouse-3d__pad-left { left: 0; top: 44px; }
.warehouse-3d__pad-right { right: 0; top: 44px; }
.warehouse-3d__pad-run { left: 44px; top: 44px; }
</style>

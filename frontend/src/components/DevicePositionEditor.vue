<template>
  <div class="position-editor q-pa-sm rounded-borders q-mt-sm" data-test="position-editor">
    <div class="text-subtitle2">{{ title }}</div>
    <div v-if="!targets.length" class="text-caption text-grey-7" data-test="position-in-case">{{ t('inventory.warehouse3d.positionInCase') }}</div>
    <div v-else-if="inBin" class="text-caption text-grey-7" data-test="position-in-bin">{{ t('inventory.warehouse3d.positionInBin') }}</div>
    <template v-else>
      <div class="text-caption text-grey-7">
        <template v-if="!single">{{ t('inventory.warehouse3d.positionMany') }}</template>
        <template v-else>{{ centred ? t('inventory.warehouse3d.positionCentred') : t('inventory.warehouse3d.positionHint') }}</template>
      </div>
      <div v-if="single" class="row q-col-gutter-sm q-mt-none items-center">
        <div class="col-4">
          <CalcInput v-model="x" integer :label="t('inventory.warehouse3d.positionX')" suffix="cm" :disable="!canEdit" data-test="position-x" @commit="save" />
        </div>
        <div class="col-4">
          <CalcInput v-model="y" integer :label="t('inventory.warehouse3d.positionY')" suffix="cm" :disable="!canEdit" data-test="position-y" @commit="save" />
        </div>
        <div class="col-4">
          <CalcInput v-model="rotation" integer :label="t('inventory.warehouse3d.positionRotation')" suffix="°" :disable="!canEdit" data-test="position-rotation" @commit="save" />
        </div>
      </div>
      <div v-if="single && stacking" class="row q-col-gutter-sm q-mt-none items-center" data-test="stacking">
        <div class="col-4">
          <CalcInput v-model="raised" integer :min="0" :label="t('inventory.warehouse3d.editor.raised')" suffix="cm" :disable="!canEdit" data-test="position-raised" @commit="saveStacking" />
        </div>
        <div class="col-8">
          <q-select
            v-model="support" :options="stackOptions" emit-value map-options clearable dense outlined :label="t('inventory.warehouse3d.editor.stackedOn')"
            :disable="!canEdit" data-test="position-support" @update:model-value="saveStacking"
          />
        </div>
      </div>
      <div class="row items-center q-gutter-xs q-mt-xs">
        <q-btn dense flat round color="primary" icon="arrow_back" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionLeft')" data-test="nudge-left" @click="nudgeWay('left')" />
        <q-btn dense flat round color="primary" icon="arrow_upward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionBack')" data-test="nudge-up" @click="nudgeWay('up')" />
        <q-btn dense flat round color="primary" icon="arrow_downward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionFront')" data-test="nudge-down" @click="nudgeWay('down')" />
        <q-btn dense flat round color="primary" icon="arrow_forward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionRight')" data-test="nudge-right" @click="nudgeWay('right')" />
        <CalcInput v-model="step" integer live class="position-editor__step" :label="t('inventory.warehouse3d.positionStep')" suffix="cm" data-test="position-step" />
        <q-separator vertical class="q-mx-xs" />
        <q-btn dense flat round color="primary" icon="rotate_left" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.rotateLeft')" data-test="rotate-left" @click="turn(-ROTATE_STEP)" />
        <q-btn dense flat round color="primary" icon="rotate_right" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.rotateRight')" data-test="rotate-right" @click="turn(ROTATE_STEP)" />
        <q-space />
        <q-btn dense flat no-caps color="primary" icon="center_focus_strong" :label="t('inventory.warehouse3d.positionCentre')" :disable="!canEdit || centred" data-test="centre" @click="centre" />
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import CalcInput from './CalcInput.vue'
import { useQuasar } from 'quasar'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { hasMapPosition } from '../utils/warehouse-scene'
import { deviceLabel } from '../utils/warehouse-devices'
import { isPileId, screenNudge } from '../utils/device-editor'

// Where the selected devices stand in their locations: centimetres from the middle of the
// location's floor, and a turn. No position means the middle, which is where things stand unless
// you move them (a case or something on the warehouse floor, say). With one device the values can
// be typed; with several, the buttons move and turn all of them together, each from where it is.
const ROTATE_STEP = 15
const props = defineProps({
  devices: { type: Array, required: true }, // or a pile counted by quantity, from pilesOf()
  // Where the 3D view draws each device now (cm from the middle of its location), for the ones
  // with no position of their own, so a move or a turn starts from where they are.
  drawn: { type: Map, default: () => new Map() },
  // The contents of a bin are drawn as one fill, so a position means nothing there.
  inBin: Boolean,
  // In the layout editor: edits go to its draft (emitted as `change`) instead of being saved at once,
  // and a device can be raised and stacked on another.
  draftMode: Boolean,
  stacking: Boolean,
  stackOptions: { type: Array, default: () => [] }, // the devices in the same location it can stand on
  // Where the plan's X and Y run on the screen, and how the location is turned: the arrows then go the way they point on screen.
  viewAxes: { type: Object, default: null },
  frameRotation: { type: Number, default: 0 },
})
const emit = defineEmits(['change'])
const { t } = useI18n()
const $q = useQuasar()
const auth = useAuthStore()
const store = useInventoryStore()

const x = ref(0)
const y = ref(0)
const rotation = ref(0)
const raised = ref(0)
const support = ref(null)
const step = ref(10)
const canEdit = computed(() => auth.canEdit)
// A device packed in a case has no spot of its own: it stands where its case does.
const targets = computed(() => props.devices.filter(device => device.case_device_id == null))
const single = computed(() => targets.value.length === 1)
const title = computed(() => (single.value
  ? t('inventory.warehouse3d.positionTitle', { device: deviceLabel(targets.value[0]) })
  : t('inventory.warehouse3d.positionTitleMany', { count: targets.value.length || props.devices.length }, targets.value.length || props.devices.length)))
const centred = computed(() => targets.value.every(device => !hasMapPosition(device)))
const stepCm = computed(() => (Number.isInteger(step.value) && step.value > 0 ? step.value : 10))
// Where a device is now: its own position, or where the view draws it.
function currentOf(device) {
  const spot = props.drawn.get(device.id)
  return { x: device.map_x ?? spot?.x ?? 0, y: device.map_y ?? spot?.y ?? 0, rotation: device.map_rotation ?? 0, z: device.map_z ?? 0, support: device.map_on_device_id ?? null }
}
const stored = computed(() => (targets.value[0] ? currentOf(targets.value[0]) : { x: 0, y: 0, rotation: 0, z: 0, support: null }))
const valid = computed(() => Number.isInteger(x.value) && Number.isInteger(y.value) && Number.isInteger(rotation.value)
  && Math.abs(x.value) <= 100000 && Math.abs(y.value) <= 100000)
const stackDirty = computed(() => props.stacking && (raised.value !== stored.value.z || (support.value ?? null) !== stored.value.support))
const dirty = computed(() => x.value !== stored.value.x || y.value !== stored.value.y || normalRotation(rotation.value) !== stored.value.rotation)

// Rotation is kept 0-359, whatever was typed or nudged past either end.
function normalRotation(value) {
  return Number.isInteger(value) ? ((value % 360) + 360) % 360 : 0
}
const clampCm = value => Math.max(-100000, Math.min(100000, value))

// Only when the stored values really change, so a refresh from elsewhere does not wipe what is
// being typed.
watch(() => targets.value.map(d => `${d.id}:${d.map_x}:${d.map_y}:${d.map_rotation}:${d.map_z}:${d.map_on_device_id}:${props.drawn.get(d.id)?.x}:${props.drawn.get(d.id)?.y}`).join('|'), () => {
  x.value = stored.value.x
  y.value = stored.value.y
  rotation.value = stored.value.rotation
  raised.value = stored.value.z
  support.value = stored.value.support
}, { immediate: true })

async function persist(changes) {
  if (props.draftMode) {
    emit('change', changes)
    return
  }
  const results = await Promise.allSettled(changes.map(({ id, payload }) => {
    const pile = isPileId(id) && props.devices.find(item => item.id === id)
    return pile ? store.placeBulkStock(pile.product_id, pile.zone_id, payload) : store.updateDevice(id, payload)
  }))
  const failed = results.filter(result => result.status === 'rejected')
  if (!failed.length) return
  const detail = failed[0].reason?.response?.data?.detail
  $q.notify({ type: 'negative', message: changes.length > 1 ? t('inventory.warehouse3d.positionPartlyFailed', { failed: failed.length, total: changes.length }) : (detail || t('app.actions.saveFailed')) })
  // Some may have been applied: show what the server has.
  try { await store.fetchAll() } catch { /* offline: the queue keeps the rest */ }
}

// Saved when a value is committed (Enter, or leaving the field), so there is no Save button to forget.
function save() {
  if (!canEdit.value || !single.value || !valid.value || !dirty.value) return
  rotation.value = normalRotation(rotation.value)
  return persist([{ id: targets.value[0].id, payload: { map_x: x.value, map_y: y.value, map_rotation: rotation.value } }])
}

// Raising and stacking are saved on their own: a device with no spot of its own that is put on
// another stays centred on it.
function saveStacking() {
  if (!canEdit.value || !single.value || !stackDirty.value) return
  const z = Number.isInteger(raised.value) && raised.value > 0 ? raised.value : 0
  return persist([{ id: targets.value[0].id, payload: { map_z: z, map_on_device_id: support.value ?? null } }])
}

// Several devices: each moves by the same amount from wherever it is now.
function shift(dx, dy, dr) {
  return persist(targets.value.map((device) => {
    const now = currentOf(device)
    return { id: device.id, payload: { map_x: clampCm(now.x + dx), map_y: clampCm(now.y + dy), map_rotation: normalRotation(now.rotation + dr) } }
  }))
}

function nudgeWay(way) {
  const [ux, uy] = screenNudge(way, props.viewAxes, props.frameRotation)
  return nudge(ux * stepCm.value, uy * stepCm.value)
}
function nudge(dx, dy) {
  if (!canEdit.value) return
  if (!single.value) return shift(dx, dy, 0)
  x.value = (Number.isInteger(x.value) ? x.value : 0) + dx
  y.value = (Number.isInteger(y.value) ? y.value : 0) + dy
  return save()
}

function turn(delta) {
  if (!canEdit.value) return
  if (!single.value) return shift(0, 0, delta)
  rotation.value = normalRotation((Number.isInteger(rotation.value) ? rotation.value : 0) + delta)
  return save()
}

function centre() {
  x.value = 0
  y.value = 0
  rotation.value = 0
  return persist(targets.value.map(device => ({ id: device.id, payload: { map_x: null, map_y: null, map_rotation: null } })))
}
</script>

<style scoped>
/* A tint over whatever is behind, so it follows light and dark mode. */
.position-editor__step { width: 96px; }
.position-editor { background: rgba(128, 128, 128, 0.12); border: 1px solid rgba(128, 128, 128, 0.3); }
</style>

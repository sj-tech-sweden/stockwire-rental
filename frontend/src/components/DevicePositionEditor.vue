<template>
  <div class="position-editor q-pa-sm rounded-borders q-mt-sm" data-test="position-editor">
    <div class="text-subtitle2">{{ t('inventory.warehouse3d.positionTitle', { device: label }) }}</div>
    <div v-if="inCase" class="text-caption text-grey-7" data-test="position-in-case">{{ t('inventory.warehouse3d.positionInCase') }}</div>
    <template v-else>
      <div class="text-caption text-grey-7">
        {{ centred ? t('inventory.warehouse3d.positionCentred') : t('inventory.warehouse3d.positionHint') }}
      </div>
      <div class="row q-col-gutter-sm q-mt-none items-center">
        <div class="col-4">
          <q-input v-model.number="x" type="number" step="10" dense outlined :label="t('inventory.warehouse3d.positionX')" suffix="cm" :disable="!canEdit" data-test="position-x" @blur="save" @keyup.enter="save" />
        </div>
        <div class="col-4">
          <q-input v-model.number="y" type="number" step="10" dense outlined :label="t('inventory.warehouse3d.positionY')" suffix="cm" :disable="!canEdit" data-test="position-y" @blur="save" @keyup.enter="save" />
        </div>
        <div class="col-4">
          <q-input v-model.number="rotation" type="number" step="15" min="0" max="359" dense outlined :label="t('inventory.warehouse3d.positionRotation')" suffix="°" :disable="!canEdit" data-test="position-rotation" @blur="save" @keyup.enter="save" />
        </div>
      </div>
      <div class="row items-center q-gutter-xs q-mt-xs">
        <q-btn dense flat round color="primary" icon="arrow_back" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionLeft')" data-test="nudge-left" @click="nudge(-STEP, 0)" />
        <q-btn dense flat round color="primary" icon="arrow_upward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionBack')" data-test="nudge-up" @click="nudge(0, -STEP)" />
        <q-btn dense flat round color="primary" icon="arrow_downward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionFront')" data-test="nudge-down" @click="nudge(0, STEP)" />
        <q-btn dense flat round color="primary" icon="arrow_forward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionRight')" data-test="nudge-right" @click="nudge(STEP, 0)" />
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
import { useQuasar } from 'quasar'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { hasMapPosition } from '../utils/warehouse-scene'
import { deviceLabel } from '../utils/warehouse-devices'

// Where one device stands in its location: centimetres from the middle of the location's floor.
// No position means the middle, which is where things stand unless you move them (a case or
// something on the warehouse floor, say).
const STEP = 10
const ROTATE_STEP = 15
const props = defineProps({ device: { type: Object, required: true } })
const { t } = useI18n()
const $q = useQuasar()
const auth = useAuthStore()
const store = useInventoryStore()

const x = ref(0)
const y = ref(0)
const rotation = ref(0)
const canEdit = computed(() => auth.canEdit)
const label = computed(() => deviceLabel(props.device))
const inCase = computed(() => props.device.case_device_id != null)
const centred = computed(() => !hasMapPosition(props.device))
const stored = computed(() => ({ x: props.device.map_x ?? 0, y: props.device.map_y ?? 0, rotation: props.device.map_rotation ?? 0 }))
const valid = computed(() => Number.isInteger(x.value) && Number.isInteger(y.value) && Number.isInteger(rotation.value)
  && Math.abs(x.value) <= 100000 && Math.abs(y.value) <= 100000)
const dirty = computed(() => x.value !== stored.value.x || y.value !== stored.value.y || normalRotation(rotation.value) !== stored.value.rotation)

// Rotation is kept 0-359, whatever was typed or nudged past either end.
function normalRotation(value) {
  return Number.isInteger(value) ? ((value % 360) + 360) % 360 : 0
}

watch(() => [props.device.id, props.device.map_x, props.device.map_y, props.device.map_rotation], () => {
  x.value = stored.value.x
  y.value = stored.value.y
  rotation.value = stored.value.rotation
}, { immediate: true })

async function persist(payload) {
  try {
    await store.updateDevice(props.device.id, payload)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
  }
}

// Saved when a value is committed (Enter, or leaving the field), so there is no Save button to forget.
function save() {
  if (!canEdit.value || !valid.value || !dirty.value) return
  rotation.value = normalRotation(rotation.value)
  return persist({ map_x: x.value, map_y: y.value, map_rotation: rotation.value })
}

function nudge(dx, dy) {
  x.value = (Number.isInteger(x.value) ? x.value : 0) + dx
  y.value = (Number.isInteger(y.value) ? y.value : 0) + dy
  return save()
}

function turn(delta) {
  rotation.value = normalRotation((Number.isInteger(rotation.value) ? rotation.value : 0) + delta)
  return save()
}

function centre() {
  x.value = 0
  y.value = 0
  rotation.value = 0
  return persist({ map_x: null, map_y: null, map_rotation: null })
}
</script>

<style scoped>
/* A tint over whatever is behind, so it follows light and dark mode. */
.position-editor { background: rgba(128, 128, 128, 0.12); border: 1px solid rgba(128, 128, 128, 0.3); }
</style>

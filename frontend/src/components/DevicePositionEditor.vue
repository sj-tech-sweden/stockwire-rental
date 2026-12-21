<template>
  <div class="q-pa-sm bg-grey-1 rounded-borders q-mt-sm" data-test="position-editor">
    <div class="text-subtitle2">{{ t('inventory.warehouse3d.positionTitle', { device: label }) }}</div>
    <div v-if="inCase" class="text-caption text-grey-7" data-test="position-in-case">{{ t('inventory.warehouse3d.positionInCase') }}</div>
    <template v-else>
      <div class="text-caption text-grey-7">
        {{ centred ? t('inventory.warehouse3d.positionCentred') : t('inventory.warehouse3d.positionHint') }}
      </div>
      <div class="row q-col-gutter-sm q-mt-none items-center">
        <div class="col-6">
          <q-input v-model.number="x" type="number" step="10" dense outlined :label="t('inventory.warehouse3d.positionX')" suffix="cm" :disable="!canEdit" data-test="position-x" @keyup.enter="save" />
        </div>
        <div class="col-6">
          <q-input v-model.number="y" type="number" step="10" dense outlined :label="t('inventory.warehouse3d.positionY')" suffix="cm" :disable="!canEdit" data-test="position-y" @keyup.enter="save" />
        </div>
      </div>
      <div class="row items-center q-gutter-xs q-mt-xs">
        <q-btn dense flat round icon="arrow_back" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionLeft')" data-test="nudge-left" @click="nudge(-STEP, 0)" />
        <q-btn dense flat round icon="arrow_upward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionBack')" data-test="nudge-up" @click="nudge(0, -STEP)" />
        <q-btn dense flat round icon="arrow_downward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionFront')" data-test="nudge-down" @click="nudge(0, STEP)" />
        <q-btn dense flat round icon="arrow_forward" :disable="!canEdit" :aria-label="t('inventory.warehouse3d.positionRight')" data-test="nudge-right" @click="nudge(STEP, 0)" />
        <q-space />
        <q-btn dense flat no-caps icon="center_focus_strong" :label="t('inventory.warehouse3d.positionCentre')" :disable="!canEdit || centred" data-test="centre" @click="centre" />
        <q-btn dense unelevated no-caps color="primary" :label="t('app.actions.save')" :disable="!canEdit || !dirty || !valid" data-test="save-position" @click="save" />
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
const props = defineProps({ device: { type: Object, required: true } })
const { t } = useI18n()
const $q = useQuasar()
const auth = useAuthStore()
const store = useInventoryStore()

const x = ref(0)
const y = ref(0)
const canEdit = computed(() => auth.canEdit)
const label = computed(() => deviceLabel(props.device))
const inCase = computed(() => props.device.case_device_id != null)
const centred = computed(() => !hasMapPosition(props.device))
const valid = computed(() => Number.isInteger(x.value) && Number.isInteger(y.value) && Math.abs(x.value) <= 100000 && Math.abs(y.value) <= 100000)
const dirty = computed(() => x.value !== (props.device.map_x ?? 0) || y.value !== (props.device.map_y ?? 0) || (centred.value && (x.value !== 0 || y.value !== 0)))

watch(() => [props.device.id, props.device.map_x, props.device.map_y], () => {
  x.value = props.device.map_x ?? 0
  y.value = props.device.map_y ?? 0
}, { immediate: true })

async function persist(payload) {
  try {
    await store.updateDevice(props.device.id, payload)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
  }
}

function save() {
  if (!canEdit.value || !valid.value || !dirty.value) return
  return persist({ map_x: x.value, map_y: y.value })
}

function nudge(dx, dy) {
  x.value = (Number.isInteger(x.value) ? x.value : 0) + dx
  y.value = (Number.isInteger(y.value) ? y.value : 0) + dy
  return save()
}

function centre() {
  x.value = 0
  y.value = 0
  return persist({ map_x: null, map_y: null })
}
</script>

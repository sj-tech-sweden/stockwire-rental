<template>
  <div class="layout-panel" data-test="layout-panel">
    <div class="row items-center q-gutter-xs q-mb-sm">
      <q-btn dense flat round icon="undo" :disable="!canUndo" :aria-label="t('inventory.warehouse3d.editor.undo')" data-test="undo" @click="emit('undo')" />
      <q-btn dense flat round icon="redo" :disable="!canRedo" :aria-label="t('inventory.warehouse3d.editor.redo')" data-test="redo" @click="emit('redo')" />
      <q-space />
      <q-btn dense flat no-caps :label="t('inventory.warehouse3d.editor.discard')" :disable="!changeCount || saving" data-test="discard" @click="emit('discard')" />
      <q-btn dense unelevated no-caps color="primary" :label="t('inventory.warehouse3d.editor.save', { count: changeCount }, changeCount)" :disable="!changeCount" :loading="saving" data-test="save-layout" @click="emit('save')" />
    </div>

    <div class="row items-center q-gutter-xs q-mb-sm" data-test="draw-row">
      <q-select
        v-model="type" :options="typeOptions" emit-value map-options dense outlined class="layout-panel__type"
        :label="t('inventory.zoneType')" data-test="draw-type"
      />
      <q-btn
        dense unelevated no-caps :color="drawing ? 'orange' : 'primary'" :icon="drawing ? 'close' : 'add_box'"
        :label="drawing ? t('common.cancel') : t('inventory.warehouse3d.editor.draw')" data-test="draw-toggle"
        @click="drawing ? emit('cancel-draw') : emit('draw', type, 'rect')"
      />
      <q-btn
        v-if="!drawing" dense flat no-caps color="primary" icon="polyline" :label="type === 'floor' ? t('inventory.floors.drawOutline') : t('inventory.warehouse3d.editor.drawRoom')" data-test="draw-room"
        @click="emit('draw', type === 'floor' ? 'floor' : 'warehouse', 'poly')"
      />
      <q-btn
        v-if="!drawing" dense flat no-caps color="primary" icon="upload_file" :label="t('inventory.warehouse3d.dxf.open')" data-test="dxf-open"
        @click="emit('import-dxf')"
      />
      <q-btn
        v-else-if="drawKind === 'poly'" dense unelevated no-caps color="primary" icon="check" :disable="sketchCount < 3"
        :label="t('inventory.warehouse3d.editor.finishOutline')" data-test="finish-outline" @click="emit('finish-outline')"
      />
    </div>
    <div v-if="drawing" class="text-caption text-orange-9 q-mb-sm" data-test="draw-hint">{{ drawKind === 'poly' ? t('inventory.warehouse3d.editor.outlineHint') : drawType === 'floor' ? t('inventory.floors.drawHint') : t('inventory.warehouse3d.editor.drawHint') }} {{ drawNote }}</div>

    <div v-if="!zone" class="text-caption text-grey-7" data-test="editor-pick-hint">{{ t('inventory.warehouse3d.editor.pickHint') }}</div>
    <template v-else>
      <div class="text-subtitle2">{{ zone.name || zone.code }}<EcStatusChip v-if="isNew" :label="t('inventory.warehouse3d.editor.newBadge')" tone="info" class="q-ml-sm" /></div>
      <div class="text-caption text-grey-7 q-mb-sm">{{ t('inventory.warehouse3d.editor.hint') }}</div>
      <div v-if="unplaced" class="q-mb-sm" data-test="unplaced">
        <div class="text-caption text-orange-8 q-mb-xs"><q-icon name="info" size="xs" class="q-mr-xs" />{{ t('inventory.warehouse3d.editor.unplacedHint') }}</div>
        <q-btn dense unelevated no-caps color="primary" icon="crop_free" :label="t('inventory.warehouse3d.editor.place')" data-test="place" @click="emit('place')" />
      </div>
      <div v-if="isNew" class="row q-col-gutter-sm q-mb-sm" data-test="new-fields">
        <div class="col-12 col-sm-6 col-md-12 col-lg-6">
          <q-input :model-value="zone.name" dense outlined :label="t('users.name')" data-test="field-name" @update:model-value="value => emit('update-new', { name: value })" />
        </div>
        <div class="col-12 col-sm-6 col-md-12 col-lg-6">
          <q-input
            :model-value="zone.code" dense outlined :label="t('inventory.code')" :error="Boolean(codeProblem)" :error-message="codeProblem ? t(`inventory.warehouse3d.editor.code_${codeProblem}`) : ''"
            data-test="field-code" @update:model-value="value => emit('update-new', { code: value })"
          />
        </div>
        <div class="col-12 col-sm-6 col-md-12 col-lg-6">
          <q-select
            :model-value="zone.zone_type" :options="typeOptions" emit-value map-options dense outlined :label="t('inventory.zoneType')"
            data-test="field-type" @update:model-value="value => emit('update-new', { zone_type: value })"
          />
        </div>
        <div class="col-12 col-sm-6 col-md-12 col-lg-6">
          <q-select
            :model-value="zone.parent_id" :options="parentOptions" emit-value map-options dense outlined clearable :label="t('inventory.parentLocation')"
            data-test="field-parent" @update:model-value="value => emit('update-new', { parent_id: value ?? null })"
          />
        </div>
      </div>
      <div v-if="canShape" class="q-mb-sm" data-test="shape-tools">
        <div class="row items-center q-gutter-xs">
          <q-btn v-if="!hasShape" dense flat no-caps color="primary" icon="polyline" :label="t('inventory.warehouse3d.editor.editOutline')" data-test="shape-start" @click="emit('shape', 'start')" />
          <template v-else>
            <q-btn dense flat no-caps color="primary" icon="rectangle" :label="t('inventory.warehouse3d.editor.makeRectangle')" data-test="shape-clear" @click="emit('shape', 'clear')" />
            <q-btn dense flat no-caps color="primary" icon="crop_free" :label="t('inventory.warehouse3d.editor.addHole')" data-test="shape-hole" @click="emit('shape', 'hole')" />
            <q-btn dense flat no-caps color="negative" icon="remove_circle_outline" :disable="!cornerPicked" :label="t('inventory.warehouse3d.editor.removeCorner')" data-test="shape-corner" @click="emit('shape', 'corner')" />
          </template>
        </div>
        <div v-if="hasShape" class="row items-center q-gutter-xs q-mt-xs">
          <q-chip v-for="k in holeCount" :key="k" dense removable :label="t('inventory.warehouse3d.editor.holeN', { n: k })" :data-test="`hole-${k - 1}`" @remove="emit('shape', `hole:h${k - 1}`)" />
        </div>
        <div v-if="hasShape" class="text-caption text-grey-7 q-mt-xs">{{ t('inventory.warehouse3d.editor.cornerHint') }}</div>
        <div v-for="problem in shapeProblems" :key="problem" class="text-caption text-orange-8 row items-center no-wrap" data-test="shape-problem">
          <q-icon name="warning" size="xs" class="q-mr-xs" />{{ t(`inventory.warehouse3d.editor.shape_${problem}`) }}
        </div>
      </div>
      <div v-if="canOpenings" class="q-mb-sm" data-test="opening-tools">
        <div class="text-caption text-grey-8">{{ t('inventory.warehouse3d.editor.openings') }}</div>
        <div class="row items-center q-gutter-xs">
          <q-btn
            v-for="kind in kinds" :key="kind" dense flat no-caps :color="placingKind === kind ? 'orange' : 'primary'" :icon="kindIcon[kind]"
            :label="t(`inventory.warehouse3d.editor.add_${kind}`)" :data-test="`opening-add-${kind}`" @click="placingKind === kind ? emit('cancel-draw') : emit('opening', { action: 'place', change: kind })"
          />
        </div>
        <div v-if="placingKind" class="text-caption ec-text-muted" data-test="opening-hint">{{ t('inventory.warehouse3d.editor.clickWall') }}</div>
        <div v-for="(o, i) in openings" :key="i" class="row items-center q-col-gutter-xs q-mt-xs no-wrap" :data-test="`opening-${i}`">
          <div class="col-auto"><q-icon :name="kindIcon[o.kind]" /></div>
          <div class="col"><CalcInput :model-value="o.width" integer :min="10" suffix="cm" :label="t('inventory.warehouse3d.editor.openingWidth')" :data-test="`opening-width-${i}`" @commit="v => emit('opening', { action: 'update', index: i, change: { width: v } })" /></div>
          <div class="col"><CalcInput :model-value="o.height" integer :min="10" suffix="cm" :label="t('inventory.warehouse3d.editor.openingHeight')" :data-test="`opening-height-${i}`" @commit="v => emit('opening', { action: 'update', index: i, change: { height: v } })" /></div>
          <div class="col"><CalcInput :model-value="o.sill" integer :min="0" suffix="cm" :label="t('inventory.warehouse3d.editor.openingSill')" :data-test="`opening-sill-${i}`" @commit="v => emit('opening', { action: 'update', index: i, change: { sill: v } })" /></div>
          <div class="col-auto"><q-btn dense flat round size="sm" icon="delete" color="negative" :aria-label="t('common.delete')" :data-test="`opening-remove-${i}`" @click="emit('opening', { action: 'remove', index: i })" /></div>
        </div>
        <div v-if="openings.length" class="text-caption text-grey-7 q-mt-xs">{{ t('inventory.warehouse3d.editor.openingHint') }}</div>
      </div>
      <div class="row q-col-gutter-sm">
        <div v-for="field in fields" :key="field.key" class="col-6 col-sm-4 col-md-6 col-lg-4">
          <CalcInput
            :model-value="zone[field.key]" integer :label="t(`inventory.warehouse3d.editor.${field.label}`)" :suffix="field.suffix"
            :data-test="`field-${field.key}`" @update:model-value="value => commitValue(field.key, value)"
          />
        </div>
      </div>
      <div class="row items-center q-gutter-xs q-mt-xs">
        <q-btn dense flat round color="primary" icon="arrow_back" :aria-label="t('inventory.warehouse3d.positionLeft')" data-test="move-left" @click="nudgeWay('left')" />
        <q-btn dense flat round color="primary" icon="arrow_upward" :aria-label="t('inventory.warehouse3d.positionBack')" data-test="move-up" @click="nudgeWay('up')" />
        <q-btn dense flat round color="primary" icon="arrow_downward" :aria-label="t('inventory.warehouse3d.positionFront')" data-test="move-down" @click="nudgeWay('down')" />
        <q-btn dense flat round color="primary" icon="arrow_forward" :aria-label="t('inventory.warehouse3d.positionRight')" data-test="move-right" @click="nudgeWay('right')" />
        <CalcInput v-model="step" integer live class="layout-panel__step" :label="t('inventory.warehouse3d.positionStep')" suffix="cm" data-test="step" />
        <q-btn dense flat round color="primary" icon="rotate_right" :aria-label="t('inventory.warehouse3d.rotateRight')" data-test="turn" @click="emit('patch', { rotation: ((Number(zone.rotation) || 0) + 90) % 360 })" />
      </div>
      <div class="row items-center q-gutter-xs q-mt-sm" data-test="copy-row">
        <CalcInput v-model="copies" integer live class="layout-panel__step" :label="t('inventory.warehouse3d.editor.copies')" data-test="copies" />
        <CalcInput v-model="copyDx" integer live class="layout-panel__step" :label="t('inventory.warehouse3d.editor.copyX')" suffix="cm" data-test="copy-dx" />
        <CalcInput v-model="copyDy" integer live class="layout-panel__step" :label="t('inventory.warehouse3d.editor.copyY')" suffix="cm" data-test="copy-dy" />
        <q-btn dense flat no-caps color="primary" icon="content_copy" :label="t('inventory.warehouse3d.editor.duplicate')" data-test="duplicate" @click="duplicate" />
      </div>
      <div v-if="isNew" class="row items-center q-gutter-xs q-mt-xs" data-test="new-actions">
        <template v-if="zone.zone_type === 'rack'">
          <CalcInput v-model="levels" integer live class="layout-panel__step" :label="t('inventory.warehouse3d.editor.levels')" data-test="levels" />
          <q-btn dense flat no-caps color="primary" icon="view_agenda" :label="t('inventory.warehouse3d.editor.addLevels')" data-test="add-levels" @click="emit('add-levels', levels)" />
        </template>
        <q-space />
        <q-btn dense flat no-caps color="negative" icon="delete" :label="t('common.delete')" data-test="remove-new" @click="emit('remove')" />
      </div>
      <div v-if="problems.length" class="q-mt-sm" data-test="editor-problems">
        <div v-for="problem in problems" :key="problem.key" class="text-caption text-orange-8 row items-center no-wrap">
          <q-icon name="warning" size="xs" class="q-mr-xs" />{{ problem.text }}
        </div>
      </div>
      <div v-else class="text-caption text-positive q-mt-sm"><q-icon name="check_circle" size="xs" class="q-mr-xs" />{{ t('inventory.warehouse3d.editor.noProblems') }}</div>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import CalcInput from './CalcInput.vue'
import { NEW_ZONE_TYPES } from '../utils/layout-editor'
import { screenNudge } from '../utils/device-editor'

// The numbers of the location being edited, with the arrows for moving it, undo and redo, and
// what the live check says about it. Drag handles in the 3D view do the same edits; this is the
// precise way, and the only one on a device without a pointer.
const props = defineProps({
  zone: { type: Object, default: null }, // the zone as edited (saved values with the draft over them)
  findings: { type: Array, default: () => [] }, // the check findings for this zone
  changeCount: { type: Number, default: 0 },
  canUndo: Boolean,
  canRedo: Boolean,
  saving: Boolean,
  drawing: Boolean,
  drawType: { type: String, default: 'rack' },
  drawNote: { type: String, default: '' }, // more to say while drawing
  parentOptions: { type: Array, default: () => [] }, // where a new location can be put
  codeProblem: { type: String, default: null }, // empty | long | taken, for a new location
  unplaced: Boolean, // the location has no position or size yet
  drawKind: { type: String, default: 'rect' }, // rect | poly (the outline of a room)
  sketchCount: { type: Number, default: 0 }, // corners clicked so far
  canShape: Boolean, // the location is a room, which can have an outline
  hasShape: Boolean,
  holeCount: { type: Number, default: 0 },
  cornerPicked: Boolean, // a corner is grabbed and can be removed
  shapeProblems: { type: Array, default: () => [] },
  // Where the plan's X and Y run on the screen: the arrows then go the way they point on screen.
  viewAxes: { type: Object, default: null },
  canOpenings: Boolean, // the location is a room with walls
  openings: { type: Array, default: () => [] }, // its doors, windows and openings
  placingKind: { type: String, default: null }, // the kind being placed, until a wall is clicked
})
const emit = defineEmits(['patch', 'undo', 'redo', 'save', 'discard', 'draw', 'cancel-draw', 'update-new', 'add-levels', 'duplicate', 'remove', 'finish-outline', 'shape', 'place', 'opening', 'import-dxf'])
const kinds = ['door', 'window', 'opening']
const kindIcon = { door: 'door_front', window: 'window', opening: 'meeting_room' }
const { t } = useI18n()

const fields = [
  { key: 'pos_x', label: 'posX', suffix: 'cm', step: 10 },
  { key: 'pos_y', label: 'posY', suffix: 'cm', step: 10 },
  { key: 'pos_z', label: 'posZ', suffix: 'cm', step: 10 },
  { key: 'map_width', label: 'width', suffix: 'cm', step: 10 },
  { key: 'map_depth', label: 'depth', suffix: 'cm', step: 10 },
  { key: 'map_height', label: 'height', suffix: 'cm', step: 10 },
  { key: 'rotation', label: 'rotation', suffix: '°', step: 90 },
]
const typeOptions = NEW_ZONE_TYPES.map(value => ({ value, label: t(`inventory.zoneTypes.${value}`) }))
const type = ref(props.drawType)
watch(() => props.drawType, value => { type.value = value })
const isNew = computed(() => props.zone != null && props.zone.id < 0)
const levels = ref(3)
const copies = ref(1)
const copyDx = ref(0)
const copyDy = ref(0)
// A copy goes beside the original by default.
watch(() => props.zone?.id, () => {
  copyDx.value = (Number(props.zone?.map_width) || 0) + 20
  copyDy.value = 0
}, { immediate: true })
function duplicate() {
  emit('duplicate', { count: Math.max(1, Math.min(100, Math.floor(Number(copies.value)) || 1)), dx: Number(copyDx.value) || 0, dy: Number(copyDy.value) || 0 })
}
const step = ref(10)
const stepCm = computed(() => (Number.isInteger(step.value) && step.value > 0 ? step.value : 10))

// A number entered (or worked out) in a field. The same as before counts as no change.
function commitValue(key, value) {
  const whole = Math.round(Number(value))
  if (!Number.isFinite(whole) || whole === Number(props.zone?.[key])) return
  emit('patch', { [key]: whole })
}

// A location's position is in plan axes (not turned with the location), so only the camera matters.
function nudgeWay(way) {
  const [ux, uy] = screenNudge(way, props.viewAxes, 0)
  nudge(ux * stepCm.value, uy * stepCm.value)
}
function nudge(dx, dy) {
  emit('patch', { pos_x: (Number(props.zone.pos_x) || 0) + dx, pos_y: (Number(props.zone.pos_y) || 0) + dy })
}

const problems = computed(() => props.findings
  .filter(f => f.severity === 'warning')
  .map(f => ({ key: `${f.code}:${f.otherZoneId ?? ''}`, text: t(`inventory.warehouse3d.check.${f.code}.title`) + (f.otherName ? `: ${f.otherName}` : '') })))
</script>

<style scoped>
.layout-panel__step { width: 96px; }
.layout-panel__type { min-width: 140px; }
</style>

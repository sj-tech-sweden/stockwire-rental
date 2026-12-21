<template>
  <div class="layout-panel" data-test="layout-panel">
    <div class="row items-center q-gutter-xs q-mb-sm">
      <q-btn dense flat round icon="undo" :disable="!canUndo" :aria-label="t('inventory.warehouse3d.editor.undo')" data-test="undo" @click="emit('undo')" />
      <q-btn dense flat round icon="redo" :disable="!canRedo" :aria-label="t('inventory.warehouse3d.editor.redo')" data-test="redo" @click="emit('redo')" />
      <q-space />
      <q-btn dense flat no-caps :label="t('inventory.warehouse3d.editor.discard')" :disable="!changeCount || saving" data-test="discard" @click="emit('discard')" />
      <q-btn dense unelevated no-caps color="primary" :label="t('inventory.warehouse3d.editor.save', { count: changeCount }, changeCount)" :disable="!changeCount" :loading="saving" data-test="save-layout" @click="emit('save')" />
    </div>

    <div v-if="!zone" class="text-caption text-grey-7" data-test="editor-pick-hint">{{ t('inventory.warehouse3d.editor.pickHint') }}</div>
    <template v-else>
      <div class="text-subtitle2">{{ zone.name || zone.code }}</div>
      <div class="text-caption text-grey-7 q-mb-sm">{{ t('inventory.warehouse3d.editor.hint') }}</div>
      <div class="row q-col-gutter-sm">
        <div v-for="field in fields" :key="field.key" class="col-6 col-sm-4 col-md-6 col-lg-4">
          <q-input
            :model-value="values[field.key]" type="number" dense outlined :label="t(`inventory.warehouse3d.editor.${field.label}`)"
            :suffix="field.suffix" :step="field.step" :data-test="`field-${field.key}`"
            @update:model-value="value => values[field.key] = value" @blur="commit(field.key)" @keyup.enter="commit(field.key)"
          />
        </div>
      </div>
      <div class="row items-center q-gutter-xs q-mt-xs">
        <q-btn dense flat round color="primary" icon="arrow_back" :aria-label="t('inventory.warehouse3d.positionLeft')" data-test="move-left" @click="nudge(-stepCm, 0)" />
        <q-btn dense flat round color="primary" icon="arrow_upward" :aria-label="t('inventory.warehouse3d.positionBack')" data-test="move-up" @click="nudge(0, -stepCm)" />
        <q-btn dense flat round color="primary" icon="arrow_downward" :aria-label="t('inventory.warehouse3d.positionFront')" data-test="move-down" @click="nudge(0, stepCm)" />
        <q-btn dense flat round color="primary" icon="arrow_forward" :aria-label="t('inventory.warehouse3d.positionRight')" data-test="move-right" @click="nudge(stepCm, 0)" />
        <q-input v-model.number="step" type="number" min="1" dense outlined class="layout-panel__step" :label="t('inventory.warehouse3d.positionStep')" suffix="cm" data-test="step" />
        <q-btn dense flat round color="primary" icon="rotate_right" :aria-label="t('inventory.warehouse3d.rotateRight')" data-test="turn" @click="emit('patch', { rotation: ((Number(zone.rotation) || 0) + 90) % 360 })" />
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
import { computed, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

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
})
const emit = defineEmits(['patch', 'undo', 'redo', 'save', 'discard'])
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
const values = reactive({})
const step = ref(10)
const stepCm = computed(() => (Number.isInteger(step.value) && step.value > 0 ? step.value : 10))

watch(() => props.zone, (zone) => {
  for (const field of fields) values[field.key] = zone?.[field.key] ?? ''
}, { immediate: true, deep: true })

// Committed when a field is left or Enter is pressed. Something that is not a whole number goes
// back to what it was.
function commit(key) {
  const raw = values[key]
  const next = Number(raw)
  const current = props.zone?.[key]
  if (raw === '' || raw == null || !Number.isFinite(next)) {
    values[key] = current ?? ''
    return
  }
  const whole = Math.round(next)
  if (whole === Number(current)) {
    values[key] = current
    return
  }
  emit('patch', { [key]: whole })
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
</style>

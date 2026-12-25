<template>
  <div class="floor-plan-panel q-mb-md" data-test="floor-plan-panel">
    <div class="row items-center q-gutter-xs">
      <div class="text-subtitle2">{{ t('inventory.warehouse3d.plan.title') }}</div>
      <q-space />
      <q-btn
        v-if="plan" dense flat round size="sm" :icon="visible ? 'visibility' : 'visibility_off'" :aria-label="visible ? t('inventory.warehouse3d.plan.hide') : t('inventory.warehouse3d.plan.show')"
        data-test="plan-visible" @click="emit('update:visible', !visible)"
      />
    </div>
    <div v-if="!plan" class="text-caption text-grey-7 q-my-xs">{{ t('inventory.warehouse3d.plan.hint') }}</div>

    <div class="row items-center q-gutter-xs q-my-xs">
      <q-btn
        dense unelevated no-caps color="primary" icon="image" :loading="uploading" :disable="!canEdit"
        :label="plan ? t('inventory.warehouse3d.plan.replace') : t('inventory.warehouse3d.plan.choose')" data-test="plan-choose" @click="input?.click()"
      />
      <q-btn
        v-if="plan" dense flat no-caps color="negative" icon="delete" :label="t('inventory.warehouse3d.plan.remove')" :disable="!canEdit" data-test="plan-remove" @click="emit('remove')"
      />
      <input ref="input" type="file" accept="image/png,image/jpeg,image/webp" class="hidden" data-test="plan-file" @change="onFile">
    </div>

    <template v-if="plan">
      <div class="row q-col-gutter-xs q-mb-xs">
        <div class="col-6"><CalcInput :model-value="Math.round(plan.width)" integer :min="10" :max="1000000" suffix="cm" :label="t('inventory.warehouse3d.plan.width')" :disable="locked" data-test="plan-width" @commit="v => change({ width: v })" /></div>
        <div class="col-6"><CalcInput :model-value="Math.round(plan.rotation)" integer :min="-360" :max="360" suffix="°" :label="t('inventory.warehouse3d.plan.turn')" :disable="locked" data-test="plan-turn" @commit="v => change({ rotation: v })" /></div>
        <div class="col-6"><CalcInput :model-value="Math.round(plan.x)" integer suffix="cm" :label="t('inventory.warehouse3d.plan.left')" :disable="locked" data-test="plan-x" @commit="v => change({ x: v })" /></div>
        <div class="col-6"><CalcInput :model-value="Math.round(plan.y)" integer suffix="cm" :label="t('inventory.warehouse3d.plan.top')" :disable="locked" data-test="plan-y" @commit="v => change({ y: v })" /></div>
      </div>
      <div class="text-caption">{{ t('inventory.warehouse3d.plan.opacity') }}</div>
      <q-slider
        :model-value="Math.round(plan.opacity * 100)" :min="5" :max="100" dense label :label-value="`${Math.round(plan.opacity * 100)} %`" data-test="plan-opacity"
        @update:model-value="v => emit('preview', { opacity: v / 100 })" @change="v => change({ opacity: v / 100 })"
      />
      <q-toggle :model-value="plan.locked" dense :label="t('inventory.warehouse3d.plan.lock')" :disable="!canEdit" data-test="plan-lock" @update:model-value="v => change({ locked: v })" />
      <div class="q-mt-xs">
        <q-btn
          dense no-caps :outline="!calibrating" :unelevated="calibrating" :color="calibrating ? 'orange' : 'primary'" :icon="calibrating ? 'close' : 'straighten'" :disable="locked"
          :label="calibrating ? t('inventory.warehouse3d.plan.cancelScale') : t('inventory.warehouse3d.plan.setScale')" data-test="plan-scale" @click="emit(calibrating ? 'cancel-scale' : 'scale')"
        />
        <q-btn
          dense no-caps class="q-ml-xs" :outline="!moving" :unelevated="moving" :color="moving ? 'orange' : 'primary'" :icon="moving ? 'close' : 'open_with'" :disable="locked"
          :label="moving ? t('inventory.warehouse3d.plan.cancelScale') : t('inventory.warehouse3d.plan.move')" data-test="plan-move" @click="emit(moving ? 'cancel-move' : 'move')"
        />
        <div v-if="moving" class="text-caption q-mt-xs" data-test="plan-move-hint">{{ t('inventory.warehouse3d.plan.moveHint') }}</div>
        <div v-if="calibrating" class="text-caption q-mt-xs" data-test="plan-scale-hint">{{ t('inventory.warehouse3d.plan.scalePick', { count: picked }) }}</div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import CalcInput from './CalcInput.vue'

// The reference image to trace over: choose it, then give it its place and scale. Every change
// is saved on its own (it belongs to the site, not to the layout draft); the parent does that.
const props = defineProps({
  plan: { type: Object, default: null },
  visible: { type: Boolean, default: true },
  canEdit: Boolean,
  uploading: Boolean,
  calibrating: Boolean,
  moving: Boolean, // dragging the picture in the view
  picked: { type: Number, default: 0 }, // points chosen so far while setting the scale
})
const emit = defineEmits(['file', 'change', 'preview', 'remove', 'scale', 'cancel-scale', 'move', 'cancel-move', 'update:visible'])
const { t } = useI18n()
const input = ref(null)
const locked = computed(() => !props.canEdit || Boolean(props.plan?.locked))

function change(patch) {
  emit('change', patch)
}
function onFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (file) emit('file', file)
}
</script>

<style scoped>
.hidden { display: none; }
</style>

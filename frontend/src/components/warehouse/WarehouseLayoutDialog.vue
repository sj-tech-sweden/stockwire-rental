<template>
  <q-dialog :model-value="modelValue" persistent @update:model-value="emit('update:modelValue', $event)">
    <q-card class="ec-card" style="min-width: 360px; max-width: 520px; width: 100%">
      <q-card-section class="row items-center">
        <div class="text-h6 col">{{ t('warehouse.layout.title') }}</div>
        <q-btn flat dense round icon="close" :aria-label="t('app.actions.close')" @click="close" />
      </q-card-section>

      <q-list separator>
        <q-item v-for="(item, index) in draft" v-show="isShown(item)" :key="item.id">
          <q-item-section avatar>
            <q-toggle :model-value="item.visible" dense @update:model-value="setVisible(index, $event)" />
          </q-item-section>
          <q-item-section>
            <q-item-label>{{ widgetTitle(item.id) }}</q-item-label>
          </q-item-section>
          <q-item-section side style="min-width: 150px">
            <q-select
              :model-value="item.span"
              :options="spanOptions"
              emit-value
              map-options
              dense
              outlined
              :disable="!item.visible"
              @update:model-value="setSpan(index, $event)"
            />
          </q-item-section>
          <q-item-section side>
            <div class="row no-wrap">
              <q-btn flat dense round icon="arrow_upward" :disable="neighbour(index, -1) < 0" :aria-label="t('warehouse.layout.moveUp')" @click="move(index, -1)" />
              <q-btn flat dense round icon="arrow_downward" :disable="neighbour(index, 1) < 0" :aria-label="t('warehouse.layout.moveDown')" @click="move(index, 1)" />
            </div>
          </q-item-section>
        </q-item>
      </q-list>

      <q-card-actions align="between" class="q-pa-md">
        <q-btn flat color="grey-7" :label="t('warehouse.layout.reset')" @click="resetDraft" />
        <div>
          <q-btn flat :label="t('warehouse.layout.cancel')" @click="close" />
          <q-btn unelevated color="primary" :label="t('warehouse.layout.save')" @click="save" />
        </div>
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useModulesStore } from '../../stores/modules'
import { moduleForWidget } from '../../utils/modules'
import { DEFAULT_LAYOUT, moveLayoutItem, SPAN_OPTIONS } from '../../utils/warehouse-dashboard'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  layout: { type: Array, default: () => [] },
})

const emit = defineEmits(['update:modelValue', 'save'])
const { t } = useI18n()

const modulesStore = useModulesStore()
const draft = ref([])

const spanOptions = computed(() => SPAN_OPTIONS.map(value => ({
  value,
  label: t(`warehouse.layout.span.${value}`),
})))

watch(
  () => [props.modelValue, props.layout],
  ([open]) => {
    if (open) draft.value = props.layout.map(item => ({ ...item }))
  },
  { immediate: true, deep: true },
)

function widgetTitle(id) {
  return t(`warehouse.widgets.${widgetKey(id)}.title`)
}

function widgetKey(id) {
  return id.replace(/_([a-z])/g, (_, letter) => letter.toUpperCase())
}

function setVisible(index, value) {
  draft.value[index] = { ...draft.value[index], visible: Boolean(value) }
}

function setSpan(index, value) {
  draft.value[index] = { ...draft.value[index], span: value }
}

// Widgets of a module that is turned off keep their place in the layout, but are not listed.
function isShown(item) {
  return modulesStore.isOn(moduleForWidget(item.id))
}

// The nearest listed row in that direction, or -1.
function neighbour(index, delta) {
  let next = index + delta
  while (draft.value[next] && !isShown(draft.value[next])) next += delta
  return draft.value[next] ? next : -1
}

function move(index, delta) {
  const target = neighbour(index, delta)
  if (target >= 0) draft.value = moveLayoutItem(draft.value, index, target - index)
}

function resetDraft() {
  draft.value = DEFAULT_LAYOUT.map(item => ({ ...item }))
}

function close() {
  emit('update:modelValue', false)
}

function save() {
  emit('save', draft.value.map(item => ({ ...item })))
  emit('update:modelValue', false)
}
</script>

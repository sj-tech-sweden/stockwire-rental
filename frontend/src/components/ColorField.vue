<template>
  <q-input
    :model-value="text"
    :label="label"
    :outlined="outlined"
    :dense="dense"
    :clearable="clearable"
    :rules="[valid]"
    lazy-rules
    no-error-icon
    spellcheck="false"
    autocomplete="off"
    maxlength="7"
    data-test="color-field"
    @update:model-value="onType"
    @clear="emit('update:modelValue', null)"
  >
    <template #prepend>
      <span class="color-field__swatch" :style="{ background: current || 'transparent' }" data-test="color-swatch" />
    </template>
    <template #append>
      <q-btn flat dense round icon="colorize" :aria-label="t('common.pickColor')" data-test="color-pick">
        <q-popup-proxy cover transition-show="scale" transition-hide="scale">
          <q-color
            :model-value="current || fallback"
            format-model="hex"
            default-view="palette"
            :palette="palette"
            data-test="color-picker"
            @update:model-value="onPick"
          />
        </q-popup-proxy>
      </q-btn>
    </template>
  </q-input>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { DEFAULT_PALETTE, normalizeHex } from '../utils/color'

// One colour input for the whole app: type a hex value, or pick from a palette and a full picker
// in a popup. Emits `#rrggbb` (lowercase), or null when cleared. A half-typed value is kept in the
// box without being emitted, so a form never receives something that is not a colour.
const props = defineProps({
  modelValue: { type: String, default: null },
  label: { type: String, default: '' },
  clearable: { type: Boolean, default: false },
  dense: { type: Boolean, default: true },
  outlined: { type: Boolean, default: true },
  palette: { type: Array, default: () => DEFAULT_PALETTE },
  fallback: { type: String, default: '#3a5a4a' }, // where the picker starts when there is no colour yet
})
const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const text = ref(props.modelValue ?? '')
const current = computed(() => normalizeHex(text.value))

// Follow changes made from outside (a form reset, a preset) but not our own emits.
watch(() => props.modelValue, (value) => {
  if ((normalizeHex(value) ?? '') !== (current.value ?? '') || (value ?? '') === '') text.value = value ?? ''
})

function onType(value) {
  text.value = value ?? ''
  const hex = normalizeHex(text.value)
  if (hex) emit('update:modelValue', hex)
  else if (!text.value && props.clearable) emit('update:modelValue', null)
}

function onPick(value) {
  const hex = normalizeHex(value)
  if (!hex) return
  text.value = hex
  emit('update:modelValue', hex)
}

const valid = value => !value || normalizeHex(value) !== null || t('common.invalidColor')
</script>

<style scoped>
.color-field__swatch {
  display: inline-block;
  width: 20px;
  height: 20px;
  border-radius: 4px;
  border: 1px solid rgba(128, 128, 128, 0.6);
}
</style>

<template>
  <q-input
    :model-value="text" dense outlined inputmode="decimal" :label="label" :suffix="suffix" :error="bad" :error-message="bad ? t('inventory.warehouse3d.editor.notANumber') : ''"
    :hint="preview" hide-bottom-space="" v-bind="$attrs" @update:model-value="onInput" @blur="commit" @keyup.enter="commit"
  />
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { calculate, isExpression } from '../utils/calc'

// A number field that also takes a sum: type 120+30 or (300-45)/2 and leave the field (or press
// Enter) to get the result; +50 adds 50 to what was there. Emits the number, or leaves the value
// alone when the entry is not one.
defineOptions({ inheritAttrs: false })
const props = defineProps({
  modelValue: { type: [Number, String], default: null },
  label: { type: String, default: '' },
  suffix: { type: String, default: '' },
  integer: Boolean, // round the result to a whole number
  live: Boolean, // a plain number is passed on as it is typed (settings that are not saved by leaving the field)
})
const emit = defineEmits(['update:modelValue', 'commit'])
const { t } = useI18n()

const text = ref(props.modelValue == null ? '' : String(props.modelValue))
const bad = ref(false)
watch(() => props.modelValue, (value) => {
  text.value = value == null ? '' : String(value)
  bad.value = false
})

// While typing a sum, show what it comes to.
const preview = computed(() => {
  if (!isExpression(text.value)) return ''
  const value = calculate(text.value, props.modelValue)
  return value == null ? '' : `= ${props.integer ? Math.round(value) : value}`
})

function onInput(value) {
  text.value = value ?? ''
  bad.value = false
  if (props.live && !isExpression(text.value)) {
    const plain = calculate(text.value)
    if (plain != null) emit('update:modelValue', props.integer ? Math.round(plain) : plain)
  }
}
function commit() {
  const raw = String(text.value ?? '').trim()
  if (raw === '') {
    text.value = props.modelValue == null ? '' : String(props.modelValue)
    return
  }
  const calculated = calculate(raw, props.modelValue)
  const value = calculated != null && props.integer ? Math.round(calculated) : calculated
  if (value == null) {
    bad.value = true
    return
  }
  text.value = String(value)
  emit('update:modelValue', value)
  emit('commit', value)
}
</script>

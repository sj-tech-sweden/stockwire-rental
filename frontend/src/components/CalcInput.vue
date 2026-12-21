<template>
  <q-input
    :model-value="text" dense outlined inputmode="decimal" :label="label" :suffix="suffix" :error="Boolean(problem)" :error-message="problem"
    :hint="preview || hint" hide-bottom-space="" v-bind="$attrs" @update:model-value="onInput" @blur="commit" @keydown.enter="commit"
  >
    <template #append>
      <q-icon name="calculate" size="xs" color="grey-6" class="calc-input__icon" data-test="calc-icon">
        <q-tooltip anchor="top middle" self="bottom middle" max-width="260px">{{ t('common.calculatorHint') }}</q-tooltip>
      </q-icon>
    </template>
  </q-input>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { calculate, isExpression } from '../utils/calc'

// The number field of the app that also takes a sum (a calculator icon says so). Use it wherever a
// plain number input would do: <CalcInput v-model="qty" integer :label="…" />. A number field that takes a sum: type 120+30 or (300-45)/2 and leave the field (or press
// Enter) to get the result; +50 adds 50 to what was there. Emits the number, or leaves the value
// alone when the entry is not one.
defineOptions({ inheritAttrs: false })
const props = defineProps({
  modelValue: { type: [Number, String], default: null },
  label: { type: String, default: '' },
  suffix: { type: String, default: '' },
  min: { type: Number, default: null }, // the lowest value accepted
  max: { type: Number, default: null }, // the highest value accepted
  integer: Boolean, // round the result to a whole number
  hint: { type: String, default: '' }, // shown under the field, until a sum is typed (then what it comes to)
  nullable: Boolean, // leaving the field empty is a value (null), not a leftover to put back
  live: Boolean, // a plain number is passed on as it is typed (settings that are not saved by leaving the field)
})
const emit = defineEmits(['update:modelValue', 'commit'])
const { t } = useI18n()

const text = ref(props.modelValue == null ? '' : String(props.modelValue))
const bad = ref(false)
const outOfRange = ref(false)
const problem = computed(() => {
  if (bad.value) return t('common.notANumber')
  if (outOfRange.value) return t('common.numberBetween', { min: props.min ?? '−∞', max: props.max ?? '∞' })
  return ''
})
watch(() => props.modelValue, (value) => {
  // What is being typed already stands for this value (1.0 for 1): leave it, or typing 1.05 would turn into 15.
  if (value != null && !isExpression(text.value) && calculate(text.value) === value) return
  text.value = value == null ? '' : String(value)
  bad.value = false
  outOfRange.value = false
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
  outOfRange.value = false
  if (props.live && !isExpression(text.value)) {
    // Emptied (also the clear button) is a value for a nullable field.
    if (String(text.value).trim() === '') {
      if (props.nullable && props.modelValue != null) emit('update:modelValue', null)
      return
    }
    const plain = calculate(text.value)
    const value = plain != null && props.integer ? Math.round(plain) : plain
    // Out-of-range stays in the field (flagged on commit) but never reaches the model.
    if (value != null && (props.min == null || value >= props.min) && (props.max == null || value <= props.max)) emit('update:modelValue', value)
  }
}
function commit() {
  const raw = String(text.value ?? '').trim()
  if (raw === '') {
    if (props.nullable && props.modelValue != null) {
      emit('update:modelValue', null)
      emit('commit', null)
      return
    }
    text.value = props.modelValue == null ? '' : String(props.modelValue)
    return
  }
  const calculated = calculate(raw, props.modelValue)
  const value = calculated != null && props.integer ? Math.round(calculated) : calculated
  if (value == null) {
    bad.value = true
    return
  }
  if ((props.min != null && value < props.min) || (props.max != null && value > props.max)) {
    outOfRange.value = true
    return
  }
  text.value = String(value)
  emit('update:modelValue', value)
  emit('commit', value)
}
</script>

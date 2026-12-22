<template>
  <div>
    <div v-if="!rows.length" class="text-caption text-grey q-mb-sm">
      {{ t('cases.noRules') }}
    </div>

    <div
      v-for="(rule, index) in rows"
      :key="rule.id || index"
      class="row items-start q-col-gutter-sm q-mb-sm"
    >
      <div class="col-12 col-md-2">
        <q-select
          v-model="rule.matchType"
          :options="matchTypeOptions"
          emit-value
          map-options
          dense
          outlined
          :label="t('cases.matchType')"
        />
      </div>
      <div class="col-12 col-md-3">
        <q-select
          v-if="rule.matchType === 'product'"
          v-model="rule.value"
          :options="productOptions"
          emit-value
          map-options
          use-input
          fill-input
          input-debounce="0"
          dense
          outlined
          :label="t('cases.product')"
        />
        <q-select
          v-else-if="rule.matchType === 'product_type'"
          v-model="rule.value"
          :options="productTypeOptions"
          emit-value
          map-options
          dense
          outlined
          :label="t('cases.productType')"
        />
        <q-select
          v-else-if="rule.matchType === 'category'"
          v-model="rule.value"
          :options="categoryOptions"
          emit-value
          map-options
          use-input
          fill-input
          input-debounce="0"
          dense
          outlined
          :label="t('cases.category')"
        />
        <q-input
          v-else
          v-model="rule.value"
          dense
          outlined
          :label="t('cases.tag')"
        />
      </div>
      <div class="col-12 col-md-3">
        <q-select
          v-model="rule.caseProductId"
          :options="caseOptions"
          emit-value
          map-options
          use-input
          fill-input
          input-debounce="0"
          dense
          outlined
          :label="t('cases.caseProduct')"
        />
      </div>
      <div class="col-12 col-md-2">
        <q-input v-model="rule.reason" dense outlined :label="t('cases.reason')" />
      </div>
      <div class="col-12 col-md-2 row items-center q-gutter-xs">
        <q-toggle v-model="rule.enabled" :label="t('cases.enabled')" dense />
        <q-btn flat dense round size="sm" icon="arrow_upward" :aria-label="t('app.actions.moveUp')" :disable="index === 0" @click="move(index, -1)" />
        <q-btn flat dense round size="sm" icon="arrow_downward" :aria-label="t('app.actions.moveDown')" :disable="index === rows.length - 1" @click="move(index, 1)" />
        <q-btn flat dense round size="sm" icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="remove(index)" />
      </div>
    </div>

    <q-btn flat dense no-caps color="primary" icon="add" :label="t('cases.addRule')" @click="add" />
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  products: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const rows = ref([])

const matchTypeOptions = computed(() => [
  { label: t('cases.matchProduct'), value: 'product' },
  { label: t('cases.matchCategory'), value: 'category' },
  { label: t('cases.matchProductType'), value: 'product_type' },
  { label: t('cases.matchTag'), value: 'tag' },
])
const productOptions = computed(() => props.products.map((product) => ({
  label: `${product.name}${product.sku ? ` (${product.sku})` : ''}`,
  value: String(product.id),
})))
const caseOptions = computed(() => props.products
  .filter((product) => product.product_type === 'case')
  .map((product) => ({ label: product.name, value: Number(product.id) })))
const categoryOptions = computed(() => [...new Set(props.products.map((product) => product.category).filter(Boolean))]
  .map((category) => ({ label: category, value: category })))
const productTypeOptions = [
  'equipment', 'accessory', 'consumable', 'case', 'rental', 'bundle', 'crew',
].map((value) => ({ label: value, value }))

watch(
  () => props.modelValue,
  (value) => { rows.value = (value || []).map((rule, index) => ({ ...rule, id: rule.id || `rule-${index + 1}` })) },
  { immediate: true, deep: true },
)

function push() {
  emit('update:modelValue', rows.value.map((rule) => ({
    id: rule.id,
    matchType: rule.matchType,
    value: String(rule.value ?? ''),
    caseProductId: Number(rule.caseProductId || 0),
    reason: String(rule.reason || ''),
    enabled: rule.enabled !== false,
  })))
}

function add() {
  rows.value.push({ id: `rule-${Date.now()}`, matchType: 'product', value: '', caseProductId: null, reason: '', enabled: true })
  push()
}

function remove(index) {
  rows.value.splice(index, 1)
  push()
}

function move(index, direction) {
  const target = index + direction
  if (target < 0 || target >= rows.value.length) return
  const [item] = rows.value.splice(index, 1)
  rows.value.splice(target, 0, item)
  push()
}
</script>

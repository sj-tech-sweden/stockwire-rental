<template>
  <EcDialog :model-value="modelValue" persistent @update:model-value="$emit('update:modelValue', $event)" :title="t('app.actions.delete')" size="sm">
    <EcBanner v-if="productCount" tone="warning" :text="t('inventory.categoryTools.deleteUsed', { name, count: productCount })" />
    <div v-else>{{ t('inventory.deleteCategoryPrompt', { name }) }}</div>
    <EcBanner v-if="!productCount && inside.length" tone="info" class="q-mt-md" :text="t('inventory.categoryTools.deleteInside', { names: inside.join(', ') })" />
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" @click="$emit('update:modelValue', false)" />
      <q-btn v-if="listedCount" color="primary" unelevated :label="t('inventory.categoryTools.showProducts')" @click="showProducts" />
      <q-btn v-if="!productCount" color="negative" unelevated :label="t('users.delete')" :loading="saving" @click="doDelete" />
    </template>
  </EcDialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import { useInventoryStore } from '../stores/inventory'
import { withDescendants } from '../utils/categories'
import { isRentalProduct } from '../utils/inventory-overview'
import { translateCategory } from '../utils/translate-helpers'

const props = defineProps({
  modelValue: { type: Boolean, required: true },
  category: { type: Object, default: null },
})

const emit = defineEmits(['update:modelValue', 'deleted', 'show-products'])

const { t } = useI18n()
const $q = useQuasar()
const store = useInventoryStore()

const saving = ref(false)
const name = computed(() => (props.category ? translateCategory(props.category, t) : ''))

const ids = computed(() => (props.category ? withDescendants(store.categories, props.category.id) : new Set()))
const inside = computed(() => store.categories
  .filter(item => ids.value.has(item.id) && item.id !== props.category?.id)
  .map(item => translateCategory(item, t)))
const using = computed(() => store.products.filter(product => ids.value.has(product.category_id)))
const productCount = computed(() => using.value.length)
// Rental products have a list of their own, which has no such filter.
const listedCount = computed(() => using.value.filter(product => !isRentalProduct(product)).length)

function showProducts() {
  emit('update:modelValue', false)
  emit('show-products', props.category.id)
}

async function doDelete() {
  if (!props.category) return
  saving.value = true
  try {
    await store.deleteCategory(props.category.id)
    $q.notify({ type: 'positive', message: t('inventory.categoryTools.deleted') })
    emit('deleted')
    emit('update:modelValue', false)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('inventory.categoryTools.deleteFailed') })
  } finally {
    saving.value = false
  }
}
</script>

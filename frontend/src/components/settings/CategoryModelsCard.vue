<template>
  <q-card class="ec-card q-pa-md" data-test="category-models">
    <div class="ec-card-title q-mb-sm">{{ t('inventory.models.categoriesTitle') }}</div>
    <div class="text-caption ec-text-muted q-mb-md">{{ t('inventory.models.categoriesHint') }}</div>
    <EcEmptyState v-if="!rows.length" :text="t('inventory.noCategoriesYet')" dense />
    <q-list v-else separator class="category-models__list">
      <CategoryModelRow v-for="row in rows" :key="row.id" :ref-id="row.id" :name="row.name" :path="row.path" :depth="row.depth" />
    </q-list>
  </q-card>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import { useInventoryStore } from '../../stores/inventory'
import { useProductModelsStore } from '../../stores/productModels'
import { translateCategory } from '../../utils/translate-helpers'
import CategoryModelRow from './CategoryModelRow.vue'

// The default 3D model of every category in one list.
const { t } = useI18n()
const inventoryStore = useInventoryStore()
const modelsStore = useProductModelsStore()

const rows = computed(() => {
  const flat = []
  const walk = (nodes, depth, above) => {
    for (const node of nodes || []) {
      const name = translateCategory(node.name, t)
      const path = above ? `${above} / ${name}` : name
      flat.push({ id: node.id, name, path, depth })
      walk(node.children, depth + 1, path)
    }
  }
  walk(inventoryStore.categoryTree, 0, '')
  return flat
})

onMounted(() => { modelsStore.ensureLoaded().catch(() => {}) })
</script>

<style scoped>
.category-models__list { max-height: 480px; overflow-y: auto; }
</style>

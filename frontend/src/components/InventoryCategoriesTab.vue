<template>
  <div>
    <div v-if="canEdit" class="row items-center q-gutter-sm q-mb-sm">
      <q-btn color="primary" icon="add" :label="t('inventory.newCategory')" unelevated @click="openCreate()" />
      <q-btn color="secondary" icon="playlist_add" :label="t('inventory.categoryTools.addSuggested')" unelevated @click="suggestionsOpen = true" />
    </div>

    <q-card class="ec-card q-pa-md">
      <EcEmptyState v-if="!store.categoryTree.length" icon="account_tree" :text="t('inventory.noCategoriesYet')" />
      <template v-else>
        <div class="row items-center q-col-gutter-sm q-mb-sm">
          <div class="col-12 col-sm">
            <q-input v-model="search" :label="t('inventory.categoryTools.search')" outlined dense clearable data-test="category-search">
              <template #prepend><q-icon name="search" /></template>
            </q-input>
          </div>
          <div class="col-auto">
            <q-btn flat dense no-caps color="primary" :label="t('inventory.categoryTools.expandAll')" :disable="searching" @click="expanded = allIds()" />
          </div>
          <div class="col-auto">
            <q-btn flat dense no-caps color="primary" :label="t('inventory.categoryTools.collapseAll')" :disable="searching" @click="expanded = []" />
          </div>
        </div>
        <div v-if="canEdit" class="text-caption ec-text-muted q-mb-sm gt-xs">{{ t('inventory.categoryTools.dragHint') }}</div>
        <div v-else class="text-caption ec-text-muted q-mb-sm">{{ t('inventory.categoryTools.adminOnly') }}</div>

        <q-tree
          :nodes="shownNodes" node-key="id" label-key="label" :expanded="searching ? allIds() : expanded"
          :no-nodes-label="t('inventory.categoryTools.noMatch')" @update:expanded="ids => { if (!searching) expanded = ids }"
        >
          <template #default-header="{ node }">
            <div
              class="category-row tree-drop row items-center no-wrap full-width"
              :class="dropClass(node)"
              :draggable="canDrag ? 'true' : 'false'"
              :data-test="`category-${node.id}`"
              @dragstart="event => startDrag(event, node)"
              @dragend="endDrag"
              @dragover="event => dragOver(event, node)"
              @dragleave="leave(node)"
              @drop.prevent.stop="dropOn(node)"
            >
              <q-icon v-if="canDrag" name="drag_indicator" size="16px" class="q-mr-xs text-grey-6 gt-xs" />
              <div class="col category-row__name" :class="{ 'ec-text-muted': !node.is_active }">{{ node.label }}</div>
              <EcStatusChip v-if="!node.is_active" :label="t('settings.auth.inactive')" class="q-mr-xs" />
              <q-btn
                v-if="node.products" flat dense no-caps size="sm" color="primary" icon="inventory_2" :label="String(node.products)"
                :aria-label="`${t('inventory.categoryTools.showProducts')}: ${node.label} (${node.products})`"
                @click.stop="$emit('show-products', node.id)"
              >
                <q-tooltip>{{ t('inventory.categoryTools.showProducts') }}</q-tooltip>
              </q-btn>
              <template v-if="canEdit">
                <q-btn flat dense round icon="edit" color="primary" :aria-label="`${t('app.actions.edit')}: ${node.label}`" @click.stop="openEdit(node)" />
                <q-btn flat dense round icon="more_vert" :aria-label="`${t('inventory.categoryTools.more')}: ${node.label}`" @click.stop>
                  <q-menu auto-close>
                    <q-list dense style="min-width: 220px">
                      <q-item v-for="action in actionsFor(node)" :key="action.label" clickable :disable="action.disable" @click="action.run">
                        <q-item-section avatar><q-icon :name="action.icon" :color="action.color" /></q-item-section>
                        <q-item-section>{{ action.label }}</q-item-section>
                      </q-item>
                    </q-list>
                  </q-menu>
                </q-btn>
              </template>
            </div>
          </template>
        </q-tree>
      </template>
    </q-card>

    <CategoryDialog v-model="dialogOpen" :category="editing" :parent-id="newParentId" @saved="onSaved" />
    <DeleteCategoryDialog v-model="deleteOpen" :category="deleting" @show-products="id => $emit('show-products', id)" />
    <CategorySuggestionsDialog v-model="suggestionsOpen" />
  </div>
</template>

<script setup>
// Inventory > Categories: the tree of product categories.
import { computed, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import CategoryDialog from './CategoryDialog.vue'
import CategorySuggestionsDialog from './CategorySuggestionsDialog.vue'
import DeleteCategoryDialog from './DeleteCategoryDialog.vue'
import { useTreeDrag } from '../composables/useTreeDrag'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { searchTree, stepMove } from '../utils/categories'
import { isRentalProduct } from '../utils/inventory-overview'
import { translateCategory } from '../utils/translate-helpers'

defineEmits(['show-products'])

const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const store = useInventoryStore()

// The server lets only admins change categories.
const canEdit = computed(() => authStore.isAdmin)

const search = ref('')
const searching = computed(() => !!search.value?.trim())
const canDrag = computed(() => canEdit.value && !searching.value)

// The products in a category and in the ones below it, as the list on the Products tab filters them.
const nodes = computed(() => {
  const direct = new Map()
  for (const product of store.products) {
    if (product.category_id && !isRentalProduct(product)) direct.set(product.category_id, (direct.get(product.category_id) || 0) + 1)
  }
  const toNode = (category) => {
    const children = (category.children || []).map(toNode)
    const products = children.reduce((sum, child) => sum + child.products, direct.get(category.id) || 0)
    return { ...category, label: translateCategory(category, t), children, products }
  }
  return store.categoryTree.map(toNode)
})
const shownNodes = computed(() => searchTree(nodes.value, search.value || ''))

const allIds = () => store.categories.map(category => category.id)
// A long list starts with only the top level, to give an overview.
const startOpen = () => (store.categories.length <= 40 ? allIds() : [])
const expanded = ref(startOpen())
watch(() => store.categories, (now, before) => {
  if (!before.length) expanded.value = startOpen()
})

const dialogOpen = ref(false)
const editing = ref(null)
const newParentId = ref(null)
const deleteOpen = ref(false)
const deleting = ref(null)
const suggestionsOpen = ref(false)

function openCreate(parentId = null) {
  editing.value = null
  newParentId.value = parentId
  dialogOpen.value = true
}

function openEdit(node) {
  editing.value = store.categoryById.get(node.id)
  dialogOpen.value = true
}

function openDelete(node) {
  deleting.value = store.categoryById.get(node.id)
  deleteOpen.value = true
}

// Shows where the saved one ended up.
function onSaved(id) {
  const parentId = store.categoryById.get(id)?.parent_id
  if (parentId) expanded.value = [...new Set([...expanded.value, parentId])]
}

function actionsFor(node) {
  const up = stepMove(store.categories, node.id, -1)
  const down = stepMove(store.categories, node.id, 1)
  return [
    { label: t('inventory.categoryTools.addInside'), icon: 'add', run: () => openCreate(node.id) },
    { label: t('app.actions.moveUp'), icon: 'arrow_upward', disable: !up || searching.value, run: () => move(node.id, up) },
    { label: t('app.actions.moveDown'), icon: 'arrow_downward', disable: !down || searching.value, run: () => move(node.id, down) },
    { label: t('inventory.categoryTools.moveTop'), icon: 'vertical_align_top', disable: !node.parent_id, run: () => move(node.id, { parent_id: null, before_id: null }) },
    { label: t('app.actions.delete'), icon: 'delete', color: 'negative', run: () => openDelete(node) },
  ]
}

async function move(id, payload) {
  try {
    await store.moveCategory(id, payload)
    if (payload.parent_id) expanded.value = [...new Set([...expanded.value, payload.parent_id])]
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('inventory.categoryTools.moveFailed') })
  }
}

const { startDrag, endDrag, leave, dragOver, dropOn, dropClass } = useTreeDrag({ items: () => store.categories, canDrag: () => canDrag.value, move })
</script>

<style scoped>
.category-row { min-height: 36px; }
.category-row__name { min-width: 0; overflow-wrap: anywhere; }
</style>

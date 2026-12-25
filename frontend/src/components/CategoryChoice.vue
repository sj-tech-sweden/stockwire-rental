<template>
  <div class="relative-position">
    <EcBanner v-if="hasExisting" tone="info" :text="t('firstStart.categories.existing')" class="q-mb-md" />

    <div class="row items-center q-gutter-sm q-mb-sm">
      <q-btn flat dense no-caps color="primary" :label="t('firstStart.categories.tickAll')" @click="tickAll" />
      <q-btn flat dense no-caps color="primary" :label="t('firstStart.categories.untickAll')" @click="untickAll" />
      <q-space />
      <div class="text-caption ec-text-muted" data-test="chosen-count">
        {{ t('firstStart.categories.chosen', { count: chosen.length }) }}
      </div>
    </div>

    <q-tree
      :ticked="ticked"
      v-model:expanded="expanded"
      :nodes="nodes"
      node-key="id"
      label-key="label"
      tick-strategy="strict"
      class="q-mb-md"
      :no-nodes-label="loading ? ' ' : t('inventory.categoryTools.noneLeft')"
      @update:ticked="ticked = toggle(tree, ticked, $event)"
    />

    <q-form class="row q-col-gutter-sm items-start" @submit.prevent="add">
      <div class="col-12 col-sm">
        <q-input
          v-model="ownText"
          :label="t('firstStart.categories.addOwn')"
          :hint="t('firstStart.categories.addOwnHint')"
          maxlength="400"
          outlined
          dense
        />
      </div>
      <div class="col-auto">
        <q-btn type="submit" color="primary" icon="add" unelevated :label="t('app.actions.add')" :disable="!parsePath(ownText).length" />
      </div>
    </q-form>

    <q-inner-loading :showing="loading" />
  </div>
</template>

<script setup>
// The suggested categories to tick, next to the ones that exist: in the first start guide and on Inventory > Categories.
import { computed, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'

import { translatePrefillCategorySegment } from '../i18n/prefillContent'
import { useInventoryStore } from '../stores/inventory'
import { useSettingsStore } from '../stores/settings'
import { addable, addPath, buildTree, flatten, parsePath, tick, toggle } from '../utils/category-choice'

const $q = useQuasar()
const { t } = useI18n()
const inventoryStore = useInventoryStore()
const settingsStore = useSettingsStore()

const tree = ref([])
const ticked = ref([])
const expanded = ref([])
const ownText = ref('')
const loading = ref(true)
const loadFailed = ref(false)

// Categories that exist already can't be unticked here: the guide only adds.
const toNode = node => ({
  id: node.id,
  label: node.existing
    ? t('firstStart.categories.existingLabel', { name: node.label || translatePrefillCategorySegment(node.name, t) })
    : translatePrefillCategorySegment(node.name, t),
  children: node.children.map(toNode),
})
const nodes = computed(() => addable(tree.value).map(toNode))
const hasExisting = computed(() => tree.value.some(node => node.existing))
const chosen = computed(() => flatten(tree.value).filter(node => !node.existing && ticked.value.includes(node.id)))

function tickAll() {
  ticked.value = flatten(tree.value).map(node => node.id)
}

function untickAll() {
  ticked.value = flatten(tree.value).filter(node => node.existing).map(node => node.id)
}

// Only the category that was typed, also when it has suggestions below it.
function add() {
  const path = parsePath(ownText.value)
  if (!path.length) return
  const node = addPath(tree.value, path, t)
  ticked.value = tick(tree.value, ticked.value, node.id, { below: false })
  const above = path.slice(0, -1).map((_, index) => addPath(tree.value, path.slice(0, index + 1), t).id)
  expanded.value = [...new Set([...expanded.value, ...above])]
  ownText.value = ''
}

async function load() {
  loading.value = true
  loadFailed.value = false
  try {
    const [suggestions] = await Promise.all([
      settingsStore.fetchCategoryPrefillPaths(),
      inventoryStore.fetchCategories(),
    ])
    tree.value = buildTree(suggestions, inventoryStore.categoryTree, t)
    // An install that has categories already chose them, so don't suggest everything again.
    if (hasExisting.value) {
      untickAll()
      // Open what has something new in it.
      expanded.value = flatten(addable(tree.value)).filter(node => node.existing).map(node => node.id)
    } else tickAll()
  } catch {
    loadFailed.value = true
    $q.notify({ type: 'negative', message: t('firstStart.loadFailed') })
  } finally {
    loading.value = false
  }
}

// 'done', or false when something went wrong.
async function save() {
  if (loading.value) return false
  if (loadFailed.value) {
    await load()
    return false
  }
  // Typed but not added yet.
  add()
  if (!chosen.value.length) return 'done'
  try {
    await inventoryStore.prefillCategories(chosen.value.map(node => node.path))
    await load()
    return 'done'
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
    return false
  }
}

const count = computed(() => chosen.value.length + (parsePath(ownText.value).length ? 1 : 0))

defineExpose({ save, count })

onMounted(load)
</script>

<template>
  <q-card class="ec-card q-pa-md" data-test="category-suggestions">
    <div class="ec-card-title q-mb-sm">{{ t('settings.inventory.categoryPrefillTitle') }}</div>
    <div class="text-body2 q-mb-md">{{ t('settings.inventory.categoryPrefillHint') }}</div>

    <template v-if="asText">
      <q-input
        v-model="text" type="textarea" autogrow outlined dense class="q-mb-sm"
        :label="t('settings.inventory.categoryPrefillPaths')" :hint="t('settings.inventory.categoryPrefillPathsHint')"
      />
      <EcBanner v-if="problems.length" tone="warning" class="q-mb-sm">
        <div class="text-weight-medium q-mb-xs">{{ t('settings.inventory.categoryPrefillIssues') }}</div>
        <div v-for="problem in problems" :key="problem" class="text-caption">• {{ problem }}</div>
      </EcBanner>
    </template>
    <template v-else>
      <EcEmptyState v-if="!nodes.length" :text="t('settings.inventory.categoryPathRequired')" dense />
      <q-tree v-else v-model:expanded="expanded" :nodes="nodes" node-key="id" label-key="label" class="q-mb-md">
        <template #default-header="{ node }">
          <div class="row items-center no-wrap full-width">
            <div class="col">{{ node.label }}</div>
            <q-btn flat dense round size="sm" icon="close" :aria-label="`${t('app.actions.remove')}: ${node.label}`" @click.stop="remove(node.id)" />
          </div>
        </template>
      </q-tree>
      <q-form class="row q-col-gutter-sm items-start q-mb-sm" @submit.prevent="add">
        <div class="col-12 col-sm">
          <q-input v-model="newPath" :label="t('firstStart.categories.addOwn')" :hint="t('firstStart.categories.addOwnHint')" maxlength="400" outlined dense />
        </div>
        <div class="col-auto">
          <q-btn type="submit" color="primary" icon="add" unelevated :label="t('app.actions.add')" :disable="!parsePath(newPath).length" />
        </div>
      </q-form>
    </template>

    <div class="row q-gutter-sm">
      <q-btn color="positive" unelevated :label="t('settings.inventory.saveCategoryPrefill')" :disable="problems.length > 0" :loading="saving" @click="save" />
      <q-btn color="secondary" unelevated :label="t('settings.inventory.resetCategoryDefaults')" @click="reset" />
      <q-btn
        flat color="primary" :label="asText ? t('settings.inventory.editAsList') : t('settings.inventory.editAsText')"
        :disable="asText && problems.length > 0 && !!lines.length" @click="asText = !asText"
      />
    </div>
  </q-card>
</template>

<script setup>
// The categories that are suggested in the first start guide and on Inventory > Categories.
import { computed, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import { translatePrefillCategorySegment } from '../../i18n/prefillContent'
import { DEFAULT_CATEGORY_PREFILL_PATHS, useSettingsStore } from '../../stores/settings'
import { addPath, buildTree, leafPaths, parsePath, removeNode } from '../../utils/category-choice'

const $q = useQuasar()
const { t } = useI18n()
const settingsStore = useSettingsStore()

// One path per line. The list and the text box both edit this.
const text = ref('')
const asText = ref(false)
const newPath = ref('')
const expanded = ref([])
const saving = ref(false)

const lines = computed(() => text.value.split('\n').map(line => line.trim()).filter(Boolean))
const paths = computed(() => lines.value.map(parsePath).filter(path => path.length))
const toText = list => list.map(path => path.join(' > ')).join('\n')

const tree = computed(() => buildTree(paths.value, [], t))
const toNode = node => ({ id: node.id, label: translatePrefillCategorySegment(node.name, t), children: node.children.map(toNode) })
const nodes = computed(() => tree.value.map(toNode))

const problems = computed(() => {
  if (!lines.value.length) return [t('settings.inventory.categoryPathRequired')]
  const malformed = []
  const duplicates = []
  const seen = new Set()
  lines.value.forEach((line, index) => {
    const parts = line.split('>').map(part => part.trim().toLowerCase())
    const key = parts.join(' > ')
    if (parts.some(part => !part)) malformed.push(index + 1)
    else if (seen.has(key)) duplicates.push(index + 1)
    seen.add(key)
  })
  return [
    ...(malformed.length ? [t('settings.inventory.categoryMalformedLines', { lines: malformed.join(', ') })] : []),
    ...(duplicates.length ? [t('settings.inventory.categoryDuplicateLines', { lines: duplicates.join(', ') })] : []),
  ]
})

function add() {
  const path = parsePath(newPath.value)
  if (!path.length) return
  const next = buildTree(paths.value, [], t)
  addPath(next, path, t)
  const above = path.slice(0, -1).map((_, index) => addPath(next, path.slice(0, index + 1), t).id)
  text.value = toText(leafPaths(next))
  expanded.value = [...new Set([...expanded.value, ...above])]
  newPath.value = ''
}

// What it was in stays, also when nothing else is left in there.
function remove(id) {
  text.value = toText(leafPaths(removeNode(tree.value, id)))
}

function reset() {
  text.value = toText(DEFAULT_CATEGORY_PREFILL_PATHS)
}

async function save() {
  // Typed but not added yet.
  if (!asText.value) add()
  if (problems.value.length) return
  saving.value = true
  try {
    text.value = toText(await settingsStore.updateCategoryPrefillPaths(paths.value))
    $q.notify({ type: 'positive', message: t('settings.inventory.categoryPrefillUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.inventory.failedCategoryPrefillUpdate') })
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  await settingsStore.fetchCategoryPrefillPaths().catch(() => {})
  text.value = toText(settingsStore.categoryPrefillPaths)
})
</script>

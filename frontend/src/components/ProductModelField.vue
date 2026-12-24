<template>
  <div class="row q-col-gutter-md" data-test="model-field">
    <div class="col-12 col-sm-5">
      <ProductModelPreview :draw="draw" :size="size" :label="currentLabel" />
    </div>
    <div class="col-12 col-sm-7">
      <q-select
        :model-value="choice" :options="options" :label="t('inventory.models.model')" outlined dense emit-value map-options
        :disable="!canEdit || busy" :loading="busy" data-test="model-select" @update:model-value="choose"
      />
      <div class="text-caption text-grey-7 q-mt-xs" data-test="model-source">
        <template v-if="own?.source === 'file'">
          {{ own.file_name }}<template v-if="own.triangles"> · {{ t('inventory.models.triangles', { count: own.triangles.toLocaleString(displayLocale()) }) }}</template>
        </template>
        <template v-else>{{ t(`inventory.models.hint_${scope}`) }}</template>
      </div>
      <div v-if="own && own.base_model !== PLAIN_BOX" class="row q-gutter-sm items-center q-mt-xs">
        <q-btn
          dense outline no-caps icon="rotate_right" :label="t('inventory.models.turn', { degrees: own.turn || 0 })"
          :disable="!canEdit || busy" data-test="model-turn" @click="adjust({ turn: ((own.turn || 0) + 90) % 360 })"
        />
        <q-toggle
          v-if="own.source === 'file'" dense :model-value="own.fit === 'stretch'" :label="t('inventory.models.stretch')"
          :disable="!canEdit || busy" data-test="model-stretch" @update:model-value="on => adjust({ fit: on ? 'stretch' : 'contain' })"
        >
          <q-tooltip>{{ t('inventory.models.stretchHint') }}</q-tooltip>
        </q-toggle>
      </div>
      <div class="q-mt-sm">
        <q-btn
          dense unelevated no-caps color="secondary" icon="upload_file" :label="t('inventory.models.upload')"
          :disable="!canEdit || busy" data-test="model-upload" @click="input.click()"
        />
        <input ref="input" type="file" accept=".glb,model/gltf-binary" class="hidden" data-test="model-file" @change="onFile">
        <div class="text-caption text-grey-7 q-mt-xs">{{ t('inventory.models.limits') }}</div>
      </div>
      <div v-if="scope === 'product' && !hasSize" class="text-caption text-orange-9 q-mt-xs" data-test="model-no-size">{{ t('inventory.models.needsSize') }}</div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import { useQuasar } from 'quasar'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { useProductModelsStore } from '../stores/productModels'
import { isOnline } from '../services/offline/orbitSync'
import { BASE_MODELS, PLAIN_BOX, typicalSize } from '../utils/base-models'
import { assignedModel, modelToDraw } from '../utils/product-models'
import { productDims } from '../utils/warehouse-scene'
import ProductModelPreview from './ProductModelPreview.vue'

// Which 3D model a product, a category or a product type is drawn with in the 3D warehouse.
// Every change is saved on its own, like the product's picture.
const props = defineProps({
  scope: { type: String, required: true }, // product, category or product_type
  refId: { type: [Number, String], required: true },
  // For a product: its category, type and size as they are in the form. Leave out for the rest.
  product: { type: Object, default: null },
})
const { t } = useI18n()
const $q = useQuasar()
const store = useProductModelsStore()
const inventoryStore = useInventoryStore()
const auth = useAuthStore()
// Managers edit products; categories and types are the administrators', as on the server.
const canEdit = computed(() => (props.scope === 'product' ? auth.canEdit : auth.isAdmin))

const INHERIT = ''
const UPLOADED = ':file' // not a name a base model can have
const MAX_FILE_BYTES = 5 * 1024 * 1024
const PROBLEMS = new Set(['invalid', 'large', 'external', 'extension', 'picture', 'picture_large', 'triangles', 'empty', 'skeleton'])

const input = ref(null)
const busy = ref(false)
const own = computed(() => store.find(props.scope, props.refId))
const categoriesById = computed(() => new Map((inventoryStore.categories || []).map(category => [category.id, category])))

// The thing being edited as a product, so the same rules decide what is drawn: a category shows
// what a product in it gets, a type what a product of that type gets.
const subject = computed(() => {
  if (props.scope === 'product') return { ...props.product, id: props.refId }
  if (props.scope === 'category') return { id: null, category_id: Number(props.refId), product_type: 'equipment' }
  return { id: null, category_id: null, product_type: props.refId }
})
const draw = computed(() => modelToDraw(subject.value, store.index, categoriesById.value))
const hasSize = computed(() => productDims(props.product) != null)
const size = computed(() => productDims(props.product) || typicalSize(draw.value?.base))

const nameOf = key => (BASE_MODELS.includes(key) ? t(`inventory.models.base_${key}`) : key)
// What it is drawn with when nothing is chosen here.
const inherited = computed(() => {
  const category = props.scope === 'category' ? categoriesById.value.get(Number(props.refId)) : null
  const from = props.scope === 'product_type'
    ? null
    : assignedModel(category ? { ...subject.value, category_id: category.parent_id } : subject.value, store.index, categoriesById.value, { above: true })
  if (from) return from.source === 'file' ? from.file_name || t('inventory.models.uploaded') : nameOf(from.base_model)
  return nameOf(subject.value.product_type === 'case' ? 'flight_case' : PLAIN_BOX)
})
const choice = computed(() => (own.value ? (own.value.source === 'file' ? UPLOADED : own.value.base_model) : INHERIT))
const options = computed(() => [
  { value: INHERIT, label: t('inventory.models.inherit', { model: inherited.value }) },
  ...(own.value?.source === 'file' ? [{ value: UPLOADED, label: t('inventory.models.uploaded') }] : []),
  ...BASE_MODELS.map(key => ({ value: key, label: nameOf(key) })),
])
const currentLabel = computed(() => options.value.find(option => option.value === choice.value)?.label || '')

function explain(error) {
  const detail = error?.response?.data?.detail
  if (PROBLEMS.has(detail?.code)) return t(`inventory.models.problem_${detail.code}`)
  return typeof detail === 'string' ? detail : t('inventory.models.failed')
}
async function run(action) {
  if (busy.value) return
  busy.value = true
  try {
    await action()
  } catch (error) {
    $q.notify({ type: 'negative', message: explain(error) })
  } finally {
    busy.value = false
  }
}

function choose(value) {
  if (value === choice.value) return
  const change = () => run(() => (value === INHERIT
    ? store.removeModel(props.scope, props.refId)
    : store.setModel(props.scope, props.refId, { base_model: value, fit: 'contain', turn: 0 })))
  if (own.value?.source !== 'file') { change(); return }
  // The uploaded file is deleted with this, so ask.
  $q.dialog({ title: t('inventory.models.replaceTitle'), message: t('inventory.models.replaceText', { name: own.value.file_name }), cancel: true }).onOk(change)
}
function adjust(patch) {
  const { base_model: base, fit, turn } = own.value
  run(() => store.setModel(props.scope, props.refId, { base_model: base || null, fit, turn, ...patch }))
}
function onFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  const problem = !/\.glb$/i.test(file.name) ? 'invalid' : (file.size > MAX_FILE_BYTES ? 'large' : null)
  if (problem || !isOnline()) {
    $q.notify({ type: 'warning', message: t(problem ? `inventory.models.problem_${problem}` : 'inventory.models.needsConnection') })
    return
  }
  run(() => store.uploadModel(props.scope, props.refId, file))
}

onMounted(() => { store.ensureLoaded().catch(() => {}) })
</script>

<style scoped>
.hidden { display: none; }
</style>

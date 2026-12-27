<template>
  <div class="row q-col-gutter-md" data-test="model-field">
    <div class="col-12 col-sm-5">
      <ProductModelPreview :draw="draw" :size="size" :label="currentLabel" />
    </div>
    <div class="col-12 col-sm-7">
      <ModelSelect
        :model-value="choice" :options="options" :label="t('inventory.models.model')"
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
      <ColorField
        v-if="usualColor" class="q-mt-sm" :model-value="color" :label="t('inventory.models.color')" :hint="t('inventory.models.colorHint')"
        :clearable="color !== usualColor" :disable="!canEdit || busy" data-test="model-color" @update:model-value="paint"
      />
      <div class="q-mt-sm">
        <q-btn
          dense outline no-caps color="primary" icon="upload_file" :label="t('inventory.models.upload')"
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
import { useModelChoice } from '../composables/useModelChoice'
import { isOnline } from '../services/offline/orbitSync'
import { PLAIN_BOX, typicalSize } from '@sj-tech-sweden/3d-models'
import { productDims } from '../utils/warehouse-scene'
import ColorField from './ColorField.vue'
import ModelSelect from './ModelSelect.vue'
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
const { store, canEdit, busy, own, draw, choice, options, run, choose, adjust, usualColor, color, paint } = useModelChoice(props)

const MAX_FILE_BYTES = 5 * 1024 * 1024
const input = ref(null)
const hasSize = computed(() => productDims(props.product) != null)
const size = computed(() => productDims(props.product) || typicalSize(draw.value?.base))
const currentLabel = computed(() => options.value.find(option => option.value === choice.value)?.label || '')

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

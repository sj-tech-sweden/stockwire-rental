<template>
  <div class="model-preview rounded-borders">
    <div ref="host" class="model-preview__canvas" role="img" :aria-label="label" data-test="model-preview" />
    <div v-if="failed" class="model-preview__note text-caption" data-test="model-preview-failed">{{ t('inventory.models.loadFailed') }}</div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useProductModelsStore } from '../stores/productModels'
import { previewPlan } from '../utils/warehouse-plan'
import { webglSupported } from '../utils/warehouse-renderer'

// One model, turning with the mouse or a finger, drawn by the same code as the 3D warehouse.
const props = defineProps({
  draw: { type: Object, default: null }, // what modelToDraw returned; null for a plain box
  size: { type: Object, required: true }, // { w, d, h } in cm
  label: { type: String, default: '' },
})
const { t } = useI18n()
const modelsStore = useProductModelsStore()
const host = ref(null)
const failed = ref(false)
let view = null
let unmounted = false

function show(reframe) {
  if (!view) return
  const { plan, bounds, framing } = previewPlan(props.draw, props.size)
  view.setPlan(plan, bounds)
  if (reframe) view.flyTo(framing, false)
}

onMounted(async () => {
  if (!webglSupported()) return
  try {
    const { createWarehouseRenderer } = await import('../utils/warehouse-renderer')
    const created = await createWarehouseRenderer(host.value, {
      loadModel: modelsStore.loadFile,
      onModelsFailed: (ids) => { failed.value = ids.includes(props.draw?.fileId) },
    })
    if (unmounted) { created.dispose(); return }
    view = created
    show(true)
  } catch { /* no preview: choosing still works */ }
})
watch(() => JSON.stringify(props.size), () => show(true))
watch(() => props.draw?.fileId, () => { failed.value = false }) // before drawing, which may report it as failed
watch(() => props.draw, () => show(false))
watch(() => modelsStore.connections, () => view?.retryModels())
onBeforeUnmount(() => {
  unmounted = true
  view?.dispose()
})
</script>

<style scoped>
.model-preview { position: relative; width: 100%; height: 200px; background: rgba(128, 128, 128, 0.12); overflow: hidden; }
.model-preview__canvas { position: absolute; inset: 0; }
.model-preview__note { position: absolute; left: 0; right: 0; bottom: 0; padding: 4px 8px; background: rgba(17, 24, 29, 0.75); color: #fff; }
</style>

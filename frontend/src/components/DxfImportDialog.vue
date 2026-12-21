<template>
  <q-dialog :model-value="modelValue" @update:model-value="v => emit('update:modelValue', v)">
    <q-card class="dxf-dialog" data-test="dxf-dialog">
      <q-card-section>
        <div class="text-subtitle1">{{ t('inventory.warehouse3d.dxf.title') }}</div>
        <div class="text-caption text-grey-7 q-mb-sm">{{ t('inventory.warehouse3d.dxf.hint') }}</div>
        <q-btn dense unelevated no-caps color="primary" icon="upload_file" :label="fileName || t('inventory.warehouse3d.dxf.choose')" data-test="dxf-choose" @click="input?.click()" />
        <input ref="input" type="file" accept=".dxf" class="dxf-dialog__file" data-test="dxf-file" @change="onFile">
        <div v-if="problem" class="text-negative q-mt-sm" data-test="dxf-problem">{{ t(`inventory.warehouse3d.dxf.problem_${problem}`) }}</div>
      </q-card-section>

      <q-card-section v-if="parsed" class="q-pt-none">
        <div class="row q-col-gutter-sm">
          <div class="col-12 col-sm-6">
            <q-select v-model="unit" :options="unitOptions" emit-value map-options dense outlined :label="t('inventory.warehouse3d.dxf.unit')" data-test="dxf-unit" />
          </div>
          <div class="col-6 col-sm-3"><CalcInput v-model="offsetX" integer suffix="cm" :label="t('inventory.warehouse3d.dxf.offsetX')" data-test="dxf-x" /></div>
          <div class="col-6 col-sm-3"><CalcInput v-model="offsetY" integer suffix="cm" :label="t('inventory.warehouse3d.dxf.offsetY')" data-test="dxf-y" /></div>
        </div>
        <div class="text-caption q-mt-xs" data-test="dxf-size">{{ t('inventory.warehouse3d.dxf.size', { width: meters(extent.width), depth: meters(extent.depth) }) }}</div>
        <div v-if="skippedCount" class="text-caption text-orange-8" data-test="dxf-skipped">{{ t('inventory.warehouse3d.dxf.skipped', { count: skippedCount }) }}</div>

        <div class="text-caption text-grey-8 q-mt-sm">{{ t('inventory.warehouse3d.dxf.layers') }}</div>
        <div class="row q-gutter-xs">
          <q-chip v-for="layer in layers" :key="layer.name" dense clickable :color="chosenLayers.includes(layer.name) ? 'primary' : 'grey-4'" :text-color="chosenLayers.includes(layer.name) ? 'white' : 'grey-9'" :data-test="`dxf-layer-${layer.name}`" @click="toggleLayer(layer.name)">
            {{ layer.name }} ({{ layer.count }})
          </q-chip>
        </div>

        <div class="text-caption text-grey-8 q-mt-sm">{{ t('inventory.warehouse3d.dxf.rooms', { count: rooms.length }) }}</div>
        <div v-if="!rooms.length" class="text-caption text-grey-7" data-test="dxf-none">{{ t('inventory.warehouse3d.dxf.none') }}</div>
        <q-list dense class="dxf-dialog__rooms">
          <q-item v-for="(room, i) in rooms" :key="i" tag="label" :data-test="`dxf-room-${i}`">
            <q-item-section side><q-checkbox v-model="picked" :val="i" dense /></q-item-section>
            <q-item-section>
              <q-item-label>{{ t('inventory.warehouse3d.dxf.roomN', { n: i + 1 }) }} · {{ room.layer }}</q-item-label>
              <q-item-label caption>{{ squareMeters(room.area) }} m² · {{ t('inventory.warehouse3d.dxf.corners', { count: room.points.length }) }}</q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
      </q-card-section>

      <q-card-actions align="right">
        <q-btn flat no-caps :label="t('common.cancel')" @click="emit('update:modelValue', false)" />
        <q-btn unelevated no-caps color="primary" :label="t('inventory.warehouse3d.dxf.import', { count: picked.length })" :disable="!picked.length" data-test="dxf-import" @click="doImport" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import CalcInput from './CalcInput.vue'
import { extentOf, layersOf, parseDxf, roomsFromPaths, UNIT_CM } from '../utils/dxf'

// Rooms from a CAD drawing: choose the file, the unit and the layers, tick the rooms to create.
// Emits `import` with the rooms ({ points: [{ x, y }] } in plan cm); the editor makes them drafts.
defineProps({ modelValue: Boolean })
const emit = defineEmits(['update:modelValue', 'import'])
const { t } = useI18n()

const MAX_BYTES = 30 * 1024 * 1024
const input = ref(null)
const fileName = ref('')
const problem = ref('')
const parsed = ref(null)
const unit = ref('mm')
const offsetX = ref(0)
const offsetY = ref(0)
const chosenLayers = ref([])
const picked = ref([])

const unitOptions = Object.keys(UNIT_CM).map(value => ({ value, label: t(`inventory.warehouse3d.dxf.unit_${value}`) }))
const layers = computed(() => (parsed.value ? layersOf(parsed.value.paths) : []))
const extent = computed(() => (parsed.value ? extentOf(parsed.value.paths, UNIT_CM[unit.value]) : { width: 0, depth: 0 }))
const skippedCount = computed(() => Object.values(parsed.value?.skipped || {}).reduce((a, b) => a + b, 0))
const rooms = computed(() => (parsed.value
  ? roomsFromPaths(parsed.value.paths, { layers: chosenLayers.value, cmPerUnit: UNIT_CM[unit.value], offsetX: Number(offsetX.value) || 0, offsetY: Number(offsetY.value) || 0 })
  : []))
const meters = cm => (cm / 100).toFixed(1)
const squareMeters = cm2 => (cm2 / 10000).toFixed(1)
// A new list of rooms starts with every room ticked.
watch(rooms, (list) => { picked.value = list.map((_, i) => i) })

function toggleLayer(name) {
  chosenLayers.value = chosenLayers.value.includes(name) ? chosenLayers.value.filter(l => l !== name) : [...chosenLayers.value, name]
}
function readText(file) {
  if (file.text) return file.text()
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = reject
    reader.readAsText(file)
  })
}
async function onFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  problem.value = ''
  parsed.value = null
  fileName.value = file.name
  if (file.size > MAX_BYTES) { problem.value = 'large'; return }
  if (/\.dwg$/i.test(file.name)) { problem.value = 'dwg'; return }
  try {
    const result = parseDxf(await readText(file))
    parsed.value = result
    unit.value = result.units || 'mm'
    chosenLayers.value = layersOf(result.paths).map(l => l.name)
    offsetX.value = 0
    offsetY.value = 0
    if (!result.paths.length) problem.value = 'empty'
  } catch (error) {
    problem.value = error?.message === 'binary' ? 'binary' : 'empty'
  }
}
function doImport() {
  emit('import', picked.value.map(i => rooms.value[i]).filter(Boolean))
  emit('update:modelValue', false)
}
defineExpose({ onFile })
</script>

<style scoped>
.dxf-dialog { width: 560px; max-width: 95vw; }
.dxf-dialog__file { display: none; }
.dxf-dialog__rooms { max-height: 220px; overflow: auto; }
</style>

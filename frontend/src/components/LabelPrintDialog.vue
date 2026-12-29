<template>
  <EcDialog :model-value="modelValue" persistent :title="t('labels.printLabelsTitle')" size="sm" @update:model-value="close">
    <div class="column q-gutter-y-sm">
      <div class="text-body2">{{ t('labels.printLabelsCount', { count: rows.length, entity: entityName }) }}</div>
      <SearchSelect
        v-if="!design"
        :model-value="choice"
        :options="choices"
        :label="t('labels.chooseTemplate')"
        :disable="printing"
        @update:model-value="value => { picked = value }"
      />
      <q-btn-toggle v-model="target" spread unelevated toggle-color="primary" :options="targets" :disable="printing" :aria-label="t('labels.printTarget')" role="group" />
      <div v-if="target === 'brother' && !connected" class="row items-center q-gutter-sm">
        <EcStatusChip tone="warning" :label="t('labels.noBrotherPrinter')" />
        <q-btn dense flat color="primary" :label="t('labels.connectPrinter')" :loading="connecting" @click="connectPrinter" />
      </div>
      <div class="row q-gutter-x-sm no-wrap">
        <CalcInput v-model="copies" class="col" integer :min="1" :max="99" dense outlined :label="t('labels.copies')" :disable="printing" />
        <CalcInput v-if="target === 'system' && sheet" v-model="skip" class="col" integer :min="0" :max="sheet.cols * sheet.rows - 1" dense outlined :label="t('labels.skip')" :disable="printing" />
      </div>
      <EcBanner v-if="warnings.length" tone="warning">
        <div v-for="warning in warnings" :key="warning">{{ warning }}</div>
      </EcBanner>
      <div v-if="printing && progress" role="status">
        <q-linear-progress :value="progress.sent / progress.count" color="primary" />
        {{ t('labels.progress', progress) }}
      </div>
    </div>
    <template #actions>
      <q-btn v-if="printing && target === 'brother'" flat color="negative" icon="stop" :label="t('labels.stop')" @click="stop?.abort()" />
      <q-btn v-else flat color="primary" :label="t('labels.cancel')" @click="close" />
      <q-btn v-if="!design" flat color="primary" :label="t('labels.openEditor')" :disable="printing" @click="emit('edit', choice)" />
      <q-btn
        unelevated
        color="primary"
        icon="print"
        :label="t('labels.print')"
        :disable="!chosen || !rows.length || !copies || (target === 'brother' && !connected)"
        :loading="printing || loading"
        @click="print"
      />
    </template>
  </EcDialog>
</template>

<script setup>
// Prints labels for the rows it gets: with the design it gets, or with a saved or ready-made one that the user chooses.
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { connect, isConnected, isSupported, onDisconnect } from '@sj-tech-sweden/label-printing'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { useInventoryStore } from '../stores/inventory'
import { useSettingsStore } from '../stores/settings'
import { readyMadeLabels } from '../utils/labelEditor'
import { designFor, labelErrorText, labelWarnings, printLabels, sheetFor, templatesFor } from '../utils/labelPrint'
import CalcInput from './CalcInput.vue'
import SearchSelect from './SearchSelect.vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  entity: { type: String, required: true },
  entityName: { type: String, required: true },
  rows: { type: Array, required: true }, // of buildRowsByEntityType
  design: { type: Object, default: null },
  printPreset: { type: String, default: undefined }, // the saved size of an older design
  cut: { type: Boolean, default: true },
  nameOf: { type: Function, required: true },
  loading: Boolean, // more about the rows is on its way
})
// `edit` gives what was chosen: `saved:` with the id of a template, or `ready:` with the place of a ready-made one.
const emit = defineEmits(['update:modelValue', 'edit'])
const { t } = useI18n()
const $q = useQuasar()
const inventoryStore = useInventoryStore()
const settingsStore = useSettingsStore()

const choices = computed(() => [
  ...templatesFor(settingsStore.labelTemplates, props.entity).map((template) => ({
    value: `saved:${template.id}`,
    label: template.name,
    caption: t('labels.savedDesigns'),
    design: designFor(template, props.entity),
    printPreset: template.print_preset,
  })),
  ...readyMadeLabels(props.entity, t, inventoryStore.products).map(({ label, design }, index) => ({
    value: `ready:${index}`,
    label,
    caption: t('labels.editor.readyMade'),
    design,
  })),
])
// Until the user picks one it is the first, also when the saved ones come later.
const picked = ref(null)
const choice = computed(() => picked.value ?? choices.value[0]?.value ?? null)
const chosen = computed(() => (props.design ? props : choices.value.find(({ value }) => value === choice.value)))

const target = ref('system')
const targets = computed(() => [
  { label: t('labels.printerBrother'), value: 'brother', disable: !isSupported() },
  { label: t('labels.printerSystem'), value: 'system' },
])
// `isConnected()` is not reactive, so the state is kept in a ref.
const connected = ref(isConnected())
const connecting = ref(false)
onBeforeUnmount(onDisconnect(() => { connected.value = false }))

const copies = ref(1)
const skip = ref(0)
const sheet = computed(() => (chosen.value ? sheetFor(chosen.value.design, chosen.value.printPreset) : null))
const warnings = computed(() => (props.modelValue && chosen.value ? labelWarnings(chosen.value.design, props.rows, target.value, props.nameOf, t) : []))

watch(() => props.modelValue, (open) => {
  if (!open) return
  connected.value = isConnected()
  target.value = connected.value || (!props.design && isSupported()) ? 'brother' : 'system'
  copies.value = 1
  skip.value = 0
  picked.value = null
}, { immediate: true })

async function connectPrinter() {
  connecting.value = true
  try {
    await connect()
  } catch (err) {
    // The user closed the list of the browser
    if (err?.name !== 'NotFoundError') {
      $q.notify({ type: 'negative', message: err?.code ? labelErrorText(err, t) : t('labels.brotherConnectFailed') })
    }
  } finally {
    connected.value = isConnected()
    connecting.value = false
  }
}

const printing = ref(false)
const progress = ref(null)
let stop = null
async function print() {
  printing.value = true
  progress.value = null
  stop = new AbortController()
  const done = await printLabels({
    target: target.value,
    rows: props.rows,
    design: chosen.value.design,
    printPreset: chosen.value.printPreset,
    cut: props.cut,
    copies: copies.value,
    skip: skip.value,
    signal: stop.signal,
    onProgress: (sent, count) => { progress.value = { sent, count } },
  }, (message) => $q.notify(message), t)
  printing.value = false
  connected.value = isConnected()
  if (done) emit('update:modelValue', false)
}
function close() {
  if (!printing.value) emit('update:modelValue', false)
}
</script>

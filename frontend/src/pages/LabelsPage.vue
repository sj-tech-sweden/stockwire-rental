<template>
  <q-page class="q-pa-md">
    <EcPageHeader :title="t('app.nav.labels')">
      <q-btn
        v-if="webUSBSupported && !printerConnected"
        outline
        color="primary"
        icon="link"
        :label="t('labels.brotherConnect')"
        :loading="connectingPrinter"
        @click="togglePrinterConnection"
      />
      <q-btn-dropdown v-if="printerConnected" flat icon="usb" :label="t('labels.printerTools')">
        <q-list>
          <q-item v-if="detectedMedia?.widthMm">
            <q-item-section class="text-caption">
              {{ t('labels.detectedMedia', { width: detectedMedia.widthMm, length: detectedMedia.heightMm, name: detectedMedia.name }) }}
            </q-item-section>
          </q-item>
          <q-item tag="label">
            <q-item-section>
              <q-item-label>{{ t('labels.cutLabels') }}</q-item-label>
              <q-item-label caption>{{ t('labels.cutInfo') }}</q-item-label>
            </q-item-section>
            <q-item-section side><q-toggle v-model="cutLabels" :aria-label="t('labels.cutLabels')" /></q-item-section>
          </q-item>
          <q-item v-for="tool in printerTools" :key="tool.label" v-close-popup clickable :disable="directPrinting" @click="tool.action">
            <q-item-section avatar><q-icon :name="tool.icon" /></q-item-section>
            <q-item-section>{{ tool.label }}</q-item-section>
          </q-item>
        </q-list>
      </q-btn-dropdown>
      <q-btn
        color="primary"
        icon="print"
        :label="t('labels.print')"
        data-tour="labels-print"
        :disable="!selectedRows.length"
        :loading="directPrinting"
        @click="printing = true"
      />
    </EcPageHeader>

    <q-card class="ec-card q-mb-md">
      <q-card-section class="row q-col-gutter-sm items-start">
        <div class="col-12 col-sm-6 col-lg-3">
          <SearchSelect :model-value="selectedTemplateId || pickedReady" :options="templateOptions" :label="t('labels.template')" data-tour="labels-template" clearable @update:model-value="chooseTemplate" />
        </div>
        <div class="col-12 col-sm-6 col-lg-2">
          <q-select v-model="entityType" :options="entityTypeOptions" :label="t('labels.entity')" outlined dense emit-value map-options />
        </div>
        <div class="col-12 col-lg-7">
          <SearchSelect
            v-model="selectedEntityIds"
            data-tour="labels-select"
            :options="entityOptions"
            :label="t('labels.selectOneOrMany')"
            :hint="t('labels.selectedCount', { count: selectedRows.length })"
            clearable
            multiple
            remote
            @search="value => { entitySearch = value }"
          />
        </div>
        <div class="col-12 col-sm-6 col-lg-3">
          <q-input v-model="templateName" :label="t('labels.templateName')" outlined dense />
        </div>
        <div class="col-12 col-sm-6 col-lg-2">
          <q-select v-model="templateVisibility" :options="visibilityOptions" :label="t('labels.visibility')" data-tour="labels-visibility" outlined dense emit-value map-options />
        </div>
        <div class="col-12 col-sm-6 col-lg-3">
          <q-select v-model="templateEditRoles" :options="editRoleOptions" :label="t('labels.templatePermissions')" outlined dense multiple emit-value map-options />
        </div>
        <div class="col-12 col-lg-4 row q-gutter-sm">
          <q-btn v-if="canSaveTemplate" color="primary" icon="save" :label="t('labels.save')" :disable="!templateName.trim()" @click="saveTemplate" />
          <q-btn v-if="selectedTemplateId && authStore.canEdit" outline color="primary" icon="save_as" :label="t('labels.saveAs')" @click="saveAsNew" />
          <q-btn outline color="primary" icon="add" :label="t('labels.new')" @click="unlessChanged(resetTemplate)" />
          <q-btn v-if="selectedTemplateId && canSaveTemplate" color="negative" icon="delete" :label="t('labels.delete')" data-tour="labels-delete-template" flat @click="deleteTemplate" />
        </div>
      </q-card-section>
    </q-card>

    <EcLabelEditor
      v-model="design"
      class="labels-page__editor"
      :fields="fields"
      :fields-title="fieldsTitle"
      :repeats="repeats"
      :logos="logos"
      :items="previewRows"
      :item-name="nameOfLabelRow"
      :content="labelContent"
      :sizes="sizes"
      :ready-made="readyMade"
      :labels="editorTexts"
    />

    <LabelPrintDialog
      v-model="printing"
      :entity="entityType"
      :entity-name="fieldsTitle"
      :rows="selectedRows"
      :design="design"
      :print-preset="printPreset"
      :cut="cutLabels"
      :name-of="nameOfLabelRow"
    />
  </q-page>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'
import EcLabelEditor from '@sj-tech-sweden/ui/vue/EcLabelEditor.vue'
import { useInventoryStore } from '../stores/inventory'
import { useSettingsStore } from '../stores/settings'
import { useAuthStore } from '../stores/auth'
import {
  connect,
  convertDesign,
  disconnect,
  fieldsIn,
  fitDesign,
  isConnected,
  isInMm,
  isSupported,
  onDisconnect,
  printCalibration,
  readStatus,
} from '@sj-tech-sweden/label-printing'
import {
  buildRowsByEntityType,
  designFor,
  designOf,
  labelContent,
  labelErrorText,
  loadLabelData,
  nameOfLabelRow,
  numbered,
  presetOf,
  printLabels,
  tellPrinted,
  templatesFor,
} from '../utils/labelPrint'
import { labelEditorTexts, labelFields, labelLogos, labelRepeats, labelSizes, readyMadeLabels } from '../utils/labelEditor'
import { ask } from '../utils/ask'
import { confirm } from '../utils/confirm'
import LabelPrintDialog from '../components/LabelPrintDialog.vue'
import SearchSelect from '../components/SearchSelect.vue'

const inventoryStore = useInventoryStore()
const settingsStore = useSettingsStore()
const authStore = useAuthStore()
const $q = useQuasar()
const { t } = useI18n()
const route = useRoute()
const router = useRouter()

const entityType = ref('device')
const selectedEntityIds = ref([])
const entitySearch = ref('')
const templateName = ref('')
const selectedTemplateId = ref(null)
// The ready-made design that a new template was started from, as its value in the list of templates
const pickedReady = ref(null)
const templateVisibility = ref('all')
const templateEditRoles = ref(['admin', 'manager'])
// A design in mm. A template from before that keeps its own until it is changed in the editor, and prints as it did.
const design = shallowRef(null)
const printPreset = ref('62x29')

const webUSBSupported = isSupported()
const printerConnected = ref(isConnected())
const connectingPrinter = ref(false)
const directPrinting = ref(false)
const printing = ref(false)
const cutLabels = ref(true)
const detectedMedia = ref(null)

const entityTypeOptions = computed(() => [
  { label: t('labels.entitiesDevices'), value: 'device' },
  { label: t('labels.entitiesProducts'), value: 'product' },
  { label: t('labels.entitiesLocations'), value: 'location' },
  { label: t('labels.entitiesCases'), value: 'case' },
  { label: t('jobs.title'), value: 'job' },
])
const visibilityOptions = computed(() => [
  { label: t('labels.visibilityAllUsers'), value: 'all' },
  { label: t('labels.visibilityAdminsOnly'), value: 'admin' },
  { label: t('labels.visibilityOwnerOnly'), value: 'owner' },
])
const editRoleOptions = computed(() => [
  { label: t('labels.roleAdmin'), value: 'admin' },
  { label: t('labels.roleManager'), value: 'manager' },
  { label: t('labels.roleWarehouse'), value: 'warehouse' },
  { label: t('labels.roleViewer'), value: 'viewer' },
])
const templateOptions = computed(() => [
  ...(settingsStore.labelTemplates || []).map(item => ({ label: item.name, value: item.id, caption: t('labels.savedDesigns') })),
  ...shippedDesigns.value.map(({ label }, index) => ({ label, value: `ready:${index}`, caption: t('labels.editor.readyMade') })),
])
const canEditSelectedTemplate = computed(() => {
  const selected = (settingsStore.labelTemplates || []).find(item => item.id === selectedTemplateId.value)
  if (!selected) return false
  const meRole = String(authStore.me?.role || '').toLowerCase()
  const meId = Number(authStore.me?.id || 0)
  if (meRole === 'admin') return true
  if (Number(selected.created_by_user_id || 0) > 0 && Number(selected.created_by_user_id || 0) === meId) return true
  const roles = Array.isArray(selected.edit_roles) ? selected.edit_roles.map(v => String(v || '').toLowerCase()) : []
  return roles.includes(meRole)
})
// A new template needs a manager; a shared one can be saved by the roles it lists.
const canSaveTemplate = computed(() => (selectedTemplateId.value ? authStore.canScan && canEditSelectedTemplate.value : authStore.canEdit))

const rowsByEntityType = computed(() => buildRowsByEntityType())
const currentRows = computed(() => rowsByEntityType.value[entityType.value] || [])
const selectedRows = computed(() => {
  const ids = new Set((selectedEntityIds.value || []).map(Number))
  return currentRows.value.filter(item => ids.has(Number(item.id)))
})
// Searched here and not in the field, because a code finds a row whose name doesn't show it.
const entityOptions = computed(() => {
  const needle = entitySearch.value.toLowerCase()
  return currentRows.value
    .filter(row => !needle || [row.id, row.asset_tag, row.name, row.code, row.sku, row.barcode, row.qr_code, row.rfid]
      .some(value => String(value || '').toLowerCase().includes(needle)))
    .slice(0, 400)
    .map(row => ({ label: nameOfLabelRow(row), value: row.id }))
})

// ── What the editor needs ──
const previewRows = computed(() => numbered(selectedRows.value.length ? selectedRows.value : currentRows.value.slice(0, 20)))
const fields = computed(() => {
  const used = convertDesign(design.value).elements.flatMap(element => fieldsIn(element.text))
  return labelFields(entityType.value, currentRows.value, used, t, inventoryStore.products)
})
const fieldsTitle = computed(() => entityTypeOptions.value.find(option => option.value === entityType.value)?.label ?? '')
const repeats = computed(() => labelRepeats(entityType.value, t, inventoryStore.products))
const logos = computed(() => labelLogos(t))
const sizes = computed(() => labelSizes(t))
// Designs that were saved are something to start from too.
const savedDesigns = computed(() => templatesFor(settingsStore.labelTemplates, entityType.value).map(item => ({
  label: item.name,
  caption: item.entity_type === entityType.value ? '' : entityTypeOptions.value.find(option => option.value === item.entity_type)?.label,
  group: t('labels.savedDesigns'),
  design: designFor(item, entityType.value),
})))
const shippedDesigns = computed(() => readyMadeLabels(entityType.value, t, inventoryStore.products))
const readyMade = computed(() => (savedDesigns.value.length
  ? [...savedDesigns.value, ...shippedDesigns.value.map(ready => ({ ...ready, group: t('labels.editor.readyMade') }))]
  : shippedDesigns.value))
const editorTexts = computed(() => labelEditorTexts(t))

// The design that a new label starts with, until someone changes it
let untouched = null
function startDesign() {
  untouched = shippedDesigns.value[0].design
  design.value = untouched
  saved.value = untouched
}
// The design as it was opened or saved. The editor gives a new one with every change.
const saved = shallowRef(null)
startDesign()

/** Asks first when there are changes that would be lost. */
function unlessChanged(next, stay = () => {}) {
  if (design.value === saved.value) return next()
  return confirm($q, t, {
    title: t('labels.leaveTitle'),
    message: t('labels.leaveQuestion'),
    okLabel: t('labels.leave'),
    danger: true,
  }).onOk(next).onCancel(stay)
}
onBeforeRouteLeave(() => new Promise((resolve) => {
  unlessChanged(() => resolve(true), () => resolve(false))
}))
function chooseTemplate(value) {
  if (!value) {
    selectedTemplateId.value = null
    pickedReady.value = null
  } else if (String(value).startsWith('ready:')) unlessChanged(() => startFromReady(value))
  else unlessChanged(() => loadTemplate(value))
}

/** A new template that starts as one of the ready-made designs. */
function startFromReady(value) {
  const ready = shippedDesigns.value[Number(value.slice('ready:'.length))]
  if (!ready) return
  resetTemplate()
  pickedReady.value = value
  design.value = saved.value = untouched = ready.design
}

function resetTemplate() {
  selectedTemplateId.value = null
  pickedReady.value = null
  templateName.value = ''
  startDesign()
  templateVisibility.value = 'all'
  templateEditRoles.value = ['admin', 'manager']
}

function loadTemplate(templateId) {
  const selected = (settingsStore.labelTemplates || []).find(item => item.id === templateId)
  if (!selected) return
  selectedTemplateId.value = selected.id
  pickedReady.value = null
  templateName.value = selected.name || ''
  entityType.value = selected.entity_type || 'device'
  printPreset.value = selected.print_preset || '62x29'
  templateVisibility.value = selected.visibility || 'all'
  templateEditRoles.value = Array.isArray(selected.edit_roles) && selected.edit_roles.length ? [...selected.edit_roles] : ['admin', 'manager']
  design.value = designOf(selected)
  saved.value = design.value
}

/** The design as the server saves it. One that nobody has changed stays as it was. */
function savedDesign() {
  if (isInMm(design.value)) return { design: design.value, print_preset: presetOf(design.value) }
  const { canvas, elements } = design.value
  const { wide_label } = settingsStore.labelTemplates.find(item => item.id === selectedTemplateId.value) ?? {}
  return { canvas, elements, print_preset: printPreset.value, wide_label: Boolean(wide_label) }
}

async function saveTemplate() {
  const name = String(templateName.value || '').trim()
  if (!name) return
  const payload = {
    name,
    entity_type: entityType.value,
    visibility: templateVisibility.value,
    edit_roles: templateEditRoles.value,
    ...savedDesign(),
  }

  const sent = design.value
  try {
    if (selectedTemplateId.value) {
      const updated = await settingsStore.updateLabelTemplate(selectedTemplateId.value, payload)
      selectedTemplateId.value = updated?.id || selectedTemplateId.value
    } else {
      const created = await settingsStore.createLabelTemplate(payload)
      selectedTemplateId.value = created?.id || null
    }
    saved.value = sent
    await settingsStore.fetchLabelTemplates()
    $q.notify({ type: 'positive', message: t('labels.saveSuccess'), timeout: 2500 })
  } catch (err) {
    const detail = err?.response?.data?.detail
    const msg = Array.isArray(detail)
      ? detail.map(d => `${d.loc?.slice(1)?.join('.') || 'field'}: ${d.msg}`).join('; ')
      : (detail || err?.message || err)
    $q.notify({ type: 'negative', message: `${t('labels.saveFailed')}: ${msg}`, timeout: 8000 })
  }
}

/** Saves the label as it is now as a new template, and leaves the one it was made from alone. */
function saveAsNew() {
  ask($q, t, { title: t('labels.saveAs'), label: t('labels.templateName'), okLabel: t('labels.save') }).onOk((name) => {
    selectedTemplateId.value = null
    templateName.value = name
    saveTemplate()
  })
}

function deleteTemplate() {
  const { id, name } = settingsStore.labelTemplates.find(item => item.id === selectedTemplateId.value) ?? {}
  if (!id) return
  confirm($q, t, {
    title: t('labels.delete'),
    message: t('labels.deleteQuestion', { name }),
    okLabel: t('labels.delete'),
    danger: true,
  }).onOk(async () => {
    try {
      await settingsStore.deleteLabelTemplate(id)
      resetTemplate()
    } catch (err) {
      $q.notify({ type: 'negative', message: String(err?.response?.data?.detail || err?.message || err) })
    }
  })
}

function parseIdsFromQuery(value) {
  return String(value || '')
    .split(',')
    .map(token => Number(token.trim()))
    .filter(Number.isFinite)
    .filter(id => id > 0)
}

function queryFlagEnabled(value) {
  const normalized = String(value || '').trim().toLowerCase()
  return ['1', 'true', 'yes', 'y', 'on'].includes(normalized)
}

async function applyIncomingSelectionFromQuery() {
  const entity = String(route.query.entity || '').trim().toLowerCase()
  const ids = parseIdsFromQuery(route.query.ids)
  if (!entity || !ids.length) return
  if (!entityTypeOptions.value.some(option => option.value === entity)) return

  entityType.value = entity
  await nextTick() // another entity type first clears what was selected
  const validIds = new Set((rowsByEntityType.value[entity] || []).map(item => Number(item.id || 0)))
  selectedEntityIds.value = ids.filter(id => validIds.has(id))
  if (!selectedEntityIds.value.length) return

  // Pre-select a saved template when the caller specified one (e.g. the
  // inventory "Print labels" dialog), so the print uses a real design instead
  // of the blank default.
  const requestedTemplateId = String(route.query.templateId || '').trim()
  if (requestedTemplateId) {
    const match = templatesFor(settingsStore.labelTemplates, entity).find(item => item.id === requestedTemplateId)
    if (match?.entity_type === entity) loadTemplate(match.id)
    // One for a location that is used for a case is something to start from, and stays as it is.
    else if (match) design.value = designFor(match, entity)
    saved.value = design.value
  }
  const ready = shippedDesigns.value[Number(route.query.ready ?? NaN)]
  if (ready) startFromReady(`ready:${route.query.ready}`)

  const nextQuery = { ...route.query }
  delete nextQuery.entity
  delete nextQuery.ids
  delete nextQuery.templateId
  delete nextQuery.ready
  await router.replace({ path: '/labels', query: nextQuery })
}

// ── Printing ──
function directPrintLabels() {
  directPrinting.value = true
  return printLabels({
    target: 'brother',
    rows: selectedRows.value,
    design: design.value,
    printPreset: printPreset.value,
    cut: cutLabels.value,
  }, m => $q.notify(m), t).finally(() => { directPrinting.value = false })
}

const printerTools = computed(() => [
  { icon: 'straighten', label: t('labels.loadPrinterMedia'), action: loadPrinterMedia },
  { icon: 'crop_free', label: t('labels.calibrationPrint'), action: calibratePrinter },
  { icon: 'build', label: t('labels.diagnosePrinter'), action: diagnosePrinter },
  { icon: 'link_off', label: t('labels.disconnectPrinter'), action: togglePrinterConnection },
])

async function togglePrinterConnection() {
  if (printerConnected.value) {
    await disconnect()
    printerConnected.value = false
    $q.notify({ type: 'info', message: t('labels.brotherDisconnected') })
    return
  }
  connectingPrinter.value = true
  try {
    const status = await connect()
    printerConnected.value = true
    detectedMedia.value = status?.media ?? null
    $q.notify({ type: 'positive', message: t('labels.brotherConnected') })
  } catch (err) {
    if (err?.name !== 'NotFoundError') {
      $q.notify({ type: 'negative', message: err?.code ? labelErrorText(err, t) : t('labels.brotherConnectFailed') })
    }
  } finally {
    connectingPrinter.value = false
  }
}

const stopListening = onDisconnect(() => {
  printerConnected.value = false
  detectedMedia.value = null
  $q.notify({ type: 'warning', message: t('labels.brotherDisconnected') })
})

/** Gives the label the size of the roll in the printer, lying the same way as before. */
async function loadPrinterMedia() {
  const media = (await readStatus())?.media
  if (!media) {
    $q.notify({ type: 'warning', message: t('labels.noMediaDetected') })
    return
  }
  detectedMedia.value = media
  const now = convertDesign(design.value)
  const upright = now.grow ? now.grow === 'height' : now.heightMm > now.widthMm
  const long = media.continuous ? (upright ? now.heightMm : now.widthMm) : Math.max(media.widthMm, media.heightMm)
  const short = media.continuous ? media.widthMm : Math.min(media.widthMm, media.heightMm)
  design.value = fitDesign(now, {
    widthMm: upright ? short : long,
    heightMm: upright ? long : short,
    // On a roll without an end a label is as long as it needs to be
    grow: media.continuous ? (upright ? 'height' : 'width') : '',
  })
  $q.notify({
    type: 'positive',
    message: t('labels.mediaLoadedFromPrinter', { width: media.widthMm, length: media.heightMm }),
  })
}

async function diagnosePrinter() {
  if (!isConnected()) {
    $q.notify({ type: 'warning', message: t('labels.brotherNotConnected') })
    return
  }
  const status = await readStatus()
  const errs = status?.errors || []
  const lines = [
    status?.model,
    status?.ready ? t('labels.printerReady') : t('labels.printerNotReady'),
    status?.mediaLoaded ? t('labels.printerMediaLoaded') : t('labels.printerMediaNotLoaded'),
    errs.length
      ? `${t('labels.printerStatusErrors')}: ${errs.map((e) => `${e.message} [${e.code}]`).join(', ')}`
      : t('labels.printerNoErrors'),
  ].filter(Boolean)
  $q.notify({
    type: status?.ready && !errs.length ? 'positive' : 'warning',
    message: lines.join(' — '),
    timeout: 8000,
  })
}

async function calibratePrinter() {
  directPrinting.value = true
  try {
    const { widthMm, heightMm } = design.value
    tellPrinted(await printCalibration({ widthMm, heightMm, cut: cutLabels.value }), m => $q.notify(m), t)
  } catch (err) {
    $q.notify({ type: 'negative', timeout: 8000, message: labelErrorText(err, t) })
  } finally {
    directPrinting.value = false
  }
}

let autoPrintConsumed = false
async function maybeAutoPrintFromQuery() {
  if (autoPrintConsumed) return
  if (!queryFlagEnabled(route.query.autoPrint)) return
  autoPrintConsumed = true

  if (!selectedRows.value.length) return

  await nextTick()

  // Direct-print via the connected Brother printer (no browser print window).
  // If no printer is connected, leave the user on the editor (template + rows
  // already loaded) so they can connect and print manually.
  if (!isConnected()) {
    $q.notify({
      type: 'warning',
      message: t('labels.connectPrinterToPrint'),
      timeout: 6000,
    })
    clearAutoPrintFlag()
    return
  }

  await directPrintLabels()
  clearAutoPrintFlag()
}

function clearAutoPrintFlag() {
  const nextQuery = { ...route.query }
  delete nextQuery.autoPrint
  router.replace({ path: '/labels', query: nextQuery })
}

watch(entityType, () => {
  selectedEntityIds.value = []
  // A new label starts with a design for what it is about.
  if (design.value === untouched) startDesign()
  pickedReady.value = null
})

onMounted(async () => {
  await Promise.all([
    inventoryStore.fetchAll(),
    loadLabelData(),
    settingsStore.fetchCompanyProfile(),
    settingsStore.fetchLabelTemplates(),
  ])
  await applyIncomingSelectionFromQuery()
  await maybeAutoPrintFromQuery()
})

// The products are fetched again when someone changes the inventory.
watch(() => inventoryStore.products, () => inventoryStore.fetchStockLevels())

onBeforeUnmount(stopListening)

watch(() => `${route.query.entity || ''}|${route.query.ids || ''}`, async () => {
  await applyIncomingSelectionFromQuery()
  await maybeAutoPrintFromQuery()
})
</script>

<style scoped>
/* On a computer the editor fills the rest of the screen, and its columns scroll on their own. */
@media (min-width: 1024px) {
  .labels-page__editor { height: max(560px, calc(100vh - 320px)); }
}
</style>

<template>
  <div class="warehouse-3d-tab" data-test="warehouse-3d-tab">
    <div class="row items-center q-col-gutter-sm q-mb-sm">
      <div v-if="sitesStore.multiSite" class="col-12 col-sm-4 col-md-3">
        <q-select
          v-model="siteId" :options="siteOptions" :label="t('sites.site')" outlined dense emit-value map-options
          data-test="site-select"
        />
      </div>
      <div v-if="mapOptions.length > 1" class="col-12 col-sm-4 col-md-3">
        <q-select
          :model-value="mapChoice" :options="mapOptions" :label="areas.length > 1 ? t('venues.address') : t('inventory.warehouse3d.topLocation')"
          outlined dense emit-value map-options data-test="root-select" @update:model-value="showMap"
        >
          <template #option="{ itemProps, opt }">
            <q-item v-bind="itemProps" :inset-level="opt.inside ? 0.3 : 0">
              <q-item-section>
                <q-item-label>{{ opt.label }}</q-item-label>
                <q-item-label v-if="opt.caption" caption>{{ opt.caption }}</q-item-label>
              </q-item-section>
            </q-item>
          </template>
        </q-select>
      </div>
      <div v-if="levels.length" class="col-12 col-sm-4 col-md-2">
        <FloorSelect all :levels="levels" :level="level" @show="showLevel" />
      </div>
      <div class="col">
        <SearchSelect
          :model-value="selectedZoneId"
          :options="zoneSelectOptions"
          :label="t('inventory.warehouse3d.findLocation')"
          clearable
          data-test="zone-select"
          @update:model-value="selectZone"
        />
      </div>
      <div v-if="!unsupported" class="col-auto">
        <q-btn
          dense flat round icon="straighten" :color="showMeasures ? 'primary' : undefined" data-test="measure-toggle"
          :aria-label="showMeasures ? t('inventory.warehouse3d.editor.hideDistances') : t('inventory.warehouse3d.editor.showDistances')" @click="showMeasures = !showMeasures"
        >
          <q-tooltip>{{ showMeasures ? t('inventory.warehouse3d.editor.hideDistances') : t('inventory.warehouse3d.editor.showDistances') }}</q-tooltip>
        </q-btn>
      </div>
      <div v-if="auth.canEdit && !unsupported" class="col-auto">
        <q-btn
          :unelevated="editing" :outline="!editing" no-caps :color="editing ? 'primary' : undefined" :icon="editing ? 'done' : 'edit'"
          :label="editing ? t('inventory.warehouse3d.editor.done') : t('inventory.warehouse3d.editor.edit')" data-test="edit-toggle" @click="toggleEdit"
        />
      </div>
    </div>

    <div v-if="path.length" class="row items-center q-gutter-xs q-mb-sm" data-test="breadcrumb">
      <q-chip v-for="part in path" :key="part.id" dense clickable icon="chevron_right" @click="selectZone(part.id)">{{ part.name }}</q-chip>
      <q-chip v-for="child in children" :key="child.id" dense outline clickable color="primary" @click="selectZone(child.id)">{{ child.name }}</q-chip>
    </div>

    <div class="row q-col-gutter-md">
      <div class="col-12 col-md-8">
        <div class="warehouse-3d-tab__view ec-card" data-test="view-area">
          <EcBanner v-if="unsupported" data-test="unsupported" tone="warning" :text="t('inventory.warehouse3d.unsupportedTab')" />
          <Warehouse3DView
            v-else
            :zones="shownZones" :devices="viewDevices" :products="store.products" :stock-levels="viewStock"
            :highlight-zone-ids="highlightIds" :selected-device-ids="selectedDeviceIds" :selected-stock-keys="selectedStockKeys" :open-case-ids="openCaseIds"
            :site-id="activeSiteId" :scope="`${area?.key}:${activeRootId}`" :level="level?.key ?? null" :draw-z="drawZ" :editing="editing" :edit-zone-id="editing ? selectedZoneId : null" :edit-handles="editHandles" :edit-base-z="editBaseZ" :edit-item-id="editDeviceItem ? editDeviceItem.id : null" :drawing="drawing" :draw-kind="drawKind" :sketch="sketchView" :measures="measures" :reference="referenceView" @axes="v => { viewAxes = v }"
            @pick="onPick" @models-failed="ids => { failedModels = ids }" @unsupported="unsupported = true" @edit-drag="onEditDrag"
          />
        </div>
      </div>
      <div class="col-12 col-md-4">
        <div class="warehouse-3d-tab__panel">
        <EcBanner v-if="editing && unackedForeign" data-test="conflict-banner" tone="warning" class="q-mb-sm">
          {{ t('inventory.warehouse3d.editor.conflictBanner', { count: foreign.length }, foreign.length) }}
          <template #action>
            <q-btn flat dense no-caps :label="t('inventory.warehouse3d.editor.conflictReview')" data-test="conflict-review" @click="openConflict(false)" />
          </template>
        </EcBanner>
        <q-tabs v-model="side" dense inline-label align="left" class="q-mb-sm">
          <q-tab name="devices" :label="t('inventory.warehouse3d.contentsTab', { count: rows.length + stockRows.length })" data-test="tab-devices" />
          <q-tab v-if="editing" name="layout" :label="t('inventory.warehouse3d.editor.tab')" icon="edit" data-test="tab-layout" />
          <q-tab name="check" data-test="tab-check">
            {{ t('inventory.warehouse3d.checkTab') }}
            <EcStatusChip v-if="warningCount" :label="String(warningCount)" tone="warning" class="q-ml-xs" />
          </q-tab>
        </q-tabs>
        <div class="warehouse-3d-tab__side">
          <template v-if="side === 'devices'">
            <div v-if="selectedZoneId == null" class="text-caption text-grey-6" data-test="pick-hint">{{ t('inventory.warehouse3d.pickHint') }}</div>
            <div v-else-if="!rows.length && !stockRows.length" class="text-caption text-grey-6" data-test="no-devices">{{ t('inventory.warehouse3d.nothingHere') }}</div>
            <template v-else>
              <div v-if="selectedDeviceIds.length" class="row items-center q-gutter-xs q-mb-sm q-pa-xs rounded-borders warehouse-3d-tab__bar" data-test="bulk-bar">
                <div class="col text-caption">{{ t('inventory.warehouse3d.selectedCount', { count: selectedDeviceIds.length }, selectedDeviceIds.length) }}</div>
                <q-btn v-if="auth.canEdit && selectedLoose.length" dense unelevated no-caps color="primary" icon="drive_file_move" :label="t('inventory.warehouse3d.moveSelected')" data-test="bulk-move" @click="openMove" />
                <q-btn dense flat no-caps :label="t('inventory.warehouse3d.clearSelection')" data-test="bulk-clear" @click="clearSelection" />
              </div>
              <q-list v-if="rows.length" dense separator>
                <template v-for="group in groups" :key="`zone-${group.zoneId}`">
                  <q-item-label v-if="showGroups" header class="row items-center q-py-xs warehouse-3d-tab__group" :data-test="`group-${group.zoneId}`">
                    <q-checkbox
                      v-if="auth.canEdit" dense :model-value="groupState(group)" toggle-indeterminate
                      :aria-label="t('inventory.warehouse3d.selectGroup', { zone: group.name || t('inventory.warehouse3d.thisLocation') })"
                      @update:model-value="toggleGroup(group)"
                    />
                    <span class="q-ml-xs cursor-pointer text-weight-medium" @click="selectZone(group.zoneId)">
                      {{ group.name || t('inventory.warehouse3d.thisLocation') }}
                    </span>
                    <span class="text-grey-6 q-ml-xs">({{ group.rows.length }})</span>
                  </q-item-label>
                  <q-item
                    v-for="row in group.rows" :key="row.id" clickable :active="selectedDeviceIds.includes(row.id)" active-class="warehouse-3d-tab__active"
                    :data-test="`device-${row.id}`" @click="selectDevice(row, $event)"
                  >
                    <q-item-section v-if="auth.canEdit" side @click.stop>
                      <q-checkbox v-if="!row.inCaseId" dense :model-value="selectedDeviceIds.includes(row.id)" :data-test="`check-${row.id}`" @update:model-value="toggleChecked(row.id)" />
                    </q-item-section>
                    <q-item-section avatar><q-icon :name="row.isCase ? 'luggage' : 'memory'" size="xs" /></q-item-section>
                    <q-item-section>
                      <q-item-label>{{ row.label }}</q-item-label>
                      <q-item-label caption>
                        {{ row.product }}<template v-if="row.caseLabel"> · {{ t('inventory.warehouse3d.inCase', { case: row.caseLabel }) }}</template>
                        <template v-if="!showGroups && zoneNameOf(row)"> · {{ zoneNameOf(row) }}</template>
                      </q-item-label>
                    </q-item-section>
                  </q-item>
                </template>
              </q-list>
              <q-list v-if="stockRows.length" dense separator data-test="stock-list">
                <q-item-label header class="q-py-xs warehouse-3d-tab__group text-weight-medium">{{ t('bulkStock.trackingBulk') }}</q-item-label>
                <q-item v-for="row in stockRows" :key="row.key" clickable :active="selectedStockKeys.includes(row.key)" active-class="warehouse-3d-tab__active" :data-test="`stock-${row.key}`" @click="selectStock(row)">
                  <q-item-section avatar><q-icon name="inventory_2" size="xs" /></q-item-section>
                  <q-item-section>
                    <q-item-label>{{ row.product }}</q-item-label>
                    <q-item-label v-if="row.zone" caption>{{ row.zone }}</q-item-label>
                  </q-item-section>
                  <q-item-section side class="text-weight-medium">{{ row.count }}</q-item-section>
                </q-item>
              </q-list>
            </template>
          </template>
          <template v-else-if="side === 'layout'">
          <FloorPlanPanel
            v-if="auth.canEdit" v-model:visible="planVisible" :plan="planShown" :can-edit="auth.canEdit" :uploading="planUploading" :calibrating="calibrating" :moving="movingPlan" :picked="scalePoints.length"
            @file="onPlanFile" @change="onPlanChange" @preview="onPlanPreview" @remove="onPlanRemove" @scale="startScale" @cancel-scale="stopScale" @move="startMovePlan" @cancel-move="stopDraw"
          />
          <LayoutEditorPanel
            :zone="editZone" :findings="editFindings" :change-count="changeCount" :can-undo="canUndo" :can-redo="canRedo" :saving="saving"
              :unplaced="editUnplaced" @place="onPlace"
            :drawing="drawing" :draw-kind="drawKind" :draw-type="drawType" :draw-note="drawNote" :parent-options="parentOptions" :code-problem="editCodeProblem"
            @patch="onPatch" @undo="undo" @redo="redo" @save="saveLayout" @discard="discardLayout"
            @draw="startDraw" @cancel-draw="stopDraw" @finish-outline="finishSketch" @import-dxf="dxfOpen = true" @shape="onShape"
            :shape-problems="editShapeProblems" :hole-count="editHoleCount" :has-shape="editHasShape" :can-shape="editCanShape" :corner-picked="vertexPicked != null" :sketch-count="sketch.points.length" :view-axes="viewAxes" :can-openings="editCanOpenings" :openings="editOpenings" :placing-kind="placingKind" @opening="onOpening" @update-new="onUpdateNew" @add-levels="onAddLevels" @duplicate="onDuplicate" @remove="onRemoveNew"
          />
          </template>
          <WarehouseDataCheck
            v-else :findings="findings" :stats="siteScene.stats" :coverage="coverage"
            @open-zone="id => emit('open-zone', id)" @open-product="id => emit('open-product', id)"
          />
        </div>
        <div v-if="side === 'devices' && stockToMove" class="row items-center q-gutter-xs q-mt-sm q-pa-xs rounded-borders warehouse-3d-tab__bar" data-test="stock-bar">
          <div class="col text-caption ellipsis">{{ stockToMove.count }} × {{ stockToMove.product }}</div>
          <q-btn dense unelevated no-caps color="primary" icon="drive_file_move" :label="t('inventory.warehouse3d.moveSelected')" data-test="stock-move" @click="stockMoveOpen = true" />
        </div>
        <DevicePositionEditor
          v-if="(side === 'devices' || (editing && side === 'layout')) && placing.length" :devices="placing" :drawn="drawn" :in-bin="allInBins"
          :draft-mode="editing" :stacking="editing && !selectedPile" :stack-options="stackOptions" :view-axes="viewAxes" :frame-rotation="frameRotation" class="warehouse-3d-tab__editor" @change="onDeviceChange"
        />
        </div>
      </div>
    </div>

    <DxfImportDialog v-model="dxfOpen" @import="onDxfImport" />

    <EcDialog v-model="scaleOpen" @hide="stopScale" data-test="scale-dialog" :title="t('inventory.warehouse3d.plan.setScale')" size="sm">
      <div class="text-body2 q-mb-sm">{{ t('inventory.warehouse3d.plan.scaleAsk', { shown: scaleShown }) }}</div>
      <CalcInput v-model="scaleReal" :min="1" suffix="cm" autofocus :label="t('inventory.warehouse3d.plan.distance')" data-test="scale-real" @commit="v => { scaleReal = v }" @keyup.enter="applyScale" />
      <template #actions>
        <q-btn flat no-caps :label="t('common.cancel')" @click="scaleOpen = false" />
        <q-btn unelevated no-caps color="primary" :label="t('inventory.warehouse3d.plan.apply')" :disable="!(Number(scaleReal) > 0)" data-test="scale-apply" @click="applyScale" />
      </template>
    </EcDialog>

    <EcDialog v-model="conflictOpen" data-test="conflict-dialog" :title="t('inventory.warehouse3d.editor.conflictTitle')">
      <div class="q-mb-sm">{{ t('inventory.warehouse3d.editor.conflictText') }}</div>
      <q-list dense>
        <q-item v-for="change in foreign.slice(0, 8)" :key="change.id" dense>
          <q-item-section>
            <q-item-label>{{ change.name }}<EcStatusChip v-if="change.mine" :label="t('inventory.warehouse3d.editor.conflictMine')" tone="warning" class="q-ml-sm" /></q-item-label>
            <q-item-label caption>{{ t(`inventory.warehouse3d.editor.conflict_${change.kind}`) }}</q-item-label>
          </q-item-section>
        </q-item>
      </q-list>
      <div v-if="foreign.length > 8" class="text-caption text-grey-7">{{ t('inventory.warehouse3d.editor.conflictMore', { count: foreign.length - 8 }) }}</div>
      <template #actions>
        <q-btn flat no-caps color="negative" :label="t('inventory.warehouse3d.editor.conflictDiscard')" data-test="conflict-discard" @click="discardForConflict" />
        <q-btn v-if="!conflictFromSave" flat no-caps color="primary" :label="t('inventory.warehouse3d.editor.conflictKeep')" data-test="conflict-keep" @click="acknowledgeConflict" />
        <q-btn v-else unelevated no-caps color="primary" :label="t('inventory.warehouse3d.editor.conflictSaveAnyway')" data-test="conflict-save" @click="saveAnyway" />
      </template>
    </EcDialog>

    <EcDialog v-model="leaveOpen" data-test="leave-dialog" :title="t('inventory.warehouse3d.editor.leaveTitle')" size="sm">
      {{ t('inventory.warehouse3d.editor.leaveText', { count: changeCount }, changeCount) }}
      <template #actions>
        <q-btn flat no-caps :label="t('inventory.warehouse3d.editor.leaveKeep')" data-test="leave-keep" @click="leaveOpen = false" />
        <q-btn flat no-caps color="negative" :label="t('inventory.warehouse3d.editor.leaveDiscard')" data-test="leave-discard" @click="leaveWith(false)" />
        <q-btn unelevated no-caps color="primary" :label="t('inventory.warehouse3d.editor.save', { count: changeCount }, changeCount)" :loading="saving" data-test="leave-save" @click="leaveWith(true)" />
      </template>
    </EcDialog>

    <MoveStockDialog v-model="stockMoveOpen" :row="stockToMove" :options="moveOptions" @moved="clearSelection" />

    <EcDialog v-model="moveOpen" data-test="move-dialog" :title="t('inventory.warehouse3d.moveTitle', { count: selectedLoose.length }, selectedLoose.length)">
      <SearchSelect v-model="moveTarget" :options="moveOptions" :label="t('inventory.warehouse3d.moveTo')" autofocus data-test="move-target" />
      <div class="text-caption text-grey-7 q-mt-sm">{{ t('inventory.warehouse3d.moveHint') }}</div>
      <template #actions>
        <q-btn flat no-caps :label="t('app.actions.cancel')" @click="moveOpen = false" />
        <q-btn unelevated no-caps color="primary" :label="t('inventory.warehouse3d.moveSelected')" :disable="moveTarget == null" :loading="moving" data-test="move-confirm" @click="confirmMove" />
      </template>
    </EcDialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import MoveStockDialog from './MoveStockDialog.vue'
import { useInventoryStore } from '../stores/inventory'
import { useProductModelsStore } from '../stores/productModels'
import { useStockLevels } from '../composables/useStockLevels'
import { useSitesStore } from '../stores/sites'
import { isOnline } from '../services/offline/orbitSync'
import CalcInput from './CalcInput.vue'
import { buildWarehouseScene, carrierOf, dimensionCoverage } from '../utils/warehouse-scene'
import { FLOOR, GROUND, isConnector, levelChoiceOf, levelParts, levelWith, levelsOf, newInBuilding } from '../utils/building-floors'
import { addressOfArea, areaWith, mapAreas, zonesInArea } from '../utils/map-areas'
import { devicesIn, deviceLabel, groupByZone, pilesOf, relativeZoneName, stockRowsIn, zoneAndDescendants, zonePath } from '../utils/warehouse-devices'
import { modelToDraw } from '../utils/product-models'
import { useAuthStore } from '../stores/auth'
import Warehouse3DView from './Warehouse3DView.vue'
import WarehouseDataCheck from './WarehouseDataCheck.vue'
import DevicePositionEditor from './DevicePositionEditor.vue'
import LayoutEditorPanel from './LayoutEditorPanel.vue'
import FloorSelect from './FloorSelect.vue'
import FloorPlanPanel from './FloorPlanPanel.vue'
import DxfImportDialog from './DxfImportDialog.vue'
import { calibrate, newFloorPlan, sanitizeFloorPlan } from '../utils/floor-plan'
import {
  GRID_CM, MIN_SIZE_CM, NEW_ZONE_DEFAULTS, addLevels, applyLayout, baseHeightFor, changesFrom, codeProblems, createHistory, createZone, createsFrom, dragResult, isPending, duplicateZone,
  handlesFor, isNew, layoutOf, mergeDraft, placeAt, placeZone, removeNewZone, snap,
} from '../utils/layout-editor'
import {
  addHole, addOpening, clearShape, dragVertex, moveOpening, openingHandles, parseHandle, parseOpeningHandle, removeOpening, updateOpening, removeHole, removeVertex, pointInside, shapeFromPlan, shapeOfZone, shapeProblems, startShape, vertexHandles,
} from '../utils/room-shape'
import { measureRect } from '../utils/layout-measure'
import {
  applyDevicePatch, deviceChangesFrom, deviceHandles, dragDevice, isPileId, liftDevice, mergeDevices, isDeviceKey, itemsStandingOn, restOn, rotateDevice, supportAt,
} from '../utils/device-editor'
import { changesKey, foreignChanges, roomsTouched, snapshotLayout } from '../utils/layout-conflicts'
import SearchSelect from './SearchSelect.vue'

const emit = defineEmits(['open-zone', 'open-product'])
const { t } = useI18n()
const store = useInventoryStore()
const sitesStore = useSitesStore()
const modelsStore = useProductModelsStore()
const auth = useAuthStore()
const $q = useQuasar()

const side = ref('devices')
const unsupported = ref(false)
const siteId = ref(sitesStore.currentSiteId)
const selectedZoneId = ref(null)
const selectedDeviceIds = ref([])
const moveOpen = ref(false)
const moveTarget = ref(null)
const moving = ref(false)

const activeSiteId = computed(() => (sitesStore.multiSite ? siteId.value : null))
const siteOptions = computed(() => sitesStore.activeSites.map(site => ({ label: site.name, value: site.id })))

// --- Editing the layout ---------------------------------------------------------------------
// Edits are kept as a draft laid over the saved zones: the view and the check show the draft at
// once, nothing is written until Save, and every step can be undone.
const editing = ref(false)
const draft = ref(new Map())
const history = createHistory()
const historyTick = ref(0)
const saving = ref(false)
const leaveOpen = ref(false)
const viewZones = computed(() => (editing.value ? mergeDraft(store.zones, draft.value) : store.zones))
// Someone else changing the same room while this editor is open (last save wins, but not unnoticed).
const baseline = ref(null) // every location's layout when editing started or last saved
const acknowledged = ref('')
const conflictOpen = ref(false)
const conflictFromSave = ref(false)
const foreign = computed(() => {
  if (!editing.value || !baseline.value) return []
  const rooms = roomsTouched(store.zones, draft.value, selectedZoneId.value)
  return foreignChanges(baseline.value, store.zones, rooms, draft.value)
})
const foreignKey = computed(() => changesKey(foreign.value))
const unackedForeign = computed(() => foreign.value.length > 0 && foreignKey.value !== acknowledged.value)
function takeBaseline() {
  baseline.value = snapshotLayout(store.zones)
  acknowledged.value = ''
}
function openConflict(fromSave) {
  conflictFromSave.value = fromSave
  conflictOpen.value = true
}
function acknowledgeConflict() {
  acknowledged.value = foreignKey.value
  conflictOpen.value = false
}
async function saveAnyway() {
  acknowledged.value = foreignKey.value
  conflictOpen.value = false
  await saveLayout()
}
function discardForConflict() {
  conflictOpen.value = false
  resetEditing()
}
const drawing = ref(false)
const drawType = ref('rack')
const drawKind = ref('rect') // 'rect': drag a rectangle; 'poly': click the corners of a room outline; 'points': pick points to set the scale of the reference image
const sketch = ref({ points: [], hover: null })
const showMeasures = ref(true)
// The outline being drawn, in the scene's coordinates for the view.
const sketchView = computed(() => (drawing.value && drawKind.value !== 'rect' ? sketch.value : null))
const viewDevices = computed(() => (editing.value ? mergeDevices(store.devices, draft.value) : store.devices))
// Piles of units counted by quantity are placed like devices, in the same draft.
const piles = computed(() => pilesOf(store.stockLevels, store.products))
const viewStock = computed(() => (editing.value ? mergeDevices(piles.value, draft.value) : piles.value))
const placeable = computed(() => [...store.devices, ...piles.value])
const deviceChanges = computed(() => deviceChangesFrom(placeable.value, draft.value))
const changeCount = computed(() => changesFrom(store.zones, draft.value).length + createsFrom(draft.value).length + deviceChanges.value.length)
const canUndo = computed(() => historyTick.value >= 0 && history.canUndo)
const canRedo = computed(() => historyTick.value >= 0 && history.canRedo)
const editZone = computed(() => (editing.value && selectedZoneId.value != null ? viewZones.value.find(z => z.id === selectedZoneId.value) || null : null))
const editLayout = computed(() => {
  const layout = editZone.value ? layoutOf(editZone.value) : null
  return layout && layout.pos_x != null && layout.pos_y != null && layout.map_width > 0 && layout.map_depth > 0 ? layout : null
})
// A selected location with no position or size cannot be drawn or dragged until it is placed.
const editUnplaced = computed(() => editing.value && editZone.value != null && editLayout.value == null)
function onPlace() {
  if (saving.value) return // the draft is being saved: nothing may change under it
  if (selectedZoneId.value == null) return
  onPatch(placeZone(store.zones, draft.value, selectedZoneId.value, { defaultSiteId: sitesStore.defaultSite?.id ?? null }))
}
// Where the plan's axes run on screen, for arrow buttons that go the way they point, and the turn of the location the first selected device stands in.
const viewAxes = ref(null)
const frameRotation = computed(() => {
  const zoneId = placing.value[0]?.location_zone_id
  return Number(viewZones.value.find(z => z.id === zoneId)?.rotation) || 0
})
const editHasShape = computed(() => editZone.value != null && shapeOfZone(editZone.value) != null)
// Racks, shelves, bins and pallets stay rectangles; rooms, stages, trucks and workshops can have an outline.
const editCanShape = computed(() => editZone.value != null && ['warehouse', FLOOR, 'workshop', 'stage', 'truck'].includes(editZone.value.zone_type))
// Doors, windows and openings are cut into the walls of a room (a warehouse), not into a stage or truck.
const editCanOpenings = computed(() => editZone.value != null && editZone.value.zone_type === 'warehouse')
const editOpenings = computed(() => (editHasShape.value ? shapeOfZone(editZone.value).openings : []))
const editHoleCount = computed(() => (editHasShape.value ? shapeOfZone(editZone.value).holes.length : 0))
const editShapeProblems = computed(() => (editHasShape.value ? shapeProblems(shapeOfZone(editZone.value)) : []))
// What is wrong with the outline of any room in the draft, so it is not saved like that.
const shapeIssues = computed(() => viewZones.value.filter(z => draft.value.has(z.id) && shapeOfZone(z) && shapeProblems(shapeOfZone(z)).length).map(z => z.id))
// A room with an outline is edited by its corners (and the height and turn handles), not by its edges.
// A drawn device that is selected is edited instead of its location: drag it, turn it, lift it,
// drop it on another to stack it.
const editDeviceItem = computed(() => {
  if (!editing.value || placing.value.length !== 1) return null
  if (selectedPile.value) return scene.value.items.find(item => item.stock && item.stockKeys[0] === selectedPile.value.id) || null
  const [device] = placing.value
  return scene.value.items.find(item => (item.kind === 'device' || item.kind === 'case') && item.deviceIds[0] === device.id) || null
})
const stackOptions = computed(() => {
  if (!editing.value || selectedDevices.value.length !== 1) return []
  const [device] = selectedDevices.value
  const own = scene.value.items.find(item => item.deviceIds.includes(device.id))
  if (!own) return []
  const byId = new Map(viewDevices.value.map(d => [d.id, d]))
  const productById = new Map(store.products.map(p => [p.id, p]))
  const carried = itemsStandingOn(scene.value.items, device.id)
  return scene.value.items
    .filter(item => item.zoneId === own.zoneId && item.id !== own.id && item.kind !== 'fill' && item.deviceIds.length && !carried.has(item.id))
    .map((item) => {
      const first = byId.get(item.deviceIds[0])
      const name = productById.get(first?.product_id)?.name || ''
      return { value: item.deviceIds[0], label: [first ? deviceLabel(first) : '', name].filter(Boolean).join(' · ') + (item.kind === 'group' && item.count > 1 ? ` ×${item.count}` : '') }
    })
})
const editHandles = computed(() => {
  // A pile is turned and dragged along the floor, not lifted.
  if (editDeviceItem.value) return deviceHandles(editDeviceItem.value).filter(handle => !selectedPile.value || handle.kind === 'rotate')
  if (!editLayout.value || isPending(selectedZoneId.value)) return []
  if (!editHasShape.value) return handlesFor(editLayout.value)
  return [...handlesFor(editLayout.value).filter(h => h.kind === 'height' || h.kind === 'rotate'), ...vertexHandles(editZone.value), ...openingHandles(editZone.value)]
})
const vertexPicked = ref(null) // the corner last grabbed: { key, index }
const editBaseZ = computed(() => (editDeviceItem.value ? editDeviceItem.value.z : (editLayout.value?.pos_z ?? 0)))
const editFindings = computed(() => siteScene.value.findings.filter(f => f.zoneId === selectedZoneId.value || f.otherZoneId === selectedZoneId.value))
const newSiteId = computed(() => activeSiteId.value ?? sitesStore.defaultSite?.id ?? null)
const problemsByZone = computed(() => new Map(codeProblems(store.zones, draft.value).map(p => [p.id, p.problem])))
const editCodeProblem = computed(() => problemsByZone.value.get(selectedZoneId.value) || null)
// A location can sit in any other location of the site, except itself and what is in it; a bin holds things.
const parentOptions = computed(() => {
  const id = selectedZoneId.value
  if (id == null || !isNew(id)) return []
  const below = new Set([id])
  let grew = true
  while (grew) {
    grew = false
    for (const z of viewZones.value) if (!below.has(z.id) && below.has(z.parent_id)) { below.add(z.id); grew = true }
  }
  return viewZones.value
    .filter(z => !below.has(z.id) && z.zone_type !== 'bin')
    .map(z => ({ label: zonePath(viewZones.value, z.id).map(p => p.name).join(' / '), value: z.id }))
})
const sameDraft = (a, b) => JSON.stringify([...a]) === JSON.stringify([...b])

function setDraft(next) {
  draft.value = next
  historyTick.value += 1
}
// One step in the history for each change made with the numbers, one for each drag.
function onPatch(patch) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  if (selectedZoneId.value == null) return
  if (isPending(selectedZoneId.value)) {
    // Saved while offline: the real location does not exist yet, so there is nothing to change.
    $q.notify({ type: 'warning', message: t('inventory.warehouse3d.editor.pendingZone') })
    return
  }
  const next = applyLayout(store.zones, draft.value, selectedZoneId.value, patch)
  if (sameDraft(next, draft.value)) return
  history.push(draft.value)
  setDraft(next)
}
let drag = null
// Drawing: dragging on the floor stretches a new location between the two points (snapped to the
// grid); a click without a drag makes one of the type's usual size. One history step either way.
let drawDrag = null
function onDrawDrag(event) {
  if (event.phase === 'start') {
    // What it is drawn in is looked for among the locations that are shown, not in a hidden warehouse on the same spot.
    drawDrag = event.point ? { baseDraft: new Map(draft.value), start: event.point, shown: shownZones.value, level: drawLevel.value, result: null } : null
    return
  }
  if (!drawDrag) return
  const point = event.point
  const rect = point && Math.abs(point.x - drawDrag.start.x) >= MIN_SIZE_CM && Math.abs(point.y - drawDrag.start.y) >= MIN_SIZE_CM
    ? {
      x: snap(Math.min(drawDrag.start.x, point.x), GRID_CM), y: snap(Math.min(drawDrag.start.y, point.y), GRID_CM),
      w: Math.max(MIN_SIZE_CM, snap(Math.abs(point.x - drawDrag.start.x), GRID_CM)), d: Math.max(MIN_SIZE_CM, snap(Math.abs(point.y - drawDrag.start.y), GRID_CM)),
    }
    : null
  if (event.phase === 'end') {
    const place = drawPlace(rect)
    if (!place) {
      setDraft(drawDrag.baseDraft)
      drawDrag = null
      $q.notify({ type: 'warning', message: t('inventory.floors.openHere') })
      return
    }
    const made = createZone(store.zones, drawDrag.baseDraft, {
      type: drawType.value, siteId: newSiteId.value, area: area.value, ...place,
      rect: rect || { x: snap(drawDrag.start.x, GRID_CM), y: snap(drawDrag.start.y, GRID_CM) },
    })
    history.push(drawDrag.baseDraft)
    setDraft(made.draft)
    drawDrag = null
    drawing.value = false
    selectZone(made.id)
    side.value = 'layout'
    return
  }
  // Moving: show the rectangle so far.
  const place = rect && drawPlace(rect)
  if (place) setDraft(createZone(store.zones, drawDrag.baseDraft, { type: drawType.value, siteId: newSiteId.value, area: area.value, ...place, rect }).draft)
  else if (rect) setDraft(drawDrag.baseDraft)
}
function drawPlace(rect) {
  const at = rect ? { x: rect.x + rect.w / 2, y: rect.y + rect.d / 2 } : { x: snap(drawDrag.start.x, GRID_CM), y: snap(drawDrag.start.y, GRID_CM) }
  return placeAt(drawDrag.shown, at, { type: drawType.value, level: drawDrag.level })
}
function startDraw(type, kind = 'rect') {
  if (saving.value) return // the draft is being saved: nothing may change under it
  stopModes()
  drawKind.value = kind
  drawType.value = kind === 'poly' ? (type === FLOOR ? FLOOR : 'warehouse') : (type || drawType.value)
  sketch.value = { points: [], hover: null }
  drawing.value = true
}
function stopDraw() {
  drawing.value = false
  sketch.value = { points: [], hover: null }
}
watch(drawing, (on) => { if (!on) sketch.value = { points: [], hover: null } })

// --- One address, or one warehouse, at a time ---------------------------------------------------
// Every address at the site has a map of its own. A map with several top-level locations shows all of
// them until one is chosen.
const siteZones = computed(() => viewZones.value.filter(z => activeSiteId.value == null || (z.effective_site_id ?? sitesStore.defaultSite?.id) === activeSiteId.value))
const areaRootId = ref(null) // a top-level location at the chosen address
const rootId = ref(null)
const areas = computed(() => mapAreas(siteZones.value))
const area = computed(() => areaWith(areas.value, areaRootId.value) || areas.value[0] || null)
const savedRoots = one => (one?.roots || []).filter(z => !isNew(z.id))
const activeRootId = computed(() => (savedRoots(area.value).length > 1 && savedRoots(area.value).some(z => z.id === rootId.value) ? rootId.value : null))
// An address with one location is one choice; one with several can be opened whole or one by one.
const mapOptions = computed(() => areas.value.flatMap((one) => {
  const roots = savedRoots(one)
  if (!roots.length) return []
  const nameOf = z => z.name || z.code
  const address = one.label || t('inventory.noAddress')
  if (areas.value.length > 1 && roots.length === 1) return [{ value: `map ${roots[0].id}`, label: nameOf(roots[0]), caption: address }]
  const whole = areas.value.length > 1 ? { label: address, caption: roots.map(nameOf).join(', ') } : { label: t('common.all') }
  if (roots.length === 1) return []
  return [{ value: `map ${roots[0].id}`, ...whole }, ...roots.map(z => ({ value: `one ${z.id}`, label: nameOf(z), inside: areas.value.length > 1 }))]
}))
const mapChoice = computed(() => (activeRootId.value != null ? `one ${activeRootId.value}` : `map ${savedRoots(area.value)[0]?.id}`))
const rootOf = id => zonePath(viewZones.value, id)[0]?.id ?? null
const shownZones = computed(() => {
  const onMap = areas.value.length > 1 ? zonesInArea(siteZones.value, area.value) : siteZones.value
  if (activeRootId.value == null) return onMap
  // New top-level locations that are not saved yet stay in view, so none is forgotten in the draft.
  const roots = [activeRootId.value, ...onMap.filter(z => z.parent_id == null && isNew(z.id)).map(z => z.id)]
  const ids = new Set(roots.flatMap(id => [...zoneAndDescendants(onMap, id)]))
  return onMap.filter(z => ids.has(z.id))
})
function showMap(choice) {
  const [kind, id] = choice.split(' ')
  stopModes()
  areaRootId.value = Number(id)
  rootId.value = kind === 'one' ? Number(id) : null
  if (selectedZoneId.value != null && !shownZones.value.some(z => z.id === selectedZoneId.value)) selectZone(null)
}

// --- One floor at a time ----------------------------------------------------------------------------
// In a building with several floors: all of them, or one with what is above it hidden and what is
// below it faded. Drawing happens on the floor that is shown, or on the ground when all are.
const levelChoice = ref(null)
const levels = computed(() => levelsOf(shownZones.value))
const level = computed(() => levelWith(levels.value, levelChoice.value))
const drawLevel = computed(() => level.value || levelWith(levels.value, GROUND))
const drawZ = computed(() => Number(level.value?.floors[0]?.pos_z) || 0)
const drawNote = computed(() => (levels.value.length && !level.value && drawType.value !== FLOOR ? t('inventory.floors.drawsOnGround') : ''))
function showLevel(key) {
  stopModes()
  levelChoice.value = key
  const hidden = level.value && selectedZoneId.value != null && levelParts(shownZones.value, level.value).above.has(selectedZoneId.value)
  if (hidden) selectZone(null)
}

// --- The reference image to trace over ---------------------------------------------------------
// It belongs to the map of an address, not to the layout draft: each change is saved on its own, last save
// wins. The site keeps the image of the map with its oldest location (the only one while there is one
// address), the other maps have it on a location.
const MAX_PLAN_BYTES = 15 * 1024 * 1024
const planSite = computed(() => sitesStore.sites.find(item => item.id === newSiteId.value) || null)
const planRoots = computed(() => (area.value?.roots || []).filter(z => z.id > 0).sort((a, b) => a.id - b.id))
const isFirstMap = computed(() => {
  const saved = areas.value.flatMap(a => a.roots).map(z => z.id).filter(id => id > 0)
  return !saved.length || planRoots.value[0]?.id === Math.min(...saved)
})
// The location that holds the image of this map; none when the site does.
// An upper floor has an image of its own, kept on that floor.
const planFloors = computed(() => (level.value?.floors || []).filter(z => z.id > 0).sort((a, b) => a.id - b.id))
const planUpstairs = computed(() => Boolean(level.value && level.value.key !== GROUND))
const planZone = computed(() => (planUpstairs.value ? planFloors.value.find(z => z.floor_plan) || planFloors.value[0] || null : planRoots.value.find(z => z.floor_plan) || (isFirstMap.value ? null : planRoots.value[0]) || null))
// Where the image of this map is kept (no zoneId: on the site); null while what it would be kept on is not saved.
const planTarget = computed(() => {
  if (!planSite.value || (!planZone.value && (planUpstairs.value || !isFirstMap.value))) return null
  return { siteId: planSite.value.id, zoneId: planZone.value?.id ?? null }
})
const planOf = target => (!target ? null : target.zoneId != null ? store.zones.find(z => z.id === target.zoneId)?.floor_plan : sitesStore.sites.find(s => s.id === target.siteId)?.floor_plan) || null
const planSaved = computed(() => planOf(planTarget.value))
const planVisible = ref(true)
const planPreview = ref(null) // a change in flight (the opacity slider), shown before it is saved
const planUploading = ref(false)
const planUrl = ref('')
const planAspect = ref(1)
const planShown = computed(() => (planSaved.value ? { ...planSaved.value, ...(planPreview.value || {}) } : null))
const referenceView = computed(() => (side.value === 'layout' && planVisible.value && planShown.value && planUrl.value ? { ...planShown.value, z: drawZ.value, url: planUrl.value } : null))
let planLoad = 0
function revokePlanUrl() {
  if (planUrl.value) URL.revokeObjectURL(planUrl.value)
  planUrl.value = ''
}
function measureImage(url) {
  return new Promise((resolve) => {
    const image = new Image()
    image.onload = () => resolve(image.naturalWidth / image.naturalHeight || 1)
    image.onerror = () => resolve(1)
    image.src = url
  })
}
watch(() => planSaved.value?.file_id, async (fileId) => {
  const load = ++planLoad
  if (!fileId) { revokePlanUrl(); return }
  try {
    const blob = await sitesStore.loadFloorPlanImage(fileId)
    if (load !== planLoad) return
    const url = URL.createObjectURL(blob)
    planAspect.value = await measureImage(url)
    if (load !== planLoad) { URL.revokeObjectURL(url); return }
    revokePlanUrl()
    planUrl.value = url
  } catch {
    if (load === planLoad) { revokePlanUrl(); if (isOnline()) $q.notify({ type: 'negative', message: t('inventory.warehouse3d.plan.loadFailed') }) }
  }
}, { immediate: true })
onBeforeUnmount(revokePlanUrl)

async function savePlan(plan, target = planTarget.value) {
  if (!target) return
  const args = plan ? [plan] : [null, planOf(target)?.file_id]
  try {
    if (target.zoneId != null) await store.setZoneFloorPlan(target.zoneId, ...args)
    else await sitesStore.setFloorPlan(target.siteId, ...args)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('inventory.warehouse3d.editor.saveFailed') })
  } finally {
    planPreview.value = null
  }
}
function onPlanPreview(patch) { planPreview.value = patch }
function onPlanChange(patch) {
  if (!planSaved.value) return
  savePlan(sanitizeFloorPlan({ ...planSaved.value, ...patch }))
}
async function onPlanFile(file) {
  if (!planSite.value) return
  if (!/^image\/(png|jpe?g|webp)$/.test(file.type)) { $q.notify({ type: 'warning', message: t('inventory.warehouse3d.plan.notImage') }); return }
  if (file.size > MAX_PLAN_BYTES) { $q.notify({ type: 'warning', message: t('inventory.warehouse3d.plan.tooLarge') }); return }
  if (!planTarget.value) { $q.notify({ type: 'warning', message: t('inventory.floors.saveFirst') }); return }
  if (!isOnline()) { $q.notify({ type: 'warning', message: t('inventory.warehouse3d.plan.needsConnection') }); return }
  planUploading.value = true
  // Another map can be chosen while the image is sent.
  const target = planTarget.value
  const centre = planCentreOfRooms()
  try {
    const uploaded = await sitesStore.uploadFloorPlanImage(target.siteId, file)
    const url = URL.createObjectURL(file)
    const aspect = await measureImage(url)
    URL.revokeObjectURL(url)
    // A replacement keeps the place and scale it had; a first image starts around the rooms.
    const old = planOf(target)
    const next = old ? { ...old, file_id: uploaded.id, width: old.width } : newFloorPlan(uploaded.id, aspect, { centre })
    if (planTarget.value?.siteId === target.siteId && planTarget.value.zoneId === target.zoneId) planAspect.value = aspect
    await savePlan(next, target)
    $q.notify({ type: 'positive', message: t('inventory.warehouse3d.plan.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('inventory.warehouse3d.plan.loadFailed') })
  } finally {
    planUploading.value = false
  }
}
async function onPlanRemove() {
  stopScale()
  await savePlan(null)
  $q.notify({ type: 'info', message: t('inventory.warehouse3d.plan.removed') })
}
function planCentreOfRooms() {
  const rooms = shownZones.value.filter(z => z.parent_id == null && z.map_width && z.map_depth && z.pos_x != null && z.pos_y != null)
  if (!rooms.length) return { x: 0, y: 0 }
  const x0 = Math.min(...rooms.map(z => z.pos_x)), x1 = Math.max(...rooms.map(z => z.pos_x + z.map_width))
  const y0 = Math.min(...rooms.map(z => z.pos_y)), y1 = Math.max(...rooms.map(z => z.pos_y + z.map_depth))
  return { x: (x0 + x1) / 2, y: (y0 + y1) / 2 }
}

// Setting the scale: two points on the picture, then what they are apart in reality.
const calibrating = computed(() => drawing.value && drawKind.value === 'points' && !placingKind.value)
const scalePoints = ref([])
const scaleOpen = ref(false)
const scaleReal = ref(null)
const scaleShown = computed(() => {
  const [a, b] = scalePoints.value
  return a && b ? `${Math.round(Math.hypot(b.x - a.x, b.y - a.y))} cm` : ''
})
function startScale() {
  if (!planSaved.value || planSaved.value.locked) return
  stopModes()
  drawKind.value = 'points'
  sketch.value = { points: [], hover: null }
  drawing.value = true
}
function stopScale() {
  if (drawKind.value === 'points') stopDraw()
  scalePoints.value = []
  scaleOpen.value = false
}
function onScalePoint(event) {
  if (event.phase === 'hover') {
    if (scalePoints.value.length === 1 && event.point) sketch.value = { ...sketch.value, hover: { x: event.point.x, y: event.point.y, z: drawZ.value + 0.5 } }
    return
  }
  if (event.phase !== 'end' || !event.point) return
  const point = { x: Math.round(event.point.x), y: Math.round(event.point.y), z: drawZ.value + 0.5 }
  scalePoints.value = [...scalePoints.value, point].slice(0, 2)
  sketch.value = { points: scalePoints.value, hover: null }
  if (scalePoints.value.length === 2) {
    scaleReal.value = null
    scaleOpen.value = true
  }
}
function applyScale() {
  const [a, b] = scalePoints.value
  const real = Number(scaleReal.value)
  if (!planSaved.value || !a || !b || !(real > 0)) return
  const next = calibrate(planSaved.value, planAspect.value, a, b, real)
  stopScale()
  savePlan(next)
}
watch(drawing, (on) => { if (!on) scalePoints.value = [] })

// Dragging the picture along the floor: a drag anywhere moves it by how far the pointer went.
const movingPlan = ref(false)
let planDragFrom = null
function startMovePlan() {
  if (!planSaved.value || planSaved.value.locked) return
  stopModes()
  drawKind.value = 'rect'
  sketch.value = { points: [], hover: null }
  movingPlan.value = true
  drawing.value = true
}
function onPlanDrag(event) {
  // A locked or removed picture cannot be moved, also if it got locked in the middle of a drag.
  if (!planSaved.value || planSaved.value.locked) {
    planDragFrom = null
    planPreview.value = null
    return
  }
  if (event.phase === 'start') {
    if (event.point) planDragFrom = { point: event.point, x: planSaved.value.x, y: planSaved.value.y }
    return
  }
  if (!planDragFrom) return
  const moved = event.point
    ? { x: Math.round(planDragFrom.x + event.point.x - planDragFrom.point.x), y: Math.round(planDragFrom.y + event.point.y - planDragFrom.point.y) }
    : null
  if (event.phase === 'move') {
    if (moved) planPreview.value = moved
    return
  }
  if (event.phase === 'end') {
    // Let go off the floor (no point): keep where it was last shown.
    const final = moved || (planPreview.value && { x: planPreview.value.x, y: planPreview.value.y })
    planDragFrom = null
    if (final) savePlan(sanitizeFloorPlan({ ...planSaved.value, ...final }))
    else planPreview.value = null
  }
}
watch(drawing, (on) => { if (!on) { movingPlan.value = false; planDragFrom = null } })

// Clicking the corners of a room: a click near the first corner (or Enter / the Finish button)
// closes the outline.
const CLOSE_CM = 30
function onSketch(event) {
  if (event.phase === 'hover') {
    if (sketch.value.points.length && event.point) sketch.value = { ...sketch.value, hover: { x: snap(event.point.x, GRID_CM), y: snap(event.point.y, GRID_CM), z: drawZ.value + 0.5 } }
    return
  }
  if (event.phase !== 'end' || !event.point) return
  const point = { x: snap(event.point.x, GRID_CM), y: snap(event.point.y, GRID_CM) }
  const first = sketch.value.points[0]
  if (first && sketch.value.points.length >= 3 && Math.hypot(point.x - first.x, point.y - first.y) <= CLOSE_CM) {
    finishSketch()
    return
  }
  const last = sketch.value.points[sketch.value.points.length - 1]
  if (last && last.x === point.x && last.y === point.y) return
  sketch.value = { points: [...sketch.value.points, { ...point, z: drawZ.value + 0.5 }], hover: null }
}
// A room on the ground stands by itself; one on an upper floor is in that floor, and a floor in its building.
function outlinePlace(patch, type) {
  if (type !== FLOOR && !planUpstairs.value) return { parentId: null }
  const inside = pointInside(patch.map_shape)
  return placeAt(shownZones.value, { x: patch.pos_x + inside.x, y: patch.pos_y + inside.y }, { type, level: drawLevel.value })
}
function finishSketch() {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const points = sketch.value.points
  if (points.length < 3) return
  const patch = shapeFromPlan(points)
  if (shapeProblems(patch.map_shape).length) {
    $q.notify({ type: 'negative', message: t('inventory.warehouse3d.editor.shape_crossing') })
    return
  }
  const place = outlinePlace(patch, drawType.value)
  if (!place) {
    $q.notify({ type: 'warning', message: t('inventory.floors.openHere') })
    return
  }
  const made = createZone(store.zones, draft.value, {
    type: drawType.value, siteId: newSiteId.value, area: area.value, ...place,
    rect: { x: patch.pos_x, y: patch.pos_y, w: patch.map_width, d: patch.map_depth },
  })
  const next = new Map(made.draft)
  next.set(made.id, { ...next.get(made.id), ...patch })
  history.push(draft.value)
  setDraft(next)
  stopDraw()
  selectZone(made.id)
  side.value = 'layout'
}

// Rooms from a CAD drawing: each chosen closed outline becomes a new room in the draft, all as one undo step.
const dxfOpen = ref(false)
function onDxfImport(imported) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  let next = draft.value
  let last = null
  let skipped = 0
  let open = 0 // where the floor that is shown does not reach
  for (const room of imported) {
    const patch = shapeFromPlan(room.points)
    if (shapeProblems(patch.map_shape).length) { skipped += 1; continue }
    const place = outlinePlace(patch, 'warehouse')
    if (!place) { open += 1; continue }
    const made = createZone(store.zones, next, {
      type: 'warehouse', siteId: newSiteId.value, area: area.value, ...place,
      rect: { x: patch.pos_x, y: patch.pos_y, w: patch.map_width, d: patch.map_depth },
    })
    next = new Map(made.draft)
    next.set(made.id, { ...next.get(made.id), ...patch })
    last = made.id
  }
  if (last != null) {
    history.push(draft.value)
    setDraft(next)
    selectZone(last)
    side.value = 'layout'
  }
  if (open) $q.notify({ type: 'warning', message: t('inventory.floors.openHere') })
  const count = imported.length - skipped - open
  $q.notify({ type: count ? 'positive' : 'warning', message: t('inventory.warehouse3d.dxf.imported', { count }) + (skipped ? ` ${t('inventory.warehouse3d.dxf.crossing', { count: skipped })}` : '') })
}

// The buttons for a room's outline.
function onShape(action) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const zone = editZone.value
  if (!zone) return
  let patch = null
  if (action === 'start') patch = startShape(zone)
  else if (action === 'clear') patch = clearShape()
  else if (action === 'hole') patch = addHole(zone)
  else if (action === 'corner' && vertexPicked.value) patch = removeVertex(zone, vertexPicked.value.key, vertexPicked.value.index)
  else if (String(action).startsWith('hole:')) patch = removeHole(zone, action.slice(5))
  if (!patch) return
  if (action === 'corner') vertexPicked.value = null
  onPatch(patch)
}
// Doors, windows and openings: pick the kind, click the wall; the list in the panel edits them.
const placingKind = ref(null)
function startOpening(kind) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  if (!editCanOpenings.value) return
  stopModes()
  drawKind.value = 'points'
  sketch.value = { points: [], hover: null }
  placingKind.value = kind
  drawing.value = true
}
function onPlaceOpening(event) {
  if (event.phase !== 'end' || !event.point || !editZone.value) return
  const patch = addOpening(editZone.value, event.point, placingKind.value)
  if (!patch) {
    $q.notify({ type: 'warning', message: t('inventory.warehouse3d.editor.clickWall') })
    return
  }
  stopDraw()
  onPatch(patch)
}
function onOpening({ action, index, change }) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const zone = editZone.value
  if (!zone) return
  if (action === 'place') { startOpening(change); return }
  const patch = action === 'remove' ? removeOpening(zone, index) : updateOpening(zone, index, change)
  if (patch) onPatch(patch)
}
watch(drawing, (on) => { if (!on) placingKind.value = null })

const rootOfZone = zone => (zone ? rootOf(zone.id) : null)
// Name, code, type and parent of a location that has not been saved yet.
function onUpdateNew(patch) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const id = selectedZoneId.value
  if (id == null || !draft.value.has(id)) return
  const before = draft.value.get(id)
  const zone = { ...before, ...patch }
  // At the top level it is at the address of the map it is on, like one that is drawn there.
  if ('parent_id' in patch && patch.parent_id == null) Object.assign(zone, addressOfArea(area.value), { effective_site_id: newSiteId.value })
  const special = one => one.zone_type === FLOOR || isConnector(one)
  const moved = zone.parent_id !== before.parent_id
  let height = null // how high it stands, when that changes
  if (moved || (zone.zone_type !== before.zone_type && (special(zone) || special(before)))) {
    const parent = viewZones.value.find(z => z.id === zone.parent_id) || null
    // A floor, stairs or an elevator is as high as the building needs; the rest stands on what it is in.
    const fit = special(zone) ? newInBuilding(viewZones.value.filter(z => z.id !== id), zone.zone_type, parent) : {}
    const oldParent = viewZones.value.find(z => z.id === before.parent_id) || null
    if (zone.zone_type !== before.zone_type || isConnector(zone)) height = fit.pos_z ?? baseHeightFor(parent)
    // As high in the new one as it was in the old one; a floor only gets another height in another building.
    else if (zone.zone_type !== FLOOR) height = Number(before.pos_z || 0) - baseHeightFor(oldParent) + baseHeightFor(parent)
    else if (rootOfZone(parent) !== rootOfZone(oldParent)) height = fit.pos_z
    if (fit.map_height != null && (height != null || isConnector(zone))) zone.map_height = fit.map_height
    else if (special(before)) zone.map_height = NEW_ZONE_DEFAULTS[zone.zone_type]?.h ?? zone.map_height
  }
  let next = new Map(draft.value).set(id, zone)
  if (height != null) next = applyLayout(store.zones, next, id, { pos_z: height }) // with what is in it
  if (sameDraft(next, draft.value)) return
  history.push(draft.value)
  setDraft(next)
}
function onAddLevels(count) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const id = selectedZoneId.value
  if (id == null) return
  const made = addLevels(store.zones, draft.value, id, count)
  if (!made.ids.length) return
  history.push(draft.value)
  setDraft(made.draft)
}
function onDuplicate(options) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const id = selectedZoneId.value
  if (id == null) return
  const made = duplicateZone(store.zones, draft.value, id, { ...options, siteId: newSiteId.value })
  if (!made.ids.length) return
  history.push(draft.value)
  setDraft(made.draft)
  selectZone(made.ids[made.ids.length - 1])
}
function onRemoveNew() {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const id = selectedZoneId.value
  if (id == null || !isNew(id)) return
  const next = removeNewZone(store.zones, draft.value, id)
  history.push(draft.value)
  setDraft(next)
  selectZone(null)
}
// Dragging a device: along the floor (and onto what is under it), by the turn handle, by the lift handle.
let deviceDrag = null
function onDeviceDrag(event) {
  const item = editDeviceItem.value
  const [device] = placing.value
  if (event.phase === 'start') {
    deviceDrag = item && device && event.point ? {
      baseDraft: new Map(draft.value), item: { ...item }, device: { ...device }, handle: event.id, start: event.point, moved: false,
      base: drawn.value.get(device.id) || { x: 0, y: 0 },
      others: scene.value.items.filter(other => other.zoneId === item.zoneId && other.id !== item.id && !itemsStandingOn(scene.value.items, device.id).has(other.id)),
    } : null
    return
  }
  if (!deviceDrag) return
  if (event.phase === 'end') {
    deviceDrag = null
    return
  }
  if (!event.point) return
  const d = deviceDrag
  let patch = {}
  if (d.handle === 'rot') patch = rotateDevice(d.item, event.point)
  else if (d.handle === 'top') patch = liftDevice(d.item, d.item.z - (d.item.mapZ || 0), event.point)
  else if (d.handle === 'body') {
    patch = dragDevice(d.base, d.start, event.point)
    const centre = { x: d.item.x + d.item.w / 2 + (patch.map_x - d.base.x), y: d.item.y + d.item.d / 2 + (patch.map_y - d.base.y) }
    if (!isPileId(d.device.id)) patch = { ...patch, ...restOn(supportAt(d.others, centre), d.device) }
  }
  const next = applyDevicePatch(placeable.value, d.baseDraft, device.id, patch)
  if (!d.moved && sameDraft(next, d.baseDraft)) return
  if (!d.moved) {
    history.push(d.baseDraft)
    d.moved = true
  }
  setDraft(next)
}
// Numbers typed in the position editor while editing: one undo step for all of them.
function onDeviceChange(changes) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  let next = draft.value
  for (const { id, payload } of changes) next = applyDevicePatch(placeable.value, next, id, payload)
  if (sameDraft(next, draft.value)) return
  history.push(draft.value)
  setDraft(next)
}
function onEditDrag(event) {
  if (saving.value) return // the draft is being saved: nothing may change under it
  if (event.id === 'draw') {
    if (movingPlan.value) onPlanDrag(event)
    else if (editing.value && drawing.value) onDrawDrag(event)
    return
  }
  if (event.id === 'sketch') {
    if (editing.value && drawing.value && drawKind.value === 'poly') onSketch(event)
    else if (drawing.value && drawKind.value === 'points') (placingKind.value ? onPlaceOpening(event) : onScalePoint(event))
    return
  }
  if (editing.value && editDeviceItem.value) {
    onDeviceDrag(event)
    return
  }
  const id = selectedZoneId.value
  if (!editing.value || id == null) return
  if (event.phase === 'start') {
    const zone = viewZones.value.find(z => z.id === id)
    drag = zone && event.point ? { baseDraft: new Map(draft.value), base: layoutOf(zone), baseZone: zone, start: event.point, handle: event.id, moved: false } : null
    const picked = parseHandle(event.id)
    vertexPicked.value = picked ? { key: picked.key, index: picked.index } : null // grabbing anything else lets go of the corner
    return
  }
  if (!drag) return
  if (event.phase === 'end') {
    drag = null
    return
  }
  if (!event.point) return
  const corner = parseHandle(drag.handle)
  const opening = parseOpeningHandle(drag.handle)
  const result = opening != null
    ? moveOpening(drag.baseZone, opening, event.point)
    : corner
    ? dragVertex(drag.baseZone, corner, { x: snap(event.point.x, GRID_CM), y: snap(event.point.y, GRID_CM) })
    : dragResult(drag.base, drag.handle, drag.start, event.point)
  if (!result) return
  const next = applyLayout(store.zones, drag.baseDraft, id, result)
  if (!drag.moved && sameDraft(next, drag.baseDraft)) return
  if (!drag.moved) {
    history.push(drag.baseDraft)
    drag.moved = true
  }
  setDraft(next)
}
function undo() {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const previous = history.undo(draft.value)
  if (previous) setDraft(previous)
}
function redo() {
  if (saving.value) return // the draft is being saved: nothing may change under it
  const next = history.redo(draft.value)
  if (next) setDraft(next)
}
function resetEditing() {
  drawing.value = false
  drawDrag = null
  draft.value = new Map()
  history.clear()
  historyTick.value += 1
  if (editing.value) takeBaseline()
}
async function saveLayout() {
  if (unackedForeign.value && (draft.value.size > 0)) {
    openConflict(true)
    return false
  }
  const update = changesFrom(store.zones, draft.value)
  const create = createsFrom(draft.value, newSiteId.value)
  const deviceUpdates = deviceChanges.value
  if (!update.length && !create.length && !deviceUpdates.length) return true
  if (shapeIssues.value.length) {
    $q.notify({ type: 'negative', message: t('inventory.warehouse3d.editor.shapeProblems') })
    selectZone(shapeIssues.value[0])
    side.value = 'layout'
    return false
  }
  if (problemsByZone.value.size) {
    $q.notify({ type: 'negative', message: t('inventory.warehouse3d.editor.codeProblems') })
    const first = [...problemsByZone.value.keys()][0]
    selectZone(first)
    side.value = 'layout'
    return false
  }
  saving.value = true
  try {
    if (create.length) {
      const result = await store.saveZoneLayoutBatch({ create, update })
      const made = new Map((result?.created || []).map(item => [item.temp_id, item.id]))
      // The floor that is shown can be one of the new ones.
      const shownFloor = made.get(Number(levelChoice.value))
      if (shownFloor != null) levelChoice.value = String(shownFloor)
      if (isNew(selectedZoneId.value)) selectZone(made.get(selectedZoneId.value) ?? null)
    } else if (update.length) {
      await store.bulkUpdateZoneLayout(update)
    }
    // The locations are saved: from here the draft holds only the device edits, so a device that
    // fails does not make a retry create the same locations again (and the snapshot taken when
    // editing began is renewed, so what was just saved is not mistaken for someone else's change).
    if (create.length || update.length) {
      draft.value = new Map([...draft.value].filter(([key]) => isDeviceKey(key)))
      history.clear()
      historyTick.value += 1
      takeBaseline()
    }
    // Devices after the locations they stand in.
    for (const { id, payload } of deviceUpdates) {
      const pile = isPileId(id) && piles.value.find(item => item.id === id)
      if (pile) await store.placeBulkStock(pile.product_id, pile.zone_id, payload)
      else if (!isPileId(id)) await store.updateDevice(id, payload) // a pile that is gone meanwhile has no place to save
    }
    resetEditing()
    $q.notify({ type: 'positive', message: t('inventory.warehouse3d.editor.saved') })
    return true
  } catch (error) {
    const data = error?.response?.data
    const taken = data?.detail?.conflicts || data?.conflicts
    const message = taken?.length
      ? t('inventory.warehouse3d.editor.codesTaken', { codes: taken.join(', ') })
      : (typeof data?.detail === 'string' ? data.detail : t('inventory.warehouse3d.editor.saveFailed'))
    $q.notify({ type: 'negative', message })
    return false
  } finally {
    saving.value = false
  }
}
function discardLayout() { resetEditing() }
function stopEditing() {
  editing.value = false
  resetEditing()
  if (side.value === 'layout') side.value = 'devices'
}
function toggleEdit() {
  if (!editing.value) {
    takeBaseline()
    editing.value = true
    side.value = 'layout'
  } else if (changeCount.value) {
    leaveOpen.value = true
  } else {
    stopEditing()
  }
}
async function leaveWith(save) {
  if (save && !(await saveLayout())) return
  leaveOpen.value = false
  stopEditing()
}
// Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z (or Y) while editing, unless typing in a field.
function onKey(event) {
  if (saving.value) return
  if (editing.value && drawing.value && !['INPUT', 'TEXTAREA'].includes(event.target?.tagName)) {
    if (event.key === 'Escape') { stopDraw(); return }
    if (drawKind.value === 'poly' && event.key === 'Enter') { event.preventDefault(); finishSketch(); return }
    if (drawKind.value === 'poly' && event.key === 'Backspace') {
      event.preventDefault()
      sketch.value = { points: sketch.value.points.slice(0, -1), hover: null }
      return
    }
  }
  if (editing.value && !drawing.value && side.value === 'layout' && (event.key === 'Delete' || event.key === 'Backspace') && vertexPicked.value && !['INPUT', 'TEXTAREA'].includes(event.target?.tagName)) {
    event.preventDefault()
    onShape('corner')
    return
  }
  if (!editing.value || !(event.ctrlKey || event.metaKey)) return
  if (['INPUT', 'TEXTAREA'].includes(event.target?.tagName) || event.target?.isContentEditable) return
  const key = String(event.key).toLowerCase()
  if (key === 'z') {
    event.preventDefault()
    if (event.shiftKey) redo()
    else undo()
  } else if (key === 'y') {
    event.preventDefault()
    redo()
  } else if (key === 'd' && selectedZoneId.value != null) {
    event.preventDefault()
    onDuplicate({ count: 1 })
  }
}
watch(editing, (on) => {
  if (on) window.addEventListener('keydown', onKey)
  else window.removeEventListener('keydown', onKey)
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))

// The same scene the view builds, for the data check (cheap: it is memoised by the inputs).
const sceneOf = zones => buildWarehouseScene({
  zones, devices: viewDevices.value, products: store.products, stockLevels: viewStock.value,
  siteId: activeSiteId.value, defaultSiteId: sitesStore.defaultSite?.id ?? null,
})

const scene = computed(() => sceneOf(shownZones.value))
// The data check is about the whole site, also when one address or warehouse is shown.
const siteScene = computed(() => (activeRootId.value == null && areas.value.length < 2 ? scene.value : sceneOf(viewZones.value)))
const coverage = computed(() => dimensionCoverage(store.devices, store.products, store.stockLevels))
// Uploaded 3D models the view could not load, by the products that are drawn with them.
const failedModels = ref([])
const findings = computed(() => {
  if (!failedModels.value.length) return siteScene.value.findings
  const failed = new Set(failedModels.value)
  const categoriesById = new Map(store.categories.map(category => [category.id, category]))
  const drawnProducts = new Set(scene.value.items.map(item => item.productId))
  const broken = store.products
    .filter(product => drawnProducts.has(product.id) && failed.has(modelToDraw(product, modelsStore.index, categoriesById)?.fileId))
    .map(product => ({ code: 'model_not_loaded', severity: 'warning', productId: product.id, name: product.name }))
  return [...siteScene.value.findings, ...broken]
})
const warningCount = computed(() => findings.value.filter(f => f.severity === 'warning').length)

const zoneOptions = computed(() => siteZones.value
  .map(z => ({ label: zonePath(viewZones.value, z.id).map(p => p.name).join(' / '), value: z.id })))
// The selection can come from a click in the view, so it must be an option even at another site.
const zoneSelectOptions = computed(() => {
  const id = selectedZoneId.value
  if (id == null || zoneOptions.value.some(o => o.value === id)) return zoneOptions.value
  return [{ label: zonePath(viewZones.value, id).map(p => p.name).join(' / '), value: id }, ...zoneOptions.value]
})
// The distances from what is being placed to what is nearby (shown in the view as lines).
const measures = computed(() => {
  if (!showMeasures.value) return []
  const boxes = scene.value.boxes
  let rect = null
  let obstacles = []
  let container = null
  let z = 0
  let height = 0
  if (editing.value && !drawing.value && !editDeviceItem.value && selectedZoneId.value != null) {
    const box = boxes.find(b => b.zoneId === selectedZoneId.value)
    if (!box) return []
    const parent = boxes.find(b => b.zoneId === box.parentId)
    rect = box.footprint
    z = box.z
    height = box.h
    obstacles = boxes.filter(b => b.parentId === box.parentId && b.zoneId !== box.zoneId && b.kind !== 'board' && (b.kind === 'storey') === (box.kind === 'storey')).map(b => ({ ...b.footprint, label: b.label }))
    container = parent ? (parent.shape ? { shape: parent.shape, x: parent.x, y: parent.y, w: parent.w, d: parent.d, rotation: parent.rotation } : { rect: parent.footprint }) : null
  } else if (placing.value.length === 1) {
    const [device] = placing.value
    const item = scene.value.items.find(i => (selectedPile.value ? i.stock && i.stockKeys[0] === device.id : i.deviceIds[0] === device.id))
    const box = item && boxes.find(b => b.zoneId === item.zoneId)
    if (!item || !box) return []
    rect = { x0: item.x, y0: item.y, x1: item.x + item.w, y1: item.y + item.d }
    z = item.z
    height = item.h
    obstacles = scene.value.items.filter(i => i.zoneId === item.zoneId && i.id !== item.id && i.kind !== 'fill')
      .map(i => ({ x0: i.x, y0: i.y, x1: i.x + i.w, y1: i.y + i.d, label: '' }))
    container = box.shape ? { shape: box.shape, x: box.x, y: box.y, w: box.w, d: box.d, rotation: box.rotation } : { rect: box.footprint }
  }
  if (!rect) return []
  const level = z + Math.min(Math.max(height, 4) / 2, 60)
  return measureRect(rect, obstacles, container).map(m => ({
    ...m, label: `${m.gap} cm`, from: { ...m.from, z: level }, to: { ...m.to, z: level },
  }))
})

const highlightIds = computed(() => (selectedZoneId.value == null ? [] : [selectedZoneId.value]))
const path = computed(() => (selectedZoneId.value == null ? [] : zonePath(viewZones.value, selectedZoneId.value)))
const children = computed(() => (selectedZoneId.value == null ? [] : siteZones.value.filter(z => z.parent_id === selectedZoneId.value).slice(0, 12).map(z => ({ id: z.id, name: z.name || z.code }))))
// One selection for everything: the rows ticked or clicked in the list and what was picked in the
// view. The highlight, Move to… and the position editor all act on it.
const selectedDevices = computed(() => {
  const byId = new Map(viewDevices.value.map(d => [d.id, d]))
  return selectedDeviceIds.value.map(id => byId.get(id)).filter(Boolean)
})
// Where each device is drawn now, as cm from the middle of its location, and which ones are part of
// a bin's fill (no position there): the position editor starts from these.
const drawn = computed(() => {
  const boxById = new Map(scene.value.boxes.map(box => [box.zoneId, box]))
  const map = new Map()
  for (const item of scene.value.items) {
    const box = boxById.get(item.zoneId)
    if (!box || item.kind === 'fill') continue
    const spot = {
      x: Math.round(item.x + item.w / 2 - (box.footprint.x0 + box.footprint.x1) / 2),
      y: Math.round(item.y + item.d / 2 - (box.footprint.y0 + box.footprint.y1) / 2),
    }
    for (const id of [...item.deviceIds, ...(item.stockKeys || [])]) map.set(id, spot)
  }
  return map
})
const binDeviceIds = computed(() => new Set(scene.value.items.filter(item => item.kind === 'fill').flatMap(item => item.deviceIds)))
// The case a device stands in; none when that case isn't there itself.
const devicesById = computed(() => new Map(store.devices.map(d => [d.id, d])))
const caseOf = device => carrierOf(device, devicesById.value)
const allInBins = computed(() => {
  if (selectedPile.value) return scene.value.items.some(item => item.kind === 'fill' && item.stockKeys.includes(selectedPile.value.id))
  const loose = selectedDevices.value.filter(d => !caseOf(d))
  return loose.length > 0 && loose.every(d => binDeviceIds.value.has(d.id))
})
// Opening a case shows what is in it; so does selecting a device that is packed in one.
const openCaseIds = computed(() => {
  if (selectedDevices.value.length !== 1) return []
  const [device] = selectedDevices.value
  if (caseOf(device)) return [caseOf(device).id]
  return store.products.find(p => p.id === device.product_id)?.product_type === 'case' ? [device.id] : []
})
const rows = computed(() => devicesIn(store.zones, store.devices, store.products, selectedZoneId.value))
const stockRows = computed(() => stockRowsIn(store.zones, store.stockLevels, store.products, selectedZoneId.value))
useStockLevels()

function selectZone(id) {
  vertexPicked.value = null
  selectedZoneId.value = id ?? null
  clearSelection()
  // A location on another map, or in another warehouse than the one shown: go there.
  if (id != null && !shownZones.value.some(z => z.id === id)) {
    const root = rootOf(id)
    if (activeRootId.value != null) rootId.value = root
    areaRootId.value = root
  }
  if (id != null) showFloorOf(id)
}
// On another floor than the one shown: go there.
function showFloorOf(id) {
  if (level.value && !levelParts(shownZones.value, level.value).own.has(id)) levelChoice.value = levelChoiceOf(viewZones.value, id)
}

const groups = computed(() => groupByZone(store.zones, rows.value, selectedZoneId.value))
// Group headers only when the list spans more than one location (a whole warehouse or a rack).
const showGroups = computed(() => groups.value.length > 1)
const zoneNameOf = row => (row.zoneId === selectedZoneId.value ? '' : relativeZoneName(store.zones, row.zoneId, selectedZoneId.value))

// Piles of units counted by quantity have a selection of their own: they can't be moved or placed like devices.
const selectedStockKeys = ref([])
// One pile can be placed and moved to another location.
const selectedPile = computed(() => (!selectedDeviceIds.value.length && selectedStockKeys.value.length === 1
  ? viewStock.value.find(pile => pile.id === selectedStockKeys.value[0]) || null : null))
const placing = computed(() => (selectedPile.value ? [selectedPile.value] : selectedDevices.value))
const stockMoveOpen = ref(false)
const stockToMove = computed(() => (auth.canScan && !editing.value && selectedPile.value ? stockRows.value.find(row => row.key === selectedPile.value.id) || null : null))
function selectStock(row) {
  const already = selectedStockKeys.value.includes(row.key)
  clearSelection()
  if (already) return
  selectedStockKeys.value = [row.key]
  showFloorOf(row.zoneId)
}
function clearSelection() {
  selectedDeviceIds.value = []
  selectedStockKeys.value = []
  anchorId.value = null
}
function toggleChecked(id) {
  selectedStockKeys.value = []
  anchorId.value = id
  selectedDeviceIds.value = selectedDeviceIds.value.includes(id) ? selectedDeviceIds.value.filter(x => x !== id) : [...selectedDeviceIds.value, id]
}
// A device in a case follows its case, so only the loose ones are ticked by a group.
const movable = group => group.rows.filter(row => !row.inCaseId).map(row => row.id)
function groupState(group) {
  const ids = movable(group)
  const n = ids.filter(id => selectedDeviceIds.value.includes(id)).length
  return n === 0 ? false : (n === ids.length ? true : null)
}
function toggleGroup(group) {
  const ids = movable(group)
  const all = ids.every(id => selectedDeviceIds.value.includes(id))
  const rest = selectedDeviceIds.value.filter(id => !ids.includes(id))
  selectedDeviceIds.value = all ? rest : [...rest, ...ids]
}

// Where the ticked devices can go: any location of the site being shown.
const moveOptions = computed(() => zoneOptions.value)
function openMove() {
  moveTarget.value = null
  moveOpen.value = true
}
// Devices packed in a case move with the case, so they are left out of a move.
const selectedLoose = computed(() => selectedDevices.value.filter(d => !caseOf(d)))
async function confirmMove() {
  const ids = selectedLoose.value.map(d => d.id)
  if (moveTarget.value == null || !ids.length) return
  moving.value = true
  try {
    await store.bulkUpdateDevices(ids, { location_zone_id: moveTarget.value })
    $q.notify({ type: 'positive', message: t('inventory.warehouse3d.moved', { count: ids.length }, ids.length) })
    clearSelection()
    moveOpen.value = false
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
  } finally {
    moving.value = false
  }
}

// Click selects just that device (click it again to clear). Ctrl/Cmd-click adds or removes one;
// Shift-click selects everything between the last clicked device and this one, in the order shown.
const anchorId = ref(null)
function selectDevice(row, event) {
  if (event?.shiftKey && row.inCaseId) return // a device in a case follows its case; it is not part of a range
  if (event?.shiftKey && anchorId.value != null) {
    const order = groups.value.flatMap(group => group.rows).filter(item => !item.inCaseId)
    const from = order.findIndex(item => item.id === anchorId.value)
    const to = order.findIndex(item => item.id === row.id)
    if (from >= 0 && to >= 0) {
      selectedStockKeys.value = []
      selectedDeviceIds.value = order.slice(Math.min(from, to), Math.max(from, to) + 1).map(item => item.id)
      return
    }
  }
  anchorId.value = row.id
  if (event && (event.ctrlKey || event.metaKey || event.shiftKey)) {
    toggleChecked(row.id)
    return
  }
  const already = selectedDeviceIds.value.length === 1 && selectedDeviceIds.value[0] === row.id
  selectedStockKeys.value = []
  selectedDeviceIds.value = already ? [] : [row.id]
  if (!already) showFloorOf(row.zoneId)
}

// A click in the 3D view: a location selects it, a device or group selects those devices.
function onPick(picked) {
  if (!picked) {
    selectZone(null)
    return
  }
  // A part with no location of its own keeps the current one instead of clearing it.
  if (picked.zoneId != null && picked.zoneId !== selectedZoneId.value) selectZone(picked.zoneId)
  // A case comes with what is packed in it; select the case itself, which carries them.
  const ids = picked.deviceIds || []
  const loose = ids.filter(id => devicesById.value.has(id) && !caseOf(devicesById.value.get(id)))
  selectedDeviceIds.value = loose.length ? loose : ids
  anchorId.value = selectedDeviceIds.value[0] ?? null
  // Units counted by quantity have no devices, but are in the same list.
  selectedStockKeys.value = scene.value.items.find(item => item.id === picked.itemId)?.stockKeys || []
  if ((picked.deviceIds || []).length || picked.itemId) side.value = 'devices'
}

// Every mode that takes clicks on the floor (draw, outline, scale, move image, place an opening), ended
// in one go, so starting one never leaves another half on.
function stopModes() {
  drawing.value = false
  sketch.value = { points: [], hover: null }
  placingKind.value = null
  scalePoints.value = []
  scaleOpen.value = false
  movingPlan.value = false
  planDragFrom = null
  planPreview.value = null
}
// Leaving the Layout tab ends them too (the next click would otherwise be swallowed), and lets go of a picked corner.
watch(side, (now) => {
  if (now !== 'layout') { stopModes(); vertexPicked.value = null }
})
watch(selectedZoneId, () => { vertexPicked.value = null })
let revertingSite = false
watch(siteId, (next, previous) => {
  if (revertingSite) { revertingSite = false; return }
  // New rooms take the site they are saved under, so the site cannot change under a draft.
  if (editing.value && changeCount.value) {
    revertingSite = true
    siteId.value = previous
    $q.notify({ type: 'warning', message: t('inventory.warehouse3d.editor.siteSwitchBlocked') })
    return
  }
  stopDraw()
})
watch(activeSiteId, () => selectZone(null))
</script>

<style scoped>
/* The view and the list beside it share one height, taken from the window rather than a fixed
   number, so a tall screen is not left half empty and the list scrolls only when it must. */
.warehouse-3d-tab { --tab-height: clamp(360px, calc(100vh - 300px), 900px); }
.warehouse-3d-tab__view { height: var(--tab-height); position: relative; overflow: hidden; }
.warehouse-3d-tab__panel { height: var(--tab-height); display: flex; flex-direction: column; min-height: 0; }
.warehouse-3d-tab__side { user-select: none; flex: 1 1 auto; min-height: 0; overflow: auto; scrollbar-width: thin; scrollbar-color: rgba(128, 128, 128, 0.6) transparent; }
.warehouse-3d-tab__editor { flex: 0 0 auto; }
@media (max-width: 1023px) {
  /* Stacked under the view on a phone or tablet: as tall as its content, up to a screen. */
  .warehouse-3d-tab__panel { height: auto; max-height: 70vh; }
}
.warehouse-3d-tab__bar { background: rgba(25, 118, 210, 0.16); }
.warehouse-3d-tab__group { background: rgba(128, 128, 128, 0.16); }
.warehouse-3d-tab__active { background: rgba(255, 179, 0, 0.28); color: inherit; }
</style>

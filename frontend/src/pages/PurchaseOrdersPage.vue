<template>
  <q-page class="q-pa-md">
    <div class="row items-center q-mb-md">
      <div class="text-h6 q-mr-auto row items-center q-gutter-sm">
        {{ t('purchasing.title') }}
        <template v-if="selectedPo?.id">
          <AutoSaveStatus :session-key="poAutoForm.key.value" />
          <UndoRedoBar :session-key="poAutoForm.key.value" @undo="requestPoUndo" @redo="requestPoRedo" @history="poHistoryOpen = true" />
        </template>
      </div>
      <q-btn
        v-if="authStore.canEdit"
        color="primary"
        icon="add"
        :label="t('purchasing.createCombined')"
        class="q-mr-sm"
        @click="openCombined"
      />
      <q-btn
        v-if="authStore.canEdit"
        color="primary"
        icon="post_add"
        :label="t('purchasing.newPo')"
        data-tour="po-new"
        @click="openNewPo"
      />
    </div>

    <q-table
      :rows="orders"
      :columns="columns"
      row-key="id"
      data-tour="po-list"
      :loading="loading"
      :no-data-label="t('purchasing.noPos')"
      :rows-per-page-options="[25, 50, 100, 0]"
    >
      <template #body-cell-status="props">
        <q-td :props="props">
          <q-chip :color="statusColor(props.value)" text-color="white" size="sm" dense>
            {{ statusLabel(props.value) }}
          </q-chip>
        </q-td>
      </template>
      <template #body-cell-actions="props">
        <q-td :props="props">
          <q-btn flat dense icon="visibility" :label="t('purchasing.open')" @click="openDetail(props.row)" />
          <q-btn v-if="authStore.canScan" flat dense icon="local_shipping" color="primary" :label="t('purchasing.receive')" @click="goReceive(props.row.id)" />
          <q-btn v-if="authStore.canSeeFinances" flat dense icon="picture_as_pdf" :label="t('purchasing.downloadPdf')" @click="downloadPdf(props.row)" />
          <q-btn v-if="authStore.canEdit" flat dense icon="delete" color="negative" :label="t('purchasing.delete')" data-tour="po-delete" @click="confirmDelete(props.row)" />
        </q-td>
      </template>
    </q-table>

    <!-- Job picker for combined PO -->
    <q-dialog v-model="combinedOpen" style="width: 600px; max-width: 95vw">
      <q-card style="width: 600px; max-width: 95vw">
        <q-card-section class="row items-center">
          <div class="text-h6 q-mr-auto">{{ t('purchasing.createCombined') }}</div>
          <q-btn flat round icon="close" @click="combinedOpen = false" />
        </q-card-section>
        <q-card-section>
          <q-select
            v-model="combinedJobIds"
            :options="jobOptions"
            multiple
            use-chips
            emit-value
            map-options
            outlined
            :label="t('purchasing.jobs')"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('app.actions.cancel')" @click="combinedOpen = false" />
          <q-btn
            color="primary"
            :label="t('app.actions.continue')"
            :disable="!combinedJobIds.length"
            @click="startBuilder"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Reusable builder dialog -->
    <PurchaseOrderBuilderDialog
      v-model="builderOpen"
      :job-ids="builderJobIds"
      :po-id="builderPoId"
      :allowed-supplier-id="builderSupplier"
      @done="onBuilderDone"
    />

    <!-- PO detail dialog -->
    <q-dialog v-model="detailOpen" persistent style="width: 900px; max-width: 95vw">
      <q-card v-if="selectedPo" style="width: 900px; max-width: 95vw">
        <q-card-section class="row items-center">
          <div class="text-h6 q-mr-auto">
            {{ selectedPo.po_number }}
            <q-chip color="grey-7" text-color="white" size="sm" dense>{{ selectedPo.status }}</q-chip>
          </div>
          <q-btn flat round icon="close" @click="detailOpen = false" />
        </q-card-section>

        <q-card-section>
          <div class="row q-col-gutter-sm q-mb-md">
            <div class="col-4">
              <div class="text-caption">{{ t('purchasing.supplier') }}</div>
              <div>{{ selectedPo.supplier_name || '—' }}</div>
            </div>
            <div v-if="authStore.canSeeFinances" class="col-4">
              <div class="text-caption">{{ t('purchasing.total') }}</div>
              <div>
                {{ selectedPo.grand_total_base != null ? selectedPo.grand_total_base : '—' }}
                {{ selectedPo.report_currency }}
              </div>
              <div v-if="selectedPo.freight_base" class="text-caption">
                {{ t('purchasing.subtotal') }}: {{ selectedPo.total_base }} ·
                {{ t('purchasing.freight') }}: {{ selectedPo.freight_base }}
              </div>
            </div>
            <div class="col-4">
              <div class="text-caption">{{ t('purchasing.changeStatus') }}</div>
              <div class="row items-center">
                <q-select
                  v-model="statusDraft"
                  v-on="poAutoForm.discrete('status')"
                  :options="statusOptions"
                  :readonly="!authStore.canEdit"
                  emit-value
                  map-options
                  dense
                  outlined
                  class="col"
                />
                <q-btn
                  v-if="authStore.canEdit"
                  flat
                  dense
                  icon="save"
                  color="primary"
                  class="q-ml-xs"
                  data-tour="po-save-status"
                  :loading="statusSaving"
                  @click="saveStatus"
                >
                  <q-tooltip>{{ t('purchasing.saveStatus') }}</q-tooltip>
                </q-btn>
              </div>
            </div>
          </div>

          <q-table
            :rows="selectedPo.lines"
            :columns="lineColumns"
            row-key="id"
            hide-bottom
            dense
          >
            <template #body-cell-name="props">
              <q-td :props="props">
                {{ props.row.name }}
                <q-chip v-if="props.row.is_restock" color="orange" text-color="white" size="xs" dense>
                  {{ t('purchasing.restock') }}
                </q-chip>
                <q-chip v-if="props.row.is_manual" color="teal" text-color="white" size="xs" dense>
                  {{ t('purchasing.manual') }}
                </q-chip>
              </q-td>
            </template>
            <template #body-cell-received_qty="props">
              <q-td :props="props">
                <CalcInput live integer
                  v-model="props.row.received_qty"
                  dense
                  borderless
                  :outlined="false"
                  :max="props.row.qty"
                  :min="0"
                />
              </q-td>
            </template>
            <template #body-cell-actions="props">
              <q-td :props="props" class="text-right">
                <q-btn
                  v-if="authStore.canEdit"
                  flat
                  dense
                  icon="edit"
                  :label="t('purchasing.editLine')"
                  class="q-mr-xs"
                  @click="openEditLine(props.row)"
                />
              </q-td>
            </template>
          </q-table>
        </q-card-section>

        <q-card-actions align="right">
          <q-btn v-if="authStore.canEdit" flat icon="delete" color="negative" :label="t('purchasing.delete')" @click="confirmDelete(selectedPo)" />
          <q-btn v-if="authStore.canSeeFinances" flat icon="picture_as_pdf" :label="t('purchasing.downloadPdf')" @click="downloadPdf(selectedPo)" />
          <q-btn
            v-if="authStore.canEdit"
            flat
            color="secondary"
            icon="playlist_add"
            :label="t('purchasing.addLine')"
            data-tour="po-add-line"
            @click="addLineToPo"
          />
          <q-btn v-if="authStore.canScan" color="primary" :label="t('purchasing.receive')" @click="goReceive(selectedPo.id)" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <EditPOLineDialog
      v-model="editLineOpen"
      :po-id="selectedPo ? selectedPo.id : 0"
      :line="editLineTarget"
      @saved="onLineSaved"
      @deleted="onLineSaved"
    />

    <HistoryPanel v-model="poHistoryOpen" :session-key="poAutoForm.key.value" @undo="requestPoUndo" @redo="requestPoRedo" />
    <UndoConfirmDialog v-model="poUndoOpen" :entry="pendingPoUndo" direction="undo" @cancel="pendingPoUndo = null" @confirm="confirmPoUndo" />
    <UndoConfirmDialog v-model="poRedoOpen" :entry="pendingPoRedo" direction="redo" @cancel="pendingPoRedo = null" @confirm="confirmPoRedo" />
  </q-page>
</template>

<script setup>
import CalcInput from '../components/CalcInput.vue'
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useRouter } from 'vue-router'
import { api } from '../boot/axios'
import { date as qdate } from 'quasar'
import { usePurchasingStore } from '../stores/purchasing'
import { useAuthStore } from '../stores/auth'
import PurchaseOrderBuilderDialog from '../components/PurchaseOrderBuilderDialog.vue'
import EditPOLineDialog from '../components/EditPOLineDialog.vue'
import { useAutoSaveForm } from '../composables/useAutoSaveForm'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoRedoBar from '../components/UndoRedoBar.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'
import { columnsFor } from '../utils/finance-access'

const { t, locale } = useI18n()
const $q = useQuasar()
const router = useRouter()
const purchasingStore = usePurchasingStore()
// Viewers can browse purchase orders; creating, editing and receiving is editor-only (#953).
const authStore = useAuthStore()

function goReceive(poId) {
  router.push({ path: '/receive', query: { po: String(poId) } })
}

// `orders` is the purchasing store's reactive list so realtime events
// (purchasing.updated) refresh the table without a manual reload.
const orders = purchasingStore.purchaseOrders
const jobs = ref([])
const loading = ref(false)

const combinedOpen = ref(false)
const combinedJobIds = ref([])

const builderOpen = ref(false)
const builderJobIds = ref([])
const builderPoId = ref(null)
const builderSupplier = ref(null)

const detailOpen = ref(false)
const selectedPo = ref(null)
const statusDraft = ref(null)
const statusSaving = ref(false)

const poHistoryOpen = ref(false)
const poUndoOpen = ref(false)
const poRedoOpen = ref(false)
const pendingPoUndo = ref(null)
const pendingPoRedo = ref(null)

const poAutoForm = useAutoSaveForm({
  entityType: 'purchase_order',
  entityId: () => selectedPo.value?.id || 0,
  baseline: () => ({ status: selectedPo.value?.status }),
  sideEffects: () => [],
  save: (patch, meta) => purchasingStore.updatePurchaseOrder(selectedPo.value.id, patch, { meta }),
  accept: (patch) => {
    if (selectedPo.value) selectedPo.value = { ...selectedPo.value, ...patch }
  },
  applyPatch: (patch) => {
    if (selectedPo.value) selectedPo.value = { ...selectedPo.value, ...patch }
    statusDraft.value = patch.status
  },
})

function requestPoUndo(entry) {
  if (!entry) return
  pendingPoUndo.value = entry
  poUndoOpen.value = true
}

function requestPoRedo(entry) {
  if (!entry) return
  pendingPoRedo.value = entry
  poRedoOpen.value = true
}

async function confirmPoUndo() {
  const entry = pendingPoUndo.value
  poUndoOpen.value = false
  pendingPoUndo.value = null
  if (!entry) return
  const result = await poAutoForm.undo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.error })
}

async function confirmPoRedo() {
  const entry = pendingPoRedo.value
  poRedoOpen.value = false
  pendingPoRedo.value = null
  if (!entry) return
  const result = await poAutoForm.redo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.error })
}

const editLineOpen = ref(false)
const editLineTarget = ref(null)

function openEditLine(row) {
  editLineTarget.value = row
  editLineOpen.value = true
}

async function onLineSaved() {
  if (selectedPo.value) {
    await reloadPo(selectedPo.value.id)
  }
}

function asList(resp) {
  if (Array.isArray(resp)) return resp
  if (resp && Array.isArray(resp.items)) return resp.items
  if (resp && resp.data && Array.isArray(resp.data)) return resp.data
  return []
}

const jobOptions = computed(() =>
  jobs.value.map((j) => ({ label: `${j.job_code || j.code || j.id}`, value: j.id }))
)

const columns = computed(() => columnsFor([
  { name: 'po_number', label: t('purchasing.poNumber'), field: 'po_number', align: 'left' },
  { name: 'supplier_name', label: t('purchasing.supplier'), field: 'supplier_name', align: 'left' },
  { name: 'status', label: t('purchasing.status'), field: 'status', align: 'left' },
  {
    name: 'grand_total_base',
    label: t('purchasing.total'),
    field: (row) =>
      row.grand_total_base != null ? `${row.grand_total_base} ${row.report_currency}` : '—',
    align: 'right',
  },
  {
    name: 'created_at',
    label: t('purchasing.created'),
    field: 'created_at',
    align: 'left',
    format: (v) => (v ? qdate.formatDate(v, 'YYYY-MM-DD HH:mm') : '—'),
  },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
], authStore.canSeeFinances))

const lineColumns = computed(() => columnsFor([
  { name: 'name', label: t('purchasing.item'), field: 'name', align: 'left' },
  { name: 'sku', label: t('purchasing.sku'), field: 'sku', align: 'left' },
  { name: 'qty', label: t('purchasing.qty'), field: 'qty', align: 'left' },
  { name: 'received_qty', label: t('purchasing.receivedQty'), field: 'received_qty', align: 'left' },
  { name: 'unit_cost', label: t('purchasing.unitCost'), field: 'unit_cost', align: 'right' },
  { name: 'line_total', label: t('purchasing.lineTotal'), field: 'line_total', align: 'right' },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
], authStore.canSeeFinances))

function statusColor(status) {
  switch (status) {
    case 'received':
      return 'positive'
    case 'partial':
      return 'warning'
    case 'sent':
    case 'ordered':
      return 'info'
    case 'cancelled':
      return 'red-10'
    default:
      return 'grey-7'
  }
}

const statusKey = {
  draft: 'purchasing.statusDraft',
  sent: 'purchasing.statusSent',
  approved: 'purchasing.statusApproved',
  ordered: 'purchasing.statusOrdered',
  partial: 'purchasing.statusPartial',
  received: 'purchasing.statusReceived',
  cancelled: 'purchasing.statusCancelled',
}

const statusOptions = computed(() =>
  Object.entries(statusKey).map(([value, key]) => ({ label: t(key), value }))
)

function statusLabel(status) {
  return t(statusKey[status] || 'purchasing.statusDraft')
}

async function loadOrders() {
  loading.value = true
  try {
    await purchasingStore.fetchPurchaseOrders()
  } finally {
    loading.value = false
  }
}

async function loadJobs() {
  try {
    const { data } = await api.get('/api/v1/jobs')
    jobs.value = asList(data)
  } catch {
    jobs.value = []
  }
}

function openCombined() {
  combinedJobIds.value = []
  combinedOpen.value = true
}

function startBuilder() {
  combinedOpen.value = false
  builderPoId.value = null
  builderSupplier.value = null
  builderJobIds.value = [...combinedJobIds.value]
  builderOpen.value = true
}

function openNewPo() {
  builderPoId.value = null
  builderSupplier.value = null
  builderJobIds.value = []
  builderOpen.value = true
}

function onBuilderDone() {
  loadOrders()
  if (selectedPo.value) reloadPo(selectedPo.value.id)
}

function addLineToPo() {
  if (!selectedPo.value) return
  builderPoId.value = selectedPo.value.id
  builderSupplier.value = selectedPo.value.supplier_company_id
  builderJobIds.value = []
  builderOpen.value = true
}

function openDetail(po) {
  selectedPo.value = JSON.parse(JSON.stringify(po))
  statusDraft.value = po.status
  detailOpen.value = true
}

async function reloadPo(id) {
  try {
    const data = await purchasingStore.fetchPurchaseOrder(id)
    selectedPo.value = data
    statusDraft.value = data.status
  } catch {
    /* ignore */
  }
}

async function saveStatus() {
  if (!selectedPo.value || statusDraft.value === selectedPo.value.status) return
  await poAutoForm.flush('manual-save')
  statusSaving.value = true
  try {
    const data = await purchasingStore.updatePurchaseOrder(selectedPo.value.id, {
      status: statusDraft.value,
    })
    selectedPo.value = data
    const idx = orders.value.findIndex((o) => o.id === data.id)
    if (idx !== -1) orders.value[idx] = data
    $q.notify({ type: 'positive', message: t('purchasing.saveStatus') })
  } catch (e) {
    $q.notify({ type: 'negative', message: e.response?.data?.detail || 'Error' })
  } finally {
    statusSaving.value = false
  }
}

function confirmDelete(po) {
  $q.dialog({
    title: t('purchasing.delete'),
    message: t('purchasing.deleteConfirm'),
    cancel: true,
    persistent: true,
  }).onOk(async () => {
    try {
      await purchasingStore.deletePurchaseOrder(po.id)
      if (selectedPo.value && selectedPo.value.id === po.id) detailOpen.value = false
      $q.notify({ type: 'positive', message: t('purchasing.delete') })
    } catch (e) {
      $q.notify({ type: 'negative', message: e.response?.data?.detail || 'Error' })
    }
  })
}

async function downloadPdf(po) {
  try {
    const resp = await purchasingStore.fetchPurchaseOrderPdf(
      po.id,
      String(locale.value || 'en').split(/[-_]/)[0]
    )
    const url = URL.createObjectURL(resp.data)
    window.open(url, '_blank')
    setTimeout(() => URL.revokeObjectURL(url), 60000)
  } catch {
    $q.notify({ type: 'negative', message: 'PDF error' })
  }
}

onMounted(() => {
  loadOrders()
  loadJobs()
})
</script>

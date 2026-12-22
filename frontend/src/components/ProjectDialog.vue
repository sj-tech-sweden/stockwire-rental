<template>
  <q-dialog v-model="dialogOpen" persistent :maximized="isPhone">
    <q-card :style="isPhone ? 'width: 100vw; max-width: 100vw; height: 100vh' : 'min-width: 520px; max-width: 95vw'" class="ec-card">
      <q-card-section class="row items-center q-gutter-sm">
        <div class="text-h6">{{ project ? t('projects.editProject') : t('projects.newProject') }}</div>
        <q-space />
        <template v-if="project">
          <AutoSaveStatus :session-key="autoForm.key.value" />
          <UndoRedoBar :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" @history="autoHistoryOpen = true" />
        </template>
      </q-card-section>

      <q-card-section class="q-pt-none">
        <q-form ref="formRef" @submit.prevent="saveProject">
          <q-input
            v-model="form.name"
            v-on="autoForm.typed('name')"
            :label="t('projects.name')"
            outlined
            dense
            :rules="[v => !!v || t('login.required')]"
          />

          <q-input
            v-model="form.description"
            v-on="autoForm.textarea('description')"
            :label="t('projects.description')"
            type="textarea"
            autogrow
            outlined
            dense
            class="q-mt-sm"
          />

          <q-select
            v-model="form.company_id"
            v-on="autoForm.discrete('company_id')"
            :options="companyOptions"
            :label="t('projects.customer')"
            outlined
            dense
            clearable
            use-input
            fill-input
            input-debounce="0"
            emit-value
            map-options
            class="q-mt-sm"
            @filter="filterCompanyOptions"
          />

          <CompanyCreateInline class="q-mt-sm" @created="onCompanyCreated" />

          <q-select
            v-model="form.venue_id"
            v-on="autoForm.discrete('venue_id')"
            :options="venueOptions"
            :label="t('projects.venue')"
            outlined
            dense
            clearable
            use-input
            fill-input
            input-debounce="0"
            emit-value
            map-options
            class="q-mt-sm"
            @filter="filterVenueOptions"
          />

          <VenueCreateInline class="q-mt-sm" @created="onVenueCreated" />

          <div class="row q-col-gutter-sm q-mt-sm">
            <div class="col-12 col-md-6">
              <q-input v-model="form.start_date" v-on="autoForm.typed('start_date')" :label="t('projects.startDate')" type="date" outlined dense />
            </div>
            <div class="col-12 col-md-6">
              <q-input v-model="form.end_date" v-on="autoForm.typed('end_date')" :label="t('projects.endDate')" type="date" outlined dense :error="datesReversed(form.start_date, form.end_date)" :error-message="t('inputErrors.datesReversed')" hide-bottom-space />
            </div>
          </div>

          <q-input
            v-model="form.notes"
            v-on="autoForm.textarea('notes')"
            :label="t('projects.notes')"
            type="textarea"
            autogrow
            outlined
            dense
            class="q-mt-sm"
          />

          <q-select
            v-model="form.status"
            v-on="autoForm.discrete('status')"
            :options="statusOptions"
            :label="t('projects.status')"
            outlined
            dense
            emit-value
            map-options
            class="q-mt-sm"
          />

          <q-toggle
            v-if="showAutoSyncToggle"
            v-model="form.productionplanner_auto_sync"
            v-on="autoForm.discrete('productionplanner_auto_sync')"
            :label="t('projects.productionPlannerAutoSync')"
            class="q-mt-sm"
          />
          <div v-if="showAutoSyncToggle" class="text-caption text-grey-7">
            {{ t('projects.productionPlannerAutoSyncHint') }}
          </div>

          <div class="row justify-end q-mt-md q-gutter-sm">
            <q-btn flat :label="t('app.actions.cancel')" v-close-popup />
            <q-btn color="primary" type="submit" :label="t('projects.create')" :loading="saving" unelevated />
          </div>
        </q-form>
      </q-card-section>

      <template v-if="project">
        <HistoryPanel v-model="autoHistoryOpen" :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" />
        <UndoConfirmDialog v-model="undoDialogOpen" :entry="pendingUndoEntry" direction="undo" @cancel="pendingUndoEntry = null" @confirm="confirmUndo" />
        <UndoConfirmDialog v-model="redoDialogOpen" :entry="pendingRedoEntry" direction="redo" @cancel="pendingRedoEntry = null" @confirm="confirmRedo" />
      </template>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'

import { useCompaniesStore } from '../stores/companies'
import { useVenuesStore } from '../stores/venues'
import { useProjectsStore } from '../stores/projects'
import { useSettingsStore } from '../stores/settings'
import CompanyCreateInline from './CompanyCreateInline.vue'
import VenueCreateInline from './VenueCreateInline.vue'
import { useAutoSaveForm } from '../composables/useAutoSaveForm'
import { changeSummary } from '../services/autosave/meta'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoRedoBar from '../components/UndoRedoBar.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'
import { datesReversed } from '../utils/api-errors'

const props = defineProps({
  modelValue: Boolean,
  project: { type: Object, default: null },
})

const emit = defineEmits(['update:modelValue', 'saved'])

const $q = useQuasar()
const { t } = useI18n()
const companiesStore = useCompaniesStore()
const venuesStore = useVenuesStore()
const projectsStore = useProjectsStore()
const settingsStore = useSettingsStore()

const productionplannerEnabled = computed(() => settingsStore.integrations?.productionplanner?.enabled === true)
// Keep showing the switch while it is on, even if the integration is switched off, so an
// opted-in project can still be reviewed and turned off.
const showAutoSyncToggle = computed(() => productionplannerEnabled.value || form.value.productionplanner_auto_sync === true)

const isPhone = computed(() => $q.screen.width < 600)
const dialogOpen = computed({ get: () => props.modelValue, set: v => emit('update:modelValue', v) })

const formRef = ref(null)
const saving = ref(false)

const form = ref(emptyForm())

const autoBaseline = ref({})
const autoHistoryOpen = ref(false)
const undoDialogOpen = ref(false)
const redoDialogOpen = ref(false)
const pendingUndoEntry = ref(null)
const pendingRedoEntry = ref(null)

const autoForm = useAutoSaveForm({
  entityType: 'project',
  entityId: () => props.project?.id || 0,
  baseline: () => autoBaseline.value,
  summary: (patch) => changeSummary(t, patch),
  sideEffects: () => [],
  // Wait with dates that are the wrong way round; the end date shows why.
  canSave: () => !datesPending() || !datesReversed(form.value.start_date, form.value.end_date),
  save: (patch, meta) => {
    if (!props.project?.id) return Promise.resolve(null)
    return projectsStore.updateProject(props.project.id, patch, { meta })
  },
  accept: (patch) => {
    autoBaseline.value = { ...autoBaseline.value, ...patch }
    form.value = { ...form.value, ...patch }
  },
  applyPatch: (patch) => { form.value = { ...form.value, ...patch } },
})

function datesPending() {
  const pending = autoForm.session.value?.pending || {}
  return 'start_date' in pending || 'end_date' in pending
}

function requestUndo(entry) {
  if (!entry) return
  pendingUndoEntry.value = entry
  undoDialogOpen.value = true
}

function requestRedo(entry) {
  if (!entry) return
  pendingRedoEntry.value = entry
  redoDialogOpen.value = true
}

async function confirmUndo() {
  const entry = pendingUndoEntry.value
  undoDialogOpen.value = false
  pendingUndoEntry.value = null
  if (!entry) return
  const result = await autoForm.undo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.conflict ? t('autosave.conflict') : result.error })
}

async function confirmRedo() {
  const entry = pendingRedoEntry.value
  redoDialogOpen.value = false
  pendingRedoEntry.value = null
  if (!entry) return
  const result = await autoForm.redo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.conflict ? t('autosave.conflict') : result.error })
}

function emptyForm() {
  return {
    name: '',
    description: null,
    company_id: null,
    venue_id: null,
    start_date: null,
    end_date: null,
    notes: null,
    status: 'active',
    productionplanner_auto_sync: false,
  }
}

const statusOptions = [
  { label: t('projects.statusActive'), value: 'active' },
  { label: t('projects.statusCompleted'), value: 'completed' },
  { label: t('projects.statusCancelled'), value: 'cancelled' },
]

const companyOptions = computed(() => {
  return companiesStore.companies.map(c => ({ label: c.name, value: c.id }))
})

const venueOptions = computed(() => {
  return venuesStore.venues.map(v => ({ label: v.name, value: v.id }))
})

let customerFilterTimer = null
let venueFilterTimer = null

function filterCompanyOptions(input, update) {
  clearTimeout(customerFilterTimer)
  customerFilterTimer = setTimeout(() => {
    update()
  }, 150)
}

function filterVenueOptions(input, update) {
  clearTimeout(venueFilterTimer)
  venueFilterTimer = setTimeout(() => {
    update()
  }, 150)
}

function onCompanyCreated(company) {
  form.value.company_id = company.id
}

function onVenueCreated(venue) {
  form.value.venue_id = venue.id
}

watch(() => props.modelValue, (open) => {
  if (open) {
    if (props.project) {
      form.value = {
        name: props.project.name || '',
        description: props.project.description || null,
        company_id: props.project.company_id || null,
        venue_id: props.project.venue_id || null,
        start_date: props.project.start_date || null,
        end_date: props.project.end_date || null,
        notes: props.project.notes || null,
        status: props.project.status || 'active',
        productionplanner_auto_sync: props.project.productionplanner_auto_sync === true,
      }
      autoBaseline.value = { ...form.value }
    } else {
      form.value = emptyForm()
    }
    if (!companiesStore.companies.length) {
      companiesStore.fetchAll()
    }
    if (!venuesStore.venues.length) {
      venuesStore.fetchAll()
    }
  }
})

async function saveProject() {
  const valid = await formRef.value.validate()
  if (!valid || datesReversed(form.value.start_date, form.value.end_date)) return
  if (props.project?.id) await autoForm.flush('manual-save')
  saving.value = true
  try {
    const payload = { ...form.value }
    if (props.project) {
      await projectsStore.updateProject(props.project.id, payload)
    } else {
      await projectsStore.createProject(payload)
    }
    emit('saved')
    dialogOpen.value = false
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.errorOccurred') })
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <q-page class="q-pa-md ec-page">
    <div class="row items-center q-mb-md q-col-gutter-sm">
      <div class="col">
        <div class="ec-page-title">{{ t('warehouse.displays.title') }}</div>
        <div class="text-caption text-grey-7">{{ t('warehouse.displays.subtitle') }}</div>
      </div>
      <div class="col-auto row q-gutter-sm">
        <q-btn v-if="authStore.canEdit" unelevated color="primary" icon="add" :label="t('warehouse.displays.link')" @click="openLink()" />
      </div>
    </div>

    <q-card class="ec-card q-pa-md q-mb-md">
      <PresetManager />
    </q-card>

    <div v-if="!store.displays.length && !store.loading" class="ec-empty-state q-pa-lg">
      <div class="ec-empty-state__text">{{ t('warehouse.displays.empty') }}</div>
    </div>

    <div class="row q-col-gutter-md">
      <div v-for="display in store.displays" :key="display.id" class="col-12 col-md-6 col-lg-4">
        <q-card class="ec-card q-pa-md full-height">
          <div class="row items-center q-mb-sm">
            <div class="text-subtitle1 col">{{ display.name }}</div>
            <q-badge :color="display.online ? 'positive' : 'grey'" :label="display.online ? t('warehouse.displays.online') : t('warehouse.displays.offline')" />
          </div>
          <div class="text-caption text-grey-7">
            {{ display.mode === 'packing' ? t('warehouse.displays.modePacking') : t('warehouse.displays.modeGeneral') }}
            <span v-if="display.mode === 'packing' && display.job_id"> · {{ jobCode(display.job_id) }}</span>
          </div>
          <div class="text-caption text-grey-7">
            {{ t('warehouse.displays.lastSeen', { time: display.last_seen_at ? formatDateTime(display.last_seen_at) : t('warehouse.displays.never') }) }}
          </div>
          <q-select
            class="q-mt-sm"
            :model-value="display.preset_id"
            :options="presetOptions"
            :label="t('warehouse.displays.presetLabel')"
            dense
            outlined
            emit-value
            map-options
            clearable
            :disable="!authStore.canEdit"
            @update:model-value="assignPreset(display, $event)"
          />
          <div class="row q-gutter-sm q-mt-sm">
            <q-btn v-if="authStore.canEdit" flat color="primary" icon="tune" :label="t('warehouse.displays.edit')" @click="openEdit(display)" />
            <q-btn v-if="authStore.canEdit" flat color="negative" icon="link_off" :label="t('warehouse.displays.revoke')" @click="confirmRevoke(display)" />
          </div>
        </q-card>
      </div>
    </div>

    <q-dialog v-model="linkOpen" persistent>
      <q-card class="ec-card" style="min-width: 340px; max-width: 480px; width: 100%">
        <q-card-section class="row items-center">
          <div class="text-h6 col">{{ t('warehouse.displays.linkTitle') }}</div>
          <q-btn flat dense round icon="close" :aria-label="t('app.actions.close')" @click="linkOpen = false" />
        </q-card-section>
        <q-card-section class="q-gutter-md">
          <div class="text-body2">{{ t('warehouse.displays.linkHint') }}</div>
          <q-input
            v-model="linkCode"
            outlined
            dense
            maxlength="6"
            inputmode="numeric"
            autofocus
            :label="t('warehouse.displays.code')"
            :rules="[value => /^\d{6}$/.test(value) || t('warehouse.displays.codeRule')]"
          />
          <q-input v-model="linkName" outlined dense :label="t('warehouse.displays.name')" :placeholder="t('warehouse.displays.namePlaceholder')" />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('warehouse.layout.cancel')" @click="linkOpen = false" />
          <q-btn unelevated color="primary" :label="t('warehouse.displays.linkAction')" :loading="linking" :disable="!/^\d{6}$/.test(linkCode) || !linkName.trim()" @click="submitLink" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="editOpen" persistent>
      <q-card class="ec-card" style="min-width: 360px; max-width: 560px; width: 100%">
        <q-card-section class="row items-center">
          <div class="text-h6 col">{{ t('warehouse.displays.editTitle') }}</div>
          <q-btn flat dense round icon="close" :aria-label="t('app.actions.close')" @click="editOpen = false" />
        </q-card-section>
        <q-card-section class="q-gutter-md">
          <q-input v-model="editForm.name" outlined dense :label="t('warehouse.displays.name')" />
          <q-select v-model="editForm.presetId" outlined dense emit-value map-options clearable :options="presetOptions" :label="t('warehouse.displays.presetLabel')" />
          <q-select v-model="editForm.mode" outlined dense emit-value map-options :options="modeOptions" :label="t('warehouse.displays.mode')" />
          <q-select
            v-if="editForm.mode === 'packing'"
            v-model="editForm.jobId"
            outlined
            dense
            emit-value
            map-options
            clearable
            use-input
            input-debounce="0"
            :options="jobOptions"
            :label="t('warehouse.displays.job')"
            @filter="filterJobs"
          />
          <div class="row q-gutter-md">
            <q-toggle v-model="editForm.high_contrast" :label="t('warehouse.displays.highContrast')" />
            <q-toggle v-model="editForm.large_type" :label="t('warehouse.displays.largeType')" />
          </div>
          <q-toggle v-model="editForm.show_crew" :label="t('warehouse.displays.showCrew')" />
          <div class="text-caption text-grey-7">{{ t('warehouse.displays.showCrewHint') }}</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('warehouse.layout.cancel')" @click="editOpen = false" />
          <q-btn unelevated color="primary" :label="t('warehouse.displays.save')" :loading="saving" @click="saveEdit" />
        </q-card-actions>
      </q-card>
    </q-dialog>

  </q-page>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import { useQuasar } from 'quasar'
import { useRoute, useRouter } from 'vue-router'

import PresetManager from '../components/warehouse/PresetManager.vue'
import { subscribeRealtime } from '../services/realtime/client'
import { useAuthStore } from '../stores/auth'
import { useDashboardPresetsStore } from '../stores/dashboardPresets'
import { useDisplaysStore } from '../stores/displays'
import { useJobsStore } from '../stores/jobs'

const REFRESH_MS = 15000

const { t } = useI18n()
const $q = useQuasar()
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const store = useDisplaysStore()
const presetsStore = useDashboardPresetsStore()
const jobsStore = useJobsStore()

const linkOpen = ref(false)
const linkCode = ref('')
const linkName = ref('')
const linking = ref(false)
const editOpen = ref(false)
const editId = ref(null)
const saving = ref(false)
const jobFilter = ref('')
const editForm = reactive({
  name: '',
  presetId: null,
  mode: 'general',
  jobId: null,
  high_contrast: false,
  large_type: false,
  show_crew: false,
})

let unsubscribe = null
let refreshTimer = null

const modeOptions = computed(() => [
  { label: t('warehouse.displays.modeGeneral'), value: 'general' },
  { label: t('warehouse.displays.modePacking'), value: 'packing' },
])

const presetOptions = computed(() => presetsStore.presets.map(preset => ({ label: preset.name, value: preset.id })))

const jobOptions = computed(() => {
  const query = jobFilter.value.trim().toLowerCase()
  return (jobsStore.jobs || [])
    .filter(job => !['cancelled', 'completed'].includes(job.status))
    .filter(job => !query || String(job.job_code || '').toLowerCase().includes(query))
    .slice(0, 50)
    .map(job => ({ label: job.job_code, value: job.id }))
})

function jobCode(jobId) {
  return (jobsStore.jobs || []).find(job => job.id === jobId)?.job_code || `#${jobId}`
}

function formatDateTime(value) {
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString(displayLocale())
}

function filterJobs(value, update) {
  update(() => {
    jobFilter.value = value || ''
  })
}

function notifyError(error) {
  $q.notify({ type: 'negative', message: error?.response?.data?.detail || error.message, position: 'top' })
}

async function refreshAll() {
  await Promise.allSettled([store.fetchDisplays(), presetsStore.fetchPresets()])
}

function openLink() {
  linkCode.value = String(route.query.code || '').replace(/\D/g, '').slice(0, 6)
  linkName.value = ''
  linkOpen.value = true
}

async function submitLink() {
  linking.value = true
  try {
    await store.claimDisplay(linkCode.value, linkName.value.trim())
    linkOpen.value = false
    $q.notify({ type: 'positive', message: t('warehouse.displays.linked'), position: 'top' })
    if (route.query.code) await router.replace({ path: '/displays' })
  } catch (error) {
    notifyError(error)
  } finally {
    linking.value = false
  }
}

async function assignPreset(display, presetIdValue) {
  try {
    await store.updateDisplay(display.id, presetIdValue
      ? { preset_id: presetIdValue }
      : { clear_preset: true })
    $q.notify({ type: 'positive', message: t('warehouse.displays.saved'), position: 'top' })
  } catch (error) {
    notifyError(error)
  }
}

function openEdit(display) {
  editId.value = display.id
  editForm.name = display.name
  editForm.presetId = display.preset_id
  editForm.mode = display.mode
  editForm.jobId = display.job_id
  editForm.high_contrast = Boolean(display.options?.high_contrast)
  editForm.large_type = Boolean(display.options?.large_type)
  editForm.show_crew = Boolean(display.options?.show_crew)
  editOpen.value = true
}

async function saveEdit() {
  if (editId.value == null) return
  saving.value = true
  try {
    await store.updateDisplay(editId.value, {
      name: editForm.name.trim() || undefined,
      mode: editForm.mode,
      job_id: editForm.mode === 'packing' && editForm.jobId ? editForm.jobId : undefined,
      clear_job: editForm.mode === 'packing' ? !editForm.jobId : true,
      preset_id: editForm.presetId || undefined,
      clear_preset: !editForm.presetId,
      options: { high_contrast: editForm.high_contrast, large_type: editForm.large_type, show_crew: editForm.show_crew },
    })
    editOpen.value = false
    $q.notify({ type: 'positive', message: t('warehouse.displays.saved'), position: 'top' })
  } catch (error) {
    notifyError(error)
  } finally {
    saving.value = false
  }
}

function confirmRevoke(display) {
  $q.dialog({
    title: t('warehouse.displays.revoke'),
    message: t('warehouse.displays.revokeConfirm', { name: display.name }),
    cancel: true,
    persistent: true,
  }).onOk(async () => {
    try {
      await store.revokeDisplay(display.id)
      $q.notify({ type: 'positive', message: t('warehouse.displays.revoked'), position: 'top' })
    } catch (error) {
      notifyError(error)
    }
  })
}

watch(() => route.query.code, (code) => {
  if (code) openLink()
})

onMounted(async () => {
  await Promise.allSettled([refreshAll(), jobsStore.fetchAll()])
  if (route.query.code) openLink()
  // Heartbeats do not emit events, so the online state is re-read on a timer.
  refreshTimer = setInterval(() => {
    void store.fetchDisplays()
  }, REFRESH_MS)
  unsubscribe = subscribeRealtime((event) => {
    if (String(event?.topic || '').startsWith('displays.')) void refreshAll()
  })
})

onBeforeUnmount(() => {
  if (unsubscribe) unsubscribe()
  if (refreshTimer) clearInterval(refreshTimer)
})
</script>

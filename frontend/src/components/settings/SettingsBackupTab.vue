<template>
  <div>
    <q-card class="ec-card q-pa-md q-mb-md">
      <div class="row items-center q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-sm">
          <div class="ec-card-title">{{ t('backup.title') }}</div>
          <div class="text-body2 ec-text-muted">{{ lastText }}</div>
        </div>
        <div class="col-auto">
          <q-btn
            color="primary"
            unelevated
            icon="backup"
            :label="t('backup.now')"
            :loading="Boolean(task)"
            :disable="!online"
            data-test="back-up-now"
            @click="backUpNow"
          >
            <template #loading>
              <q-spinner class="q-mr-sm" />{{ stepLabel({ t, te }, task?.step) || t('backup.steps.starting') }}
            </template>
          </q-btn>
        </div>
        <div class="col-auto"><BackupUploadButton :disable="!online" @uploaded="openRestore" /></div>
      </div>

      <q-banner v-if="!online" class="bg-info text-white q-mb-sm rounded-borders" dense>{{ t('backup.offline') }}</q-banner>
      <q-banner v-if="restoreFailure" class="bg-negative text-white q-mb-sm rounded-borders" dense>
        {{ t('backup.restore.failed') }} {{ restoreFailure }}
      </q-banner>
      <q-banner v-if="overview?.paused" class="bg-warning text-dark q-mb-sm rounded-borders" dense data-test="paused">
        {{ t('backup.paused.text') }}
        <template #action>
          <q-btn flat no-caps :label="t('backup.paused.resume')" :disable="!online" @click="resume" />
        </template>
      </q-banner>
      <q-banner v-if="overview?.last_error" class="bg-negative text-white q-mb-sm rounded-borders" dense data-test="last-error">
        {{ t('backup.lastFailed', { date: formatDate(overview.last_error.at) }) }}
        {{ backupErrorText(i18n, overview.last_error.code) }}
        <div v-if="overview.last_error.detail" class="text-caption">{{ overview.last_error.detail }}</div>
      </q-banner>
      <q-banner v-if="store.s3Error" class="bg-warning text-dark q-mb-sm rounded-borders" dense>
        {{ backupErrorText(i18n, store.s3Error.code) }}
        <div class="text-caption">{{ store.s3Error.detail }}</div>
      </q-banner>
      <q-banner v-if="store.settings && !store.settings.s3.enabled" class="bg-warning text-dark q-mb-sm rounded-borders" dense data-test="only-here">
        {{ t('backup.onlyHere') }}
      </q-banner>
      <q-banner v-if="overview?.uploads_in_s3" class="bg-info text-white q-mb-sm rounded-borders" dense>
        {{ t('backup.filesInS3') }}
      </q-banner>

      <q-list bordered separator class="rounded-borders">
        <q-item v-if="!store.backups.length">
          <q-item-section class="ec-text-muted">{{ t('backup.none') }}</q-item-section>
        </q-item>
        <q-item v-for="backup in shown" :key="backup.name" data-test="backup-row">
          <q-item-section>
            <q-item-label>{{ formatDate(backup.created_at) }}</q-item-label>
            <q-item-label caption>
              {{ t(`backup.kinds.${backup.kind}`) }} · {{ backup.version }}
            </q-item-label>
            <q-item-label class="q-gutter-xs">
              <q-badge v-for="copy in backup.copies" :key="copy.place" outline color="primary">
                <q-icon v-if="copy.encrypted" name="lock" size="12px" class="q-mr-xs" :aria-label="t('backup.encrypted')" />
                {{ placeName(copy.place) }}, {{ formatSize(copy.size) }}
              </q-badge>
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <q-btn flat round dense icon="more_vert" :aria-label="t('backup.actionsFor', { date: formatDate(backup.created_at) })" :disable="!online">
              <q-menu auto-close>
                <q-list>
                  <q-item clickable @click="openRestore(backup.name)">
                    <q-item-section>{{ t('backup.restore.action') }}</q-item-section>
                  </q-item>
                  <q-item v-for="copy in downloads(backup)" :key="copy.place" clickable @click="download(backup, copy.place)">
                    <q-item-section>{{ t('backup.download') }}{{ copy.label }}</q-item-section>
                  </q-item>
                  <q-item clickable class="text-negative" @click="confirmDelete(backup)">
                    <q-item-section>{{ t('app.actions.delete') }}</q-item-section>
                  </q-item>
                </q-list>
              </q-menu>
            </q-btn>
          </q-item-section>
        </q-item>
      </q-list>
      <q-btn v-if="store.backups.length > shown.length" flat no-caps color="primary" :label="t('backup.showAll', { count: store.backups.length })" @click="showAll = true" />
    </q-card>

    <q-form v-if="draft" @submit.prevent="save">
      <q-card class="ec-card q-pa-md q-mb-md">
        <div class="ec-card-title q-mb-sm">{{ t('backup.schedule.title') }}</div>
        <q-toggle v-model="draft.schedule.enabled" :label="t('backup.schedule.enabled')" color="primary" data-test="schedule" />
        <div v-if="draft.schedule.enabled" class="row q-col-gutter-sm q-mt-xs">
          <div class="col-12 col-sm-3">
            <q-select v-model="draft.schedule.frequency" :options="frequencies" :label="t('backup.schedule.frequency')" emit-value map-options outlined dense />
          </div>
          <div v-if="draft.schedule.frequency === 'weekly'" class="col-12 col-sm-3">
            <q-select v-model="draft.schedule.weekday" :options="weekdays" :label="t('backup.schedule.weekday')" emit-value map-options outlined dense />
          </div>
          <div class="col-6 col-sm-3">
            <q-input v-model="draft.schedule.time" type="time" :label="t('backup.schedule.time')" :hint="draft.schedule.timezone" outlined dense stack-label />
          </div>
          <div class="col-6 col-sm-3">
            <CalcInput v-model="draft.schedule.keep" live integer :min="1" :max="365" :label="t('backup.schedule.keep')" :hint="t('backup.schedule.keepHint')" outlined dense />
          </div>
        </div>
      </q-card>

      <q-card class="ec-card q-pa-md q-mb-md">
        <div class="ec-card-title q-mb-sm">{{ t('backup.places.server') }}</div>
        <div class="text-body2 q-mb-sm">{{ t('backup.places.serverText') }}</div>
        <q-toggle :model-value="draft.server.encrypt" :label="t('backup.encrypt')" color="primary" data-test="encrypt-server" @update:model-value="value => setEncrypt('server', value)" />
      </q-card>

      <q-card class="ec-card q-pa-md q-mb-md">
        <div class="ec-card-title q-mb-sm">{{ t('backup.places.s3') }}</div>
        <div class="text-body2 q-mb-sm">{{ t('backup.places.s3Text') }}</div>
        <q-toggle v-model="draft.s3.enabled" :label="t('backup.s3.enabled')" color="primary" data-test="s3" />
        <template v-if="draft.s3.enabled">
          <div class="row q-col-gutter-sm q-mt-xs q-mb-sm">
            <div class="col-12 col-md-6">
              <q-input v-model="draft.s3.endpoint_url" :label="t('backup.s3.endpoint')" :hint="t('backup.s3.endpointHint')" outlined dense />
            </div>
            <div class="col-12 col-md-6">
              <q-input v-model="draft.s3.region" :label="t('backup.s3.region')" outlined dense />
            </div>
            <div class="col-12 col-md-6">
              <q-input v-model="draft.s3.bucket" :label="t('backup.s3.bucket')" outlined dense />
            </div>
            <div class="col-12 col-md-6">
              <q-input v-model="draft.s3.prefix" :label="t('backup.s3.prefix')" :hint="t('backup.s3.prefixHint')" outlined dense />
            </div>
            <div class="col-12 col-md-6">
              <q-input v-model="draft.s3.access_key_id" :label="t('backup.s3.accessKey')" autocomplete="off" outlined dense />
            </div>
            <div class="col-12 col-md-6">
              <q-input
                v-model="draft.s3.secret_access_key"
                type="password"
                :label="t('backup.s3.secretKey')"
                :placeholder="store.settings.s3.has_secret_access_key ? t('settings.secretSaved') : ''"
                autocomplete="new-password"
                outlined
                dense
              />
            </div>
          </div>
          <div class="row items-center q-gutter-sm">
            <q-toggle :model-value="draft.s3.encrypt" :label="t('backup.encrypt')" color="primary" data-test="encrypt-s3" @update:model-value="value => setEncrypt('s3', value)" />
            <q-btn flat no-caps color="primary" icon="cable" :label="t('backup.s3.test')" :loading="testing" :disable="!online" @click="testS3" />
          </div>
          <div v-if="!draft.s3.encrypt" class="text-caption text-warning q-mt-xs">{{ t('backup.s3.notEncrypted') }}</div>
        </template>
      </q-card>

      <div class="text-body2 ec-text-muted q-mb-md">{{ t('backup.encryptText') }}</div>
      <div class="row q-gutter-sm">
        <q-btn type="submit" color="primary" unelevated :label="t('app.actions.save')" :loading="saving" :disable="!online" data-test="save" />
        <q-btn v-if="store.settings.server.encrypt || store.settings.s3.encrypt" flat no-caps color="primary" icon="key" :label="t('backup.key.show')" :disable="!online" @click="askForKeys" />
      </div>
    </q-form>

    <BackupKeyDialog
      :backup-key="shownKey?.key || ''"
      :place="shownKey ? placeName(shownKey.place) : ''"
      :is-new="Boolean(shownKey?.isNew)"
      @done="keyDone"
      @cancel="shownKeys = []"
    />
    <BackupRestoreDialog v-model="restoreOpen" :name="restoreName" />
  </div>
</template>

<script setup>
// Settings > Backup: make, plan, download and restore backups of all data.
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../../utils/display-locale'

import { isOnline } from '../../services/offline/orbitSync'
import { takeRestoreFailure } from '../../services/restore'
import { useAuthStore } from '../../stores/auth'
import { useBackupsStore } from '../../stores/backups'
import { backupErrorText, requestErrorText, stepLabel } from '../../utils/backup-text'
import BackupKeyDialog from '../BackupKeyDialog.vue'
import BackupRestoreDialog from '../BackupRestoreDialog.vue'
import BackupUploadButton from '../BackupUploadButton.vue'
import CalcInput from '../CalcInput.vue'

const FIRST_SHOWN = 10
const POLL_MS = 3000

const $q = useQuasar()
const i18n = useI18n()
const { t, te } = i18n
const authStore = useAuthStore()
const store = useBackupsStore()

const online = ref(isOnline())
const overview = computed(() => store.overview)
const task = computed(() => overview.value?.task || null)
const draft = ref(null)
const saving = ref(false)
const testing = ref(false)
const showAll = ref(false)
const restoreOpen = ref(false)
const restoreName = ref('')
const restoreFailure = ref('')
// Keys to show, one after the other: { place, key, isNew }.
const shownKeys = ref([])
const shownKey = computed(() => shownKeys.value[0] || null)

const shown = computed(() => (showAll.value ? store.backups : store.backups.slice(0, FIRST_SHOWN)))
const lastText = computed(() => {
  if (!overview.value) return ''
  const at = overview.value.last_success_at
  return at ? t('backup.lastSuccess', { date: formatDate(at) }) : t('backup.neverMade')
})
const frequencies = computed(() => ['daily', 'weekly'].map(value => ({ value, label: t(`backup.schedule.${value}`) })))
const weekdays = computed(() => Array.from({ length: 7 }, (_, value) => ({
  value,
  // 1 January 2024 was a Monday.
  label: new Date(2024, 0, 1 + value).toLocaleDateString(displayLocale(), { weekday: 'long' }),
})))

function formatDate(value) {
  return new Date(value).toLocaleString(displayLocale(), { dateStyle: 'medium', timeStyle: 'short' })
}

function formatSize(bytes) {
  const units = ['kB', 'MB', 'GB', 'TB']
  let size = bytes / 1000
  let unit = 0
  while (size >= 1000 && unit < units.length - 1) {
    size /= 1000
    unit += 1
  }
  return `${size.toLocaleString(displayLocale(), { maximumFractionDigits: size < 10 ? 1 : 0 })} ${units[unit]}`
}

const placeName = place => t(`backup.places.${place}`)

function downloads(backup) {
  // Say which copy only when there is a choice.
  return backup.copies.map(copy => ({
    place: copy.place,
    label: backup.copies.length > 1 ? ` (${placeName(copy.place)})` : '',
  }))
}

function notifyError(error) {
  $q.notify({ type: 'negative', message: requestErrorText(i18n, error) })
}

// ── Making and using backups ──

async function backUpNow() {
  try {
    await store.backUpNow()
  } catch (error) {
    notifyError(error)
  }
}

async function download(backup, place) {
  try {
    window.location.assign(await store.downloadUrl(backup.name, place))
  } catch (error) {
    notifyError(error)
  }
}

function confirmDelete(backup) {
  $q.dialog({
    title: t('backup.deleteTitle'),
    message: t('backup.deleteText', { date: formatDate(backup.created_at) }),
    ok: { label: t('app.actions.delete'), color: 'negative', unelevated: true },
    cancel: { label: t('app.actions.cancel'), flat: true },
  }).onOk(async () => {
    try {
      await store.remove(backup.name)
    } catch (error) {
      notifyError(error)
    }
  })
}

function openRestore(name) {
  restoreName.value = name
  restoreOpen.value = true
}

async function resume() {
  try {
    await store.resume()
    // The backup settings can have come with the backup.
    await loadSettings()
  } catch (error) {
    notifyError(error)
  }
}

// ── Settings ──

function applyDraft(settings) {
  draft.value = {
    schedule: { ...settings.schedule },
    server: { ...settings.server, key: null },
    s3: { ...settings.s3, key: null, secret_access_key: '' },
  }
  if (!settings.schedule.enabled) {
    draft.value.schedule.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  }
}

async function loadSettings() {
  await store.fetchSettings()
  applyDraft(store.settings)
}

async function setEncrypt(place, value) {
  if (!value || store.settings[place].encrypt) {
    draft.value[place].encrypt = value
    draft.value[place].key = null
    return
  }
  try {
    shownKeys.value = [{ place, key: await store.newKey(), isNew: true }]
  } catch (error) {
    notifyError(error)
  }
}

function keyDone() {
  const { place, key, isNew } = shownKey.value
  shownKeys.value = shownKeys.value.slice(1)
  if (isNew) Object.assign(draft.value[place], { encrypt: true, key })
}

function s3Payload() {
  const { has_secret_access_key: _, ...s3 } = draft.value.s3
  return { ...s3, secret_access_key: s3.secret_access_key || null }
}

async function save() {
  saving.value = true
  try {
    await store.saveSettings({ schedule: draft.value.schedule, server: draft.value.server, s3: s3Payload() })
    applyDraft(store.settings)
    $q.notify({ type: 'positive', message: t('backup.saved') })
    store.fetchList().catch(() => {})
  } catch (error) {
    notifyError(error)
  } finally {
    saving.value = false
  }
}

async function testS3() {
  testing.value = true
  try {
    await store.testS3(s3Payload())
    $q.notify({ type: 'positive', message: t('backup.s3.testOk') })
  } catch (error) {
    const detail = error?.response?.data?.detail
    $q.notify({ type: 'negative', message: requestErrorText(i18n, error), caption: detail?.message || '' })
  } finally {
    testing.value = false
  }
}

async function showKeys(password) {
  try {
    const keys = await store.showKeys(password)
    shownKeys.value = Object.entries(keys).filter(([, key]) => key).map(([place, key]) => ({ place, key, isNew: false }))
  } catch (error) {
    notifyError(error)
  }
}

function askForKeys() {
  if ((authStore.me?.auth_source || 'local') !== 'local') return void showKeys('')
  $q.dialog({
    title: t('backup.key.show'),
    message: t('backup.key.password'),
    prompt: { model: '', type: 'password' },
    ok: { label: t('backup.key.show'), unelevated: true },
    cancel: { label: t('app.actions.cancel'), flat: true },
  }).onOk(showKeys)
}

// ── Keep it current ──

let timer = null

async function refresh() {
  online.value = isOnline()
  const wasRunning = Boolean(task.value)
  if (online.value) {
    try {
      await store.fetchOverview()
      if (wasRunning && !task.value) await store.fetchList()
    } catch {
      // Shown again as soon as it works.
    }
  }
}

// A backup on schedule sends no event, so look now and then, and often while something runs.
function plan() {
  clearTimeout(timer)
  timer = setTimeout(async () => {
    await refresh()
    if (timer !== null) plan()
  }, task.value ? POLL_MS : POLL_MS * 10)
}

watch(task, (now, before) => {
  if (Boolean(now) !== Boolean(before) && timer !== null) plan()
})

onMounted(async () => {
  plan()
  await Promise.allSettled([refresh(), loadSettings(), store.fetchList()])
  const code = await takeRestoreFailure().catch(() => null)
  if (code) restoreFailure.value = backupErrorText(i18n, code)
})

onBeforeUnmount(() => {
  clearTimeout(timer)
  timer = null
})
</script>

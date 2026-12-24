<template>
  <q-page class="q-pa-md">
    <q-card class="ec-card q-pa-md" style="max-width: 720px; margin: 0 auto;">
      <div class="text-h6 q-mb-sm">{{ t('profile.title') }}</div>
      <div class="text-caption ec-text-muted q-mb-md">
        {{ t('profile.description') }}
      </div>

      <EcBanner v-if="isSsoManaged" tone="warning" :text="t('profile.managedBanner', { provider: managedProviderLabel })" class="q-mb-md" />

      <q-form @submit.prevent="saveProfile">
        <div class="row q-col-gutter-sm">
          <div class="col-12 col-md-6">
            <q-input
              v-model="form.full_name"
              :label="t('profile.fullName')"
              outlined
              dense
              :disable="isSsoManaged || saving"
              :rules="[v => !!String(v || '').trim() || t('login.required')]"
            />
          </div>
          <div class="col-12 col-md-6">
            <q-input
              v-model="form.email"
              :label="t('profile.email')"
              outlined
              dense
              :disable="isSsoManaged || saving"
              :rules="[v => !!String(v || '').trim() || t('login.required')]"
            />
          </div>
          <div class="col-12 col-md-6">
            <q-input
              v-model="form.password"
              :type="showPassword ? 'text' : 'password'"
              :label="t('profile.newPassword')"
              outlined
              dense
              autocomplete="new-password"
              :disable="isSsoManaged || saving"
              :rules="[v => !v || v.length >= 8 || t('resetPassword.minLength')]"
            >
              <template #append>
                <q-icon
                  :name="showPassword ? 'visibility_off' : 'visibility'"
                  class="cursor-pointer"
                  @click="showPassword = !showPassword"
                />
              </template>
            </q-input>
          </div>
          <div class="col-12 col-md-6">
            <q-select
              v-model="userLocale"
              :options="localeOptions"
              emit-value
              map-options
              dense
              outlined
              :label="t('app.language.userLanguage')"
              :disable="saving || !authStore.me?.id"
              @update:model-value="onUserLocaleChange"
            />
          </div>
          <div v-if="sitesStore.multiSite" class="col-12 col-md-6">
            <q-select
              :model-value="sitesStore.mySiteId"
              :options="mySiteOptions"
              emit-value
              map-options
              dense
              outlined
              :label="t('sites.mySite')"
              :hint="t('sites.mySiteHint')"
              data-test="profile-site"
              @update:model-value="onMySiteChange"
            />
          </div>
          <div class="col-12 col-md-6">
            <q-select
              v-model="form.notification_channel"
              :options="notificationChannelOptions"
              emit-value
              map-options
              dense
              outlined
              :label="t('profile.notificationChannel')"
              :disable="saving"
            />
          </div>
        </div>

        <div class="q-mt-md">
          <div class="text-subtitle2 q-mb-sm">{{ t('profile.webNotifications') }}</div>
          <div class="text-caption ec-text-muted q-mb-sm">{{ t('profile.webNotificationsDescription') }}</div>
          <div class="row items-center q-gutter-sm">
            <q-btn
              color="secondary"
              icon="notifications"
              :label="t('profile.enableWebNotifications')"
              :disable="saving || !canUseWebPush"
              @click="enableWebNotifications"
            />
            <span class="text-caption ec-text-muted">{{ webPushStatus }}</span>
          </div>
        </div>

        <div class="row items-center q-gutter-sm q-mt-md">
          <q-btn
            type="submit"
            color="primary"
            icon="save"
            :label="t('profile.save')"
            unelevated
            :loading="saving"
            :disable="isSsoManaged"
          />
        </div>
      </q-form>

      <template v-if="crewCalendarUrl">
        <q-separator class="q-my-md" />
        <div class="text-subtitle1 q-mb-sm">{{ t('profile.crewCalendar') }}</div>
        <div class="text-caption ec-text-muted q-mb-sm">{{ t('profile.crewCalendarDescription') }}</div>
        <div class="row items-center q-gutter-sm">
          <q-input
            :model-value="crewCalendarUrl"
            outlined
            dense
            readonly
            class="col"
          />
          <q-btn flat dense icon="content_copy" :aria-label="t('app.actions.copy')" color="primary" @click="copyCrewCalendarUrl" />
          <q-btn flat dense icon="open_in_new" :aria-label="t('app.actions.open')" color="secondary" @click="openCrewCalendarUrl" />
        </div>
      </template>
    </q-card>

    <!-- My Skills & Certifications (crew self-service) -->
    <q-card v-if="hasCrewProfile" class="ec-card q-pa-md q-mt-md" style="max-width: 720px; margin: 0 auto;">
      <MySkills class="q-mb-md" />
      <q-separator class="q-my-md" />
      <MyCertifications />
    </q-card>

    <!-- Per-user notification preferences (start from company defaults) -->
    <q-card class="ec-card q-pa-md q-mt-md" style="max-width: 720px; margin: 0 auto;">
      <div class="text-subtitle1 q-mb-sm">{{ t('profile.myNotificationPreferences') }}</div>
      <div class="text-caption ec-text-muted q-mb-md">{{ t('profile.myNotificationPreferencesHint') }}</div>
      <q-table
        :rows="myPrefs"
        :columns="myPrefColumns"
        row-key="event_type"
        flat
        dense
        :grid="compactGrid"
        :hide-header="compactGrid"
        :loading="loadingMyPrefs"
        hide-bottom
        :pagination="{ rowsPerPage: 0 }"
      >
        <template #body-cell-event_type="props">
          <q-td :props="props">{{ translateEventType(props.row.event_type) }}</q-td>
        </template>
        <template #body-cell-email_enabled="props">
          <q-td :props="props">
            <q-toggle
              :model-value="props.row.email_enabled"
              @update:model-value="toggleMyPref(props.row, 'email_enabled', $event)"
              color="primary"
              dense
            />
          </q-td>
        </template>
        <template #body-cell-web_push_enabled="props">
          <q-td :props="props">
            <q-toggle
              :model-value="props.row.web_push_enabled"
              @update:model-value="toggleMyPref(props.row, 'web_push_enabled', $event)"
              color="primary"
              dense
            />
          </q-td>
        </template>
        <template #body-cell-source="props">
          <q-td :props="props">
            <EcStatusChip
              :label="props.row.is_override ? t('profile.myPrefOverridden') : t('profile.myPrefGlobalDefault')"
              :tone="props.row.is_override ? 'warning' : 'neutral'"
            />
            <q-btn
              v-if="props.row.is_override"
              flat
              dense
              size="sm"
              icon="restart_alt"
              :label="t('profile.myPrefReset')"
              class="q-ml-sm"
              @click="resetMyPref(props.row)"
            />
          </q-td>
        </template>

        <template #item="props">
          <div class="q-pa-xs col-12">
            <q-card flat bordered class="ec-card">
              <q-card-section class="q-pb-sm">
                <div class="text-subtitle2">{{ translateEventType(props.row.event_type) }}</div>
                <EcStatusChip
                  :label="props.row.is_override ? t('profile.myPrefOverridden') : t('profile.myPrefGlobalDefault')"
                  :tone="props.row.is_override ? 'warning' : 'neutral'"
                  class="q-mt-xs"
                />
              </q-card-section>
              <q-card-section class="q-pt-none q-pb-sm">
                <div class="row items-center justify-between q-mb-sm">
                  <div class="text-caption ec-text-muted">{{ t('profile.myPrefEmail') }}</div>
                  <q-toggle
                    :model-value="props.row.email_enabled"
                    @update:model-value="toggleMyPref(props.row, 'email_enabled', $event)"
                    color="primary"
                    dense
                  />
                </div>
                <div class="row items-center justify-between">
                  <div class="text-caption ec-text-muted">{{ t('profile.myPrefWebPush') }}</div>
                  <q-toggle
                    :model-value="props.row.web_push_enabled"
                    @update:model-value="toggleMyPref(props.row, 'web_push_enabled', $event)"
                    color="primary"
                    dense
                  />
                </div>
              </q-card-section>
              <q-card-actions v-if="props.row.is_override" align="right">
                <q-btn flat dense size="sm" icon="restart_alt" :label="t('profile.myPrefReset')" @click="resetMyPref(props.row)" />
              </q-card-actions>
            </q-card>
          </div>
        </template>
      </q-table>
    </q-card>
  </q-page>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { currentPushSubscription, isSubscribed, isWebPushSupported, subscribeToPush } from '../utils/web-push'
import { copyToClipboard, useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useAuthStore } from '../stores/auth'
import { useNotificationsStore } from '../stores/notifications'
import { useSitesStore } from '../stores/sites'
import { api } from '../boot/axios'
import { getApiBaseUrl } from '../utils/runtime-config'
import { resolveAppLocale, setLocale, setUserLocalePreference } from '../i18n'
import MySkills from '../components/MySkills.vue'
import MyCertifications from '../components/MyCertifications.vue'
import { useCompactGrid } from '../composables/useCompactGrid'

const $q = useQuasar()
const authStore = useAuthStore()
const notificationsStore = useNotificationsStore()
const { t } = useI18n()
const compactGrid = useCompactGrid(1024)

const saving = ref(false)
const showPassword = ref(false)
const userLocale = ref('en')
const form = ref({
  full_name: '',
  email: '',
  password: '',
  notification_channel: 'both',
})
const localeOptions = computed(() => [
  { label: t('app.language.english'), value: 'en' },
  { label: t('app.language.swedish'), value: 'sv' },
])
const notificationChannelOptions = computed(() => [
  { label: t('profile.notificationChannels.both'), value: 'both' },
  { label: t('profile.notificationChannels.email'), value: 'email' },
  { label: t('profile.notificationChannels.webPush'), value: 'web_push' },
  { label: t('profile.notificationChannels.none'), value: 'none' },
])

const crewCalendarUrl = ref('')
const webPushStatus = ref('')
const canUseWebPush = isWebPushSupported()

// Per-user notification preferences (start from company defaults)
const loadingMyPrefs = ref(false)
const { myPreferences: myPrefs } = storeToRefs(notificationsStore)
const myPrefColumns = [
  { name: 'event_type', label: t('profile.myPrefEvent'), field: 'event_type', align: 'left' },
  { name: 'email_enabled', label: t('profile.myPrefEmail'), field: 'email_enabled', align: 'center' },
  { name: 'web_push_enabled', label: t('profile.myPrefWebPush'), field: 'web_push_enabled', align: 'center' },
  { name: 'source', label: t('profile.myPrefStatus'), field: 'is_override', align: 'left' },
]

function translateEventType(key) {
  const map = {
    'job.created': t('settings.notifications.eventJobCreated'),
    'job.updated': t('settings.notifications.eventJobUpdated'),
    'job.completed': t('settings.notifications.eventJobCompleted'),
    'maintenance.scheduled': t('settings.notifications.eventMaintenanceScheduled'),
    'defect.reported': t('settings.notifications.eventDefectReported'),
    'crew.assigned': t('settings.notifications.eventCrewAssigned'),
    'backup.failed': t('settings.notifications.eventBackupFailed'),
  }
  return map[key] || key
}

async function loadMyPrefs() {
  loadingMyPrefs.value = true
  try {
    await notificationsStore.fetchMyPreferences()
  } catch (error) {
    console.error('Failed to load notification preferences:', error)
  } finally {
    loadingMyPrefs.value = false
  }
}

async function toggleMyPref(row, field, value) {
  try {
    await notificationsStore.updateMyPreference(row.event_type, {
      email_enabled: row.email_enabled,
      web_push_enabled: row.web_push_enabled,
      [field]: value,
    })
    $q.notify({ type: 'positive', message: t('profile.myPrefUpdated') })
  } catch (error) {
    await loadMyPrefs()
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('profile.myPrefUpdateFailed') })
  }
}

async function resetMyPref(row) {
  try {
    await notificationsStore.resetMyPreference(row.event_type)
    await loadMyPrefs()
    $q.notify({ type: 'positive', message: t('profile.myPrefUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('profile.myPrefUpdateFailed') })
  }
}

function copyCrewCalendarUrl() {
  if (!crewCalendarUrl.value) return
  copyToClipboard(crewCalendarUrl.value).then(() => {
    $q.notify({ type: 'positive', message: t('crew.calendarFeedCopied') })
  }).catch(() => {
    $q.notify({ type: 'negative', message: t('crew.calendarFeedCopyFailed') })
  })
}

function openCrewCalendarUrl() {
  if (crewCalendarUrl.value) window.open(crewCalendarUrl.value, '_blank')
}

async function fetchCrewCalendarUrl() {
  try {
    const { data: feed } = await api.get('/api/v1/calendar/my-feed')
    if (feed && feed.token) {
      crewCalendarUrl.value = `${getApiBaseUrl()}/api/v1/calendar/${feed.token}/feed.ics`
    }
  } catch (err) {
    if (err?.response?.status !== 404) {
      $q.notify({ type: 'warning', message: t('crew.calendarFeedCopyFailed') })
    }
  }
}

const authSource = computed(() => String(authStore.me?.auth_source || 'local').toLowerCase())
const isSsoManaged = computed(() => ['oidc', 'saml'].includes(authSource.value))
const hasCrewProfile = computed(() => !!authStore.me?.id)
const managedProviderLabel = computed(() => {
  const provider = String(authStore.me?.external_provider || '').trim()
  if (provider) return provider
  if (authSource.value === 'oidc') return 'OIDC'
  if (authSource.value === 'saml') return 'SAML'
  return 'SSO'
})

function applyFormFromMe() {
  form.value = {
    full_name: String(authStore.me?.full_name || '').trim(),
    email: String(authStore.me?.email || '').trim(),
    password: '',
    notification_channel: String(authStore.me?.notification_channel || 'both'),
  }
}

async function receivesNotifications() {
  try {
    const subscription = await currentPushSubscription()
    if (!subscription) return false
    const [vapid, saved] = await Promise.all([
      notificationsStore.fetchVapidPublicKey(),
      notificationsStore.fetchSubscriptions(),
    ])
    return isSubscribed(subscription, vapid.public_key, saved)
  } catch (error) {
    console.warn('Failed to check web notifications:', error)
    return false
  }
}

async function enableWebNotifications() {
  if (!canUseWebPush) {
    webPushStatus.value = t('profile.webNotificationsUnavailable')
    return
  }
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    webPushStatus.value = t('profile.webNotificationsDenied')
    return
  }
  try {
    const { public_key: publicKey } = await notificationsStore.fetchVapidPublicKey()
    const subscription = await subscribeToPush(publicKey)
    await notificationsStore.createSubscription({
      endpoint: subscription.endpoint,
      keys: subscription.toJSON().keys,
      user_agent: navigator.userAgent,
    })
  } catch (error) {
    console.error('Failed to enable web notifications:', error)
    webPushStatus.value = t('profile.webNotificationsFailed')
    return
  }
  webPushStatus.value = t('profile.webNotificationsEnabled')
}

const sitesStore = useSitesStore()
const mySiteOptions = computed(() => [
  { label: t('sites.useDefault'), value: null },
  ...sitesStore.activeSites.map(site => ({ label: site.name, value: site.id })),
])

async function onMySiteChange(value) {
  try {
    await sitesStore.setMySite(value)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.errorOccurred') })
  }
}

function onUserLocaleChange(value) {
  const locale = setLocale(value)
  userLocale.value = locale
  if (authStore.me?.id) {
    setUserLocalePreference(authStore.me.id, locale)
  }
}

async function saveProfile() {
  if (isSsoManaged.value) return
  saving.value = true
  try {
    await authStore.updateMyProfile({
      full_name: form.value.full_name,
      email: form.value.email,
      password: form.value.password,
      notification_channel: form.value.notification_channel,
    })
    form.value.password = ''
    $q.notify({ type: 'positive', message: t('profile.updated') })
  } catch (error) {
    $q.notify({
      type: 'negative',
      message: error?.response?.data?.detail || t('profile.updateFailed'),
    })
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  try {
    await authStore.fetchMe()
  } catch {
    // Ignore fetch errors, form will use local cached user if available.
  }
  applyFormFromMe()
  const userId = authStore.me?.id || null
  const preferred = userId
    ? resolveAppLocale(userId)
    : localStorage.getItem('sw_locale') || resolveAppLocale(null)
  userLocale.value = setLocale(preferred)
  fetchCrewCalendarUrl()
  loadMyPrefs()
  if (!canUseWebPush) {
    webPushStatus.value = t('profile.webNotificationsUnavailable')
    return
  }
  webPushStatus.value = await receivesNotifications()
    ? t('profile.webNotificationsEnabled')
    : t('profile.webNotificationsPrompt')
})
</script>

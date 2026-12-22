<template>
  <q-card class="ec-card q-pa-md">
     <div class="ec-card-title q-mb-sm">{{ t('settings.about.title') }}</div>
     <div class="text-caption ec-text-muted q-mb-md">{{ t('settings.about.description') }}</div>
   </q-card>

   <q-card class="ec-card q-pa-md q-mt-md">
     <div class="ec-card-title q-mb-sm">{{ t('settings.about.systemInfo') }}</div>
     <div class="row q-col-gutter-sm q-mb-md items-center">
       <div class="col-12 col-md-6">
         <div class="text-body2 ec-text-muted">{{ t('settings.about.imageTag') }}</div>
         <div class="text-h6">{{ versionInfo.image_tag || versionInfo.backend_version || '—' }}</div>
       </div>
      <div class="col-12 col-md-6">
        <div class="text-body2 ec-text-muted">{{ t('settings.about.valkeyVersion') }}</div>
        <div class="text-h6">{{ versionInfo.valkey_version || '—' }}</div>
      </div>
      <div class="col-12 col-md-6">
         <div class="text-body2 ec-text-muted">{{ t('settings.about.postgresVersion') }}</div>
         <div class="text-h6">{{ versionInfo.postgres_version || '—' }}</div>
       </div>
     </div>
   </q-card>

   <q-card class="ec-card q-pa-md q-mt-md">
     <div class="ec-card-title q-mb-sm">{{ t('settings.about.updates') }}</div>
     <div class="row q-col-gutter-sm q-mb-md items-center">
       <div class="col-auto">
        <q-btn
          color="primary"
          icon="system_update"
          :label="t('settings.about.checkForUpdates')"
          unelevated
          :loading="versionCheckLoading"
          @click="checkForUpdates"
        />
      </div>
      <div v-if="versionCheckResult" class="col-auto">
        <q-chip
          v-if="versionCheckResult.up_to_date"
          icon="check_circle"
          color="positive"
          text-color="white"
          :label="t('settings.about.upToDate')"
        />
        <q-chip
          v-else-if="versionCheckResult.latest_version"
          icon="new_releases"
          color="warning"
          text-color="white"
          :label="t('settings.about.updateAvailable', { version: versionCheckResult.latest_version })"
        />
      </div>
      <div v-if="versionCheckError" class="col-auto text-negative text-caption">
        {{ t('settings.about.failedToCheck') }}
      </div>
    </div>

    <div class="row q-col-gutter-sm q-mb-md items-center">
      <div class="col-auto">
        <q-btn
          color="warning"
          icon="refresh"
          :label="t('settings.about.clearCache')"
          unelevated
          :loading="clearCacheLoading"
          @click="clearCacheAndUpdate"
        />
      </div>
      <div class="col-auto text-caption ec-text-muted">
        {{ t('settings.about.clearCacheHint') }}
      </div>
    </div>

    <template v-if="safeLatestReleaseUrl">
      <q-btn
        flat
        dense
        color="primary"
        icon="open_in_new"
        :label="t('settings.about.viewRelease')"
        :href="safeLatestReleaseUrl"
        target="_blank"
        rel="noopener noreferrer"
        class="q-mb-md"
      />
    </template>

    <template v-if="versionCheckResult">
      <div class="text-subtitle2 q-mb-sm">{{ t('settings.about.releaseNotes') }}</div>
      <q-card flat bordered class="q-pa-sm">
        <pre v-if="versionCheckResult.latest_release_notes" class="text-body2" style="white-space: pre-wrap; margin: 0">{{ versionCheckResult.latest_release_notes }}</pre>
        <div v-else class="text-caption ec-text-muted">{{ t('settings.about.noReleaseNotes') }}</div>
      </q-card>
    </template>
  </q-card>
</template>

<script setup>
// Settings > About: versions, update check and clearing the cache.
import {
  computed,
  onMounted,
  reactive,
  ref,
} from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../../boot/axios'

const { t } = useI18n()

const versionCheckLoading = ref(false)
const versionCheckResult = ref(null)
const versionCheckError = ref(false)
const clearCacheLoading = ref(false)
const safeLatestReleaseUrl = computed(() => {
  const rawUrl = versionCheckResult.value?.latest_release_url
  if (typeof rawUrl !== 'string' || !rawUrl.trim()) return null
  try {
    const parsed = new URL(rawUrl)
    if (parsed.protocol !== 'https:') return null
    if (parsed.hostname !== 'github.com' && parsed.hostname !== 'www.github.com') return null
    if (parsed.username || parsed.password) return null
    return parsed.href
  } catch {
    return null
  }
})
const versionInfo = reactive({
  backend_version: null,
  image_tag: null,
  valkey_version: null,
  postgres_version: null,
})

function applyVersionInfo(data) {
  versionInfo.backend_version = data?.backend_version ?? data?.version ?? null
  versionInfo.image_tag = data?.image_tag ?? null
  versionInfo.valkey_version = data?.valkey_version ?? null
  versionInfo.postgres_version = data?.postgres_version ?? null
}

async function fetchVersionInfo() {
  try {
    const { data } = await api.get('/api/v1/settings/version')
    applyVersionInfo(data)
  } catch {
    versionInfo.backend_version = null
    versionInfo.image_tag = null
    versionInfo.valkey_version = null
    versionInfo.postgres_version = null
  }
}

async function checkForUpdates() {
  versionCheckLoading.value = true
  versionCheckError.value = false
  versionCheckResult.value = null
  try {
    const { data } = await api.get('/api/v1/settings/version', { params: { check_updates: true } })
    versionCheckResult.value = data
    applyVersionInfo(data)
  } catch {
    versionCheckError.value = true
  } finally {
    versionCheckLoading.value = false
  }
}

async function clearCacheAndUpdate() {
  clearCacheLoading.value = true
  try {
    if ('serviceWorker' in navigator) {
      const registrations = await navigator.serviceWorker.getRegistrations()
      await Promise.allSettled(registrations.map(r => r.unregister()))
    }
    if ('caches' in window) {
      const cacheNames = await caches.keys()
      await Promise.allSettled(cacheNames.map(name => caches.delete(name)))
    }
  } catch (error) {
    console.error('Failed to clear cached app data before reload.', error)
  } finally {
    clearCacheLoading.value = false
    window.location.reload()
  }
}

onMounted(() => fetchVersionInfo())
</script>

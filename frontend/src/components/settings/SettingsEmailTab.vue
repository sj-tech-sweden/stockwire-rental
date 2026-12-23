<template>
  <q-card class="ec-card q-pa-md">
    <div class="ec-card-title q-mb-sm">{{ t('settings.email.title') }}</div>
    <div class="text-body2 q-mb-md">{{ t('settings.email.description') }}</div>

    <q-banner v-if="settingsStore.smtpSettings.env_managed" class="bg-info text-white q-mb-md rounded-borders" dense>
      {{ t('settings.email.envManagedBanner') }}
    </q-banner>
  </q-card>

  <q-form @submit.prevent="saveSmtpSettings" class="q-mt-md">
    <q-card class="ec-card ec-card--inset q-pa-md q-mb-md">
      <div class="ec-card-title q-mb-sm">{{ t('settings.email.resendTitle') }}</div>
     <div class="row q-col-gutter-sm q-mb-md">
       <div class="col-12">
         <q-input
           v-model="smtpDraft.resend_api_key"
           :label="t('settings.email.resendApiKey')"
           :placeholder="settingsStore.smtpSettings.has_resend_api_key && !smtpDraft.resend_api_key ? t('settings.secretSaved') : ''"
           type="password"
           outlined
           dense
           :disable="settingsStore.smtpSettings.env_managed"
           autocomplete="new-password"
         />
       </div>
      </div>
    </q-card>

    <q-card class="ec-card ec-card--inset q-pa-md q-mb-md">
      <div class="ec-card-title q-mb-sm">{{ t('settings.email.connection') }}</div>
     <div class="row q-col-gutter-sm q-mb-md">
       <div class="col-12 col-md-6">
         <q-input
           v-model="smtpDraft.host"
           :label="t('settings.email.host')"
           outlined
           dense
           :disable="settingsStore.smtpSettings.env_managed"
           :hint="settingsStore.smtpSettings.env_managed ? t('settings.email.envManaged') : ''"
         />
       </div>
       <div class="col-12 col-md-3">
         <CalcInput live integer
           v-model="smtpDraft.port"
           :label="t('settings.email.port')"
           outlined
           dense
           :disable="settingsStore.smtpSettings.env_managed"
           :min="1"
           :max="65535"
         />
       </div>
       <div class="col-12 col-md-3" style="padding-top: 18px">
         <q-toggle
           v-model="smtpDraft.use_tls"
           :label="t('settings.email.useTls')"
           color="primary"
           :disable="settingsStore.smtpSettings.env_managed"
         />
       </div>
      </div>
    </q-card>

    <q-card class="ec-card ec-card--inset q-pa-md q-mb-md">
      <div class="ec-card-title q-mb-sm">{{ t('settings.email.senderInfo') }}</div>
     <div class="row q-col-gutter-sm q-mb-md">
       <div class="col-12 col-md-4">
         <q-input
           v-model="smtpDraft.username"
           :label="t('settings.email.username')"
           outlined
           dense
           :disable="settingsStore.smtpSettings.env_managed"
         />
       </div>
       <div class="col-12 col-md-4">
         <q-input
           v-model="smtpDraft.password"
           :label="t('settings.email.password')"
           :placeholder="settingsStore.smtpSettings.has_password && !smtpDraft.password ? t('settings.secretSaved') : ''"
           type="password"
           outlined
           dense
           :disable="settingsStore.smtpSettings.env_managed"
           autocomplete="new-password"
         />
       </div>
       <div class="col-12 col-md-4">
         <q-input
           v-model="smtpDraft.from_email"
           :label="t('settings.email.fromEmail')"
           type="email"
           outlined
           dense
           :disable="settingsStore.smtpSettings.env_managed"
         />
       </div>
       <div class="col-12 col-md-4">
         <q-input
           v-model="smtpDraft.from_name"
           :label="t('settings.email.fromName')"
           outlined
           dense
           :disable="settingsStore.smtpSettings.env_managed"
         />
       </div>
     </div>

     <q-banner v-if="smtpError" class="bg-negative text-white q-mb-md rounded-borders" dense>
       {{ smtpError }}
     </q-banner>

     <div class="row items-center q-gutter-sm q-mb-md">
       <q-btn
         v-if="!settingsStore.smtpSettings.env_managed"
         type="submit"
         color="positive"
         :label="t('settings.email.save')"
         unelevated
         :loading="smtpSaving"
       />
       <q-input
         v-model="smtpTestEmail"
         :label="t('settings.email.testEmailPlaceholder')"
         outlined
         dense
         type="email"
         class="col"
         :disable="smtpTesting"
       />
       <q-btn
         color="secondary"
         icon="send"
         :label="t('settings.email.testEmail')"
         unelevated
         :loading="smtpTesting"
         :disable="!smtpTestEmail || !smtpTestEmail.includes('@')"
         @click="testSmtpSettings"
       />
      </div>
    </q-card>
    </q-form>
</template>

<script setup>
// Settings > Email: outgoing mail (SMTP) and the test email.
import CalcInput from '../CalcInput.vue'
import { onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { DEFAULT_SMTP_SETTINGS, useSettingsStore } from '../../stores/settings'

const $q = useQuasar()
const { t } = useI18n()

const settingsStore = useSettingsStore()

const smtpDraft = ref({ ...DEFAULT_SMTP_SETTINGS })
const smtpSaving = ref(false)
const smtpError = ref('')
const smtpTestEmail = ref('')
const smtpTesting = ref(false)

function applySmtpDraft(settings) {
  const prev = smtpDraft.value
  smtpDraft.value = {
    host: String(settings?.host || ''),
    port: Number(settings?.port || 587),
    username: String(settings?.username || ''),
    password: settings?.password ?? prev?.password ?? '',
    from_email: String(settings?.from_email || ''),
    from_name: String(settings?.from_name || ''),
    use_tls: Boolean(settings?.use_tls),
    resend_api_key: settings?.resend_api_key ?? prev?.resend_api_key ?? '',
  }
}

async function saveSmtpSettings() {
  smtpError.value = ''
  smtpSaving.value = true
  try {
    const saved = await settingsStore.updateSmtpSettings({
      host: String(smtpDraft.value.host || '').trim(),
      port: Number(smtpDraft.value.port || 587),
      username: String(smtpDraft.value.username || '').trim(),
      password: String(smtpDraft.value.password || '').trim(),
      from_email: String(smtpDraft.value.from_email || '').trim(),
      from_name: String(smtpDraft.value.from_name || '').trim(),
      use_tls: Boolean(smtpDraft.value.use_tls),
      resend_api_key: String(smtpDraft.value.resend_api_key || '').trim(),
    })
    applySmtpDraft(saved)
    $q.notify({ type: 'positive', message: t('settings.email.saved') })
  } catch (error) {
    smtpError.value = error?.response?.data?.detail || error?.message || t('settings.email.failedSave')
    $q.notify({ type: 'negative', message: smtpError.value })
  } finally {
    smtpSaving.value = false
  }
}

async function testSmtpSettings() {
  const to = String(smtpTestEmail.value || '').trim()
  if (!to || !to.includes('@')) return
  smtpTesting.value = true
  try {
    await settingsStore.sendTestEmail(to)
    $q.notify({ type: 'positive', message: t('settings.email.testSent') })
  } catch (error) {
    const msg = error?.response?.data?.detail || error?.message || t('settings.email.testFailed')
    console.error('Test email failed:', error)
    $q.notify({ type: 'negative', message: msg })
  } finally {
    smtpTesting.value = false
  }
}

// The first start guide saves the step when moving on. Without a mail server it counts as skipped.
async function saveStep() {
  if (settingsStore.smtpSettings.env_managed) return 'done'
  const stored = settingsStore.smtpSettings
  const configured = Boolean(smtpDraft.value.host || smtpDraft.value.resend_api_key || stored.has_resend_api_key)
  if (!configured && !stored.host) return 'skipped'
  await saveSmtpSettings()
  if (smtpError.value) return false
  return configured ? 'done' : 'skipped'
}

defineExpose({ saveStep })

onMounted(async () => {
  await settingsStore.fetchSmtpSettings()
  applySmtpDraft(settingsStore.smtpSettings)
})
</script>

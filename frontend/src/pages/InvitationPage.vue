<template>
  <q-page class="ec-auth-page flex flex-center">
    <q-card class="ec-auth-card q-pa-lg" style="width: 400px; max-width: 95vw">
      <div class="text-center q-mb-lg">
        <div class="ec-title text-h5 q-mb-xs">{{ invitation?.company_name || t('app.name') }}</div>
        <div v-if="invitation" class="text-body2">{{ t('invitations.welcome', { name: invitation.full_name }) }}</div>
      </div>

      <div v-if="loading" class="text-center"><q-spinner size="32px" color="primary" /></div>

      <template v-else-if="!invitation">
        <q-banner class="bg-negative text-white q-mb-md rounded-borders" dense>{{ error }}</q-banner>
        <q-btn v-if="canRetry" color="primary" class="full-width" unelevated :label="t('app.actions.refresh')" @click="load" />
        <q-btn v-else color="primary" class="full-width" unelevated :label="t('setup.goToLogin')" to="/login" />
      </template>

      <q-form v-else @submit.prevent="submit">
        <q-input
          :model-value="invitation.email"
          :label="t('profile.email')"
          type="email"
          autocomplete="username"
          readonly
          outlined
          dense
          class="q-mb-md"
        />
        <q-input
          v-model="password"
          :label="t('login.password')"
          :type="showPassword ? 'text' : 'password'"
          outlined
          dense
          class="q-mb-sm"
          autocomplete="new-password"
          maxlength="72"
          :rules="[v => (v || '').length >= 8 || t('setup.minLength')]"
        >
          <template #append>
            <q-btn
              flat
              dense
              round
              :icon="showPassword ? 'visibility_off' : 'visibility'"
              :aria-label="t('invitations.showPassword')"
              @click="showPassword = !showPassword"
            />
          </template>
        </q-input>
        <q-input
          v-model="confirm"
          :label="t('setup.confirmPassword')"
          :type="showPassword ? 'text' : 'password'"
          outlined
          dense
          class="q-mb-md"
          autocomplete="new-password"
          maxlength="72"
          :rules="[v => v === password || t('setup.passwordMismatch')]"
        />
        <q-banner v-if="error" class="bg-negative text-white q-mb-md rounded-borders" dense>{{ error }}</q-banner>
        <q-btn type="submit" color="primary" class="full-width" unelevated :label="t('invitations.accept')" :loading="saving" />
      </q-form>
    </q-card>
  </q-page>
</template>

<script setup>
// Opened from an invitation link: the invited person chooses a password and is signed in.
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { useAuthStore } from '../stores/auth'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()

const token = String(route.params.token || '')
const invitation = ref(null)
const loading = ref(true)
const canRetry = ref(false)
const password = ref('')
const confirm = ref('')
const showPassword = ref(false)
const saving = ref(false)
const error = ref('')

function errorText(e) {
  const status = e?.response?.status
  if (status === 404) return t('invitations.invalid')
  if (status === 409) return t('invitations.hasAccount')
  if (!e?.response) return t('invitations.needsConnection')
  return e.response.data?.detail || t('invitations.failed')
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    invitation.value = await authStore.lookUpInvitation(token)
  } catch (e) {
    error.value = errorText(e)
    canRetry.value = e?.response?.status !== 404
  } finally {
    loading.value = false
  }
}

async function submit() {
  error.value = ''
  saving.value = true
  try {
    await authStore.acceptInvitation(token, password.value)
    await router.replace('/')
  } catch (e) {
    error.value = errorText(e)
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.ec-auth-page {
  background: #0d1117;
  min-height: 100vh;
}
.ec-auth-card {
  background: #161b22;
  border: 1px solid #30363d;
  border-radius: 8px;
  color: rgba(255, 255, 255, 0.95);
}
</style>

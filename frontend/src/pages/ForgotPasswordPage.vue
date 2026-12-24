<template>
  <EcAuthPage :title="companyName" :subtitle="t('forgotPassword.subtitle')">
    <q-banner v-if="sent" class="bg-positive text-white q-mb-md rounded-borders" dense>
      {{ t('forgotPassword.emailSent') }}
    </q-banner>

    <q-form v-if="!sent" @submit.prevent="submit">
      <q-input
        v-model="email"
        :label="t('forgotPassword.email')"
        type="email"
        outlined
        dense
        class="q-mb-md"
        autocomplete="email"
        :rules="[v => !!v || t('login.required')]"
      />

      <q-banner v-if="error" class="bg-negative text-white q-mb-md rounded-borders" dense>
        {{ error }}
      </q-banner>

      <q-btn
        type="submit"
        :label="t('forgotPassword.send')"
        color="primary"
        class="full-width"
        :loading="loading"
        unelevated
      />
    </q-form>

    <div class="text-center q-mt-md">
      <q-btn
        :label="t('forgotPassword.backToLogin')"
        color="grey-7"
        flat
        dense
        size="sm"
        :to="{ name: 'login' }"
      />
    </div>
  </EcAuthPage>
</template>

<script setup>
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import EcAuthPage from '@sj-tech-sweden/ui/vue/EcAuthPage.vue'

import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()
const { t } = useI18n()

const email = ref('')
const loading = ref(false)
const error = ref('')
const sent = ref(false)
const companyName = ref('Stockwire Rental')

async function submit() {
  error.value = ''
  loading.value = true
  try {
    await authStore.forgotPassword(email.value)
    sent.value = true
  } catch (e) {
    error.value = e?.response?.data?.detail || t('forgotPassword.failed')
  } finally {
    loading.value = false
  }
}
</script>

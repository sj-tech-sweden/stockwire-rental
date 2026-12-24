<template>
  <EcAuthPage :title="companyName" :subtitle="t('resetPassword.subtitle')">
    <q-form @submit.prevent="submit">
      <q-input
        v-model="newPassword"
        :label="t('resetPassword.newPassword')"
        :type="showPw ? 'text' : 'password'"
        outlined
        dense
        class="q-mb-sm"
        autocomplete="new-password"
        :rules="[
          v => !!v || t('login.required'),
          v => v.length >= 8 || t('resetPassword.minLength'),
          v => v.length <= 72 || t('resetPassword.maxLength'),
        ]"
      >
        <template #append>
          <q-icon
            :name="showPw ? 'visibility_off' : 'visibility'"
            class="cursor-pointer"
            @click="showPw = !showPw"
          />
        </template>
      </q-input>

      <q-input
        v-model="confirmPassword"
        :label="t('resetPassword.confirmPassword')"
        :type="'password'"
        outlined
        dense
        class="q-mb-md"
        autocomplete="new-password"
        :rules="[v => v === newPassword || t('resetPassword.passwordMismatch')]"
      />

      <q-banner v-if="error" class="bg-negative text-white q-mb-md rounded-borders" dense>
        {{ error }}
      </q-banner>

      <q-banner v-if="success" class="bg-positive text-white q-mb-md rounded-borders" dense>
        {{ t('resetPassword.success') }}
      </q-banner>

      <q-btn
        v-if="!success"
        type="submit"
        :label="t('resetPassword.reset')"
        color="primary"
        class="full-width"
        :loading="loading"
        unelevated
      />

      <q-btn
        v-if="success"
        :label="t('resetPassword.goToLogin')"
        color="primary"
        class="full-width"
        unelevated
        :to="{ name: 'login' }"
      />
    </q-form>
  </EcAuthPage>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import EcAuthPage from '@sj-tech-sweden/ui/vue/EcAuthPage.vue'

import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()
const route = useRoute()
const { t } = useI18n()

const newPassword = ref('')
const confirmPassword = ref('')
const showPw = ref(false)
const loading = ref(false)
const error = ref('')
const success = ref(false)
const companyName = ref('Stockwire Rental')

const token = route.params.token

async function submit() {
  if (newPassword.value !== confirmPassword.value) {
    error.value = t('resetPassword.passwordMismatch')
    return
  }
  error.value = ''
  loading.value = true
  try {
    await authStore.resetPassword(token, newPassword.value)
    success.value = true
  } catch (e) {
    error.value = e?.response?.data?.detail || t('resetPassword.failed')
  } finally {
    loading.value = false
  }
}
</script>

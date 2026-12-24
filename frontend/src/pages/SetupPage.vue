<template>
  <EcAuthPage :title="t('app.name')">
    <template #subtitle>
      <strong>{{ t('setup.title') }}</strong><br>
      {{ t('setup.subtitle') }}
    </template>
    <q-form @submit.prevent="submit">
      <q-input
        v-model="fullName"
        :label="t('profile.fullName')"
        outlined
        dense
        class="q-mb-sm"
        autocomplete="name"
        :rules="[v => !!v || t('login.required')]"
      />
      <q-input
        v-model="email"
        :label="t('profile.email')"
        type="email"
        outlined
        dense
        class="q-mb-sm"
        autocomplete="email"
        :rules="[v => !!v || t('login.required')]"
      />
      <q-input
        v-model="password"
        :label="t('login.password')"
        :type="showPw ? 'text' : 'password'"
        outlined
        dense
        class="q-mb-sm"
        autocomplete="new-password"
        maxlength="72"
        :rules="[v => v.length >= 8 || t('setup.minLength'), v => (v || '').length <= 72 || t('setup.maxLength')]"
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
        v-model="confirm"
        :label="t('setup.confirmPassword')"
        :type="showPw ? 'text' : 'password'"
        outlined
        dense
        class="q-mb-md"
        autocomplete="new-password"
        maxlength="72"
        :rules="[v => v === password || t('setup.passwordMismatch')]"
      />

      <q-banner v-if="error" class="bg-negative text-white q-mb-md rounded-borders" dense>
        {{ error }}
      </q-banner>

      <div v-if="alreadySetup">
        <q-banner class="bg-info text-white q-mb-md rounded-borders" dense>
          {{ t('setup.alreadySetup') }}
        </q-banner>
        <q-btn :label="t('setup.goToLogin')" color="primary" class="full-width" @click="() => router.push('/login')" />
      </div>
      <div v-else>
        <q-btn
          type="submit"
          :label="t('setup.createAdmin')"
          color="primary"
          class="full-width"
          :loading="loading"
          unelevated
        />
        <SetupFromBackup class="q-mt-md" />
      </div>
    </q-form>
  </EcAuthPage>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import EcAuthPage from '@sj-tech-sweden/ui/vue/EcAuthPage.vue'

import SetupFromBackup from '../components/SetupFromBackup.vue'
import { useAuthStore } from '../stores/auth'

const authStore = useAuthStore()
const router = useRouter()
const { t } = useI18n()

const fullName = ref('')
const email = ref('')
const password = ref('')
const confirm = ref('')
const showPw = ref(false)
const loading = ref(false)
const error = ref('')
const alreadySetup = ref(false)

onMounted(async () => {
  try {
    const setupNeeded = await authStore.checkBootstrap()
    if (!setupNeeded) {
      alreadySetup.value = true
    }
  } catch (e) {
    // ignore bootstrap check errors; allow submit to show errors
  }
})

async function submit() {
  error.value = ''
  loading.value = true
  try {
    await authStore.setup(email.value, password.value, fullName.value)
    router.push('/first-start')
  } catch (e) {
    error.value = e?.response?.data?.detail || t('setup.failed')
  } finally {
    loading.value = false
  }
}
</script>

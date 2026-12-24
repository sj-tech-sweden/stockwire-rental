<template>
  <EcAuthPage
    :title="companyLogo ? '' : companyName"
    :subtitle="t('login.subtitle')"
    :logo="companyLogo"
    :logo-alt="companyName"
  >
    <q-select
      v-model="selectedLocale"
      :options="localeOptions"
      emit-value
      map-options
      dense
      outlined
      :label="t('app.language.label')"
      class="q-mb-md"
      @update:model-value="onLocaleChange"
    />

    <q-form @submit.prevent="submit">
      <q-input
        v-model="email"
        :label="t('login.email')"
        type="text"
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
        class="q-mb-md"
        autocomplete="current-password"
        :rules="[v => !!v || t('login.required')]"
      >
        <template #append>
          <q-icon
            :name="showPw ? 'visibility_off' : 'visibility'"
            class="cursor-pointer"
            @click="showPw = !showPw"
          />
        </template>
      </q-input>

      <EcBanner v-if="error" tone="danger" :text="error" class="q-mb-md" />

      <q-btn
        type="submit"
        :label="t('login.signIn')"
        color="primary"
        class="full-width"
        :loading="loading"
        unelevated
      />

      <div class="text-center q-mt-sm">
        <q-btn
          :label="t('login.forgotPassword')"
          color="grey-7"
          flat
          dense
          size="sm"
          :to="{ name: 'forgot-password' }"
        />
      </div>
    </q-form>

    <q-separator v-if="ssoProviders.length" class="q-my-md" />

    <div v-if="ssoProviders.length" class="q-gutter-sm">
      <div class="text-caption ec-text-muted q-mb-xs">{{ t('login.sso') }}</div>
      <q-btn
        v-for="provider in ssoProviders"
        :key="`${provider.kind}-${provider.provider}`"
        :label="t('login.continueWith', { provider: provider.display_name })"
        color="grey-8"
        text-color="white"
        class="full-width"
        unelevated
        :loading="ssoLoading"
        @click="startSso(provider)"
      />
    </div>
  </EcAuthPage>
</template>

<script setup>
import axios from 'axios'
import { useQuasar } from 'quasar'
import { computed, ref } from 'vue'
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import EcAuthPage from '@sj-tech-sweden/ui/vue/EcAuthPage.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'

import { useAuthStore } from '../stores/auth'
import { resolveLoginLocale, setLocale, setUserLocalePreference } from '../i18n'
import { pickCompanyLogo } from '../utils/company-logo'
import { newScanId } from '../utils/packing'
import { getApiBaseUrl } from '../utils/runtime-config'

const authStore = useAuthStore()
const router = useRouter()
const route = useRoute()
const { t } = useI18n()
const $q = useQuasar()

const email = ref('')
const password = ref('')
const showPw = ref(false)
const loading = ref(false)
const ssoLoading = ref(false)
const error = ref('')
const ssoProviders = ref([])
const companyName = ref('Stockwire Rental')
const companyProfile = ref(null)
// The logo's address is relative to the API.
const companyLogo = computed(() => {
  const logo = pickCompanyLogo(companyProfile.value, $q.dark.isActive, true)
  if (!logo || /^(https?:|data:|blob:)/i.test(logo)) return logo
  return `${apiBaseUrl}${logo.startsWith('/') ? '' : '/'}${logo}`
})
const selectedLocale = ref('en')

const localeOptions = computed(() => [
  { label: t('app.language.english'), value: 'en' },
  { label: t('app.language.swedish'), value: 'sv' },
])

const apiBaseUrl = getApiBaseUrl()

async function loadPublicBranding() {
  try {
    const { data } = await axios.get(`${apiBaseUrl}/api/v1/storage/public/company-profile`, { timeout: 8000 })
    companyName.value = String(data?.company_name || '').trim() || 'Stockwire Rental'
    selectedLocale.value = setLocale(resolveLoginLocale(data?.default_language))
    companyProfile.value = data
  } catch {
    companyName.value = 'Stockwire Rental'
    companyProfile.value = null
    selectedLocale.value = setLocale(resolveLoginLocale('en'))
  }
}

function onLocaleChange(value) {
  selectedLocale.value = setLocale(value)
}

onMounted(async () => {
  await loadPublicBranding()

  if (route.query.reason === 'expired') {
    error.value = t('login.sessionExpired')
  }
  if (route.query.reason === 'restored') {
    error.value = t('login.restored')
  }
  if (route.query.reason === 'saml_error') {
    try {
      const detail = atob(String(route.query.detail || ''))
      error.value = detail || t('login.samlFailed')
    } catch {
      error.value = t('login.samlFailed')
    }
  }

  // SAML ACS browser endpoint redirects back with tokens in the URL fragment.
  const fragment = window.location.hash
  if (fragment && fragment.includes('access_token=')) {
    const params = new URLSearchParams(fragment.replace(/^#/, ''))
    const accessToken = params.get('access_token')
    const refreshToken = params.get('refresh_token')
    if (accessToken) {
      authStore._setSession({
        access_token: accessToken,
        refresh_token: refreshToken,
        user: null,
      })
      try {
        await authStore.fetchMe()
      } catch {
        // fetchMe failed but we keep the token; the app will handle auth on the next route
      }
      const redirect = resolveRedirect()
      sessionStorage.removeItem('sw_login_redirect')
      router.replace(redirect)
      return
    }
  }

  try {
    ssoProviders.value = await authStore.fetchSsoProviders()
  } catch {
    ssoProviders.value = []
  }

  const oidcProvider = String(route.query.oidc_provider || '').trim()
  const code = String(route.query.code || '').trim()
  const oidcState = String(route.query.state || '').trim()
  if (oidcProvider && code) {
    await completeOidcLogin(oidcProvider, code, oidcState)
  }

  const samlProvider = String(route.query.saml_provider || '').trim()
  const samlResponse = String(route.query.saml_response || '').trim()
  if (samlProvider && samlResponse) {
    await completeSamlLogin(samlProvider, samlResponse)
  }
})

function resolveRedirect() {
  return route.query.redirect ||
    sessionStorage.getItem('sw_login_redirect') ||
    '/'
}

async function submit() {
  error.value = ''
  loading.value = true
  try {
    await authStore.login(email.value, password.value)
    setUserLocalePreference(authStore.me?.id || null, selectedLocale.value)
    const redirect = resolveRedirect()
    sessionStorage.removeItem('sw_login_redirect')
    router.push(redirect)
  } catch (e) {
    error.value = e?.response?.data?.detail || t('login.loginFailed')
  } finally {
    loading.value = false
  }
}

function callbackRedirectUri(provider) {
  const origin = window.location.origin
  return `${origin}/login?oidc_provider=${encodeURIComponent(provider)}`
}

function escapeXml(value) {
  if (value == null) return ''
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;')
}

async function completeOidcLogin(provider, code, state) {
  error.value = ''
  ssoLoading.value = true
  try {
    await authStore.oidcExchange(provider, code, callbackRedirectUri(provider), state)
    const redirect = resolveRedirect()
    sessionStorage.removeItem('sw_login_redirect')
    router.replace(redirect)
  } catch (e) {
    error.value = e?.response?.data?.detail || t('login.oidcFailed')
  } finally {
    ssoLoading.value = false
  }
}

async function completeSamlLogin(provider, samlResponse) {
  error.value = ''
  ssoLoading.value = true
  try {
    await authStore.samlLogin(provider, samlResponse)
    const redirect = resolveRedirect()
    sessionStorage.removeItem('sw_login_redirect')
    router.replace(redirect)
  } catch (e) {
    error.value = e?.response?.data?.detail || t('login.samlFailed')
  } finally {
    ssoLoading.value = false
  }
}

async function startSso(provider) {
  if (!provider) return
  error.value = ''
  ssoLoading.value = true
  try {
    if (provider.kind === 'oidc') {
      const redirectUri = callbackRedirectUri(provider.provider)
      const url = await authStore.getOidcAuthorizeUrl(provider.provider, redirectUri)
      if (!url) throw new Error('Missing authorize URL')
      window.location.assign(url)
      return
    }
    if (provider.kind === 'saml') {
      const samlConfig = await authStore.fetchSamlProviderConfig(provider.provider)
      if (!samlConfig?.idp_sso_url) throw new Error('Missing SAML IdP SSO URL')
      if (!samlConfig?.sp_entity_id) throw new Error('Missing SAML SP entity ID')
      if (!samlConfig?.acs_url) throw new Error('Missing SAML ACS URL')

      // Build a proper SAML 2.0 AuthnRequest and POST it to the IdP.
      // Using HTTP-POST avoids deflate/URL-encoding complexities required by HTTP-Redirect.
      const requestId = '_' + newScanId()
      const issueInstant = new Date().toISOString()
      const authnRequestXml = `<?xml version="1.0" encoding="UTF-8"?>
<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol"
                    xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion"
                    ID="${requestId}"
                    Version="2.0"
                    IssueInstant="${issueInstant}"
                    Destination="${escapeXml(samlConfig.idp_sso_url)}"
                    ProtocolBinding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
                    AssertionConsumerServiceURL="${escapeXml(samlConfig.acs_url)}">
  <saml:Issuer>${escapeXml(samlConfig.sp_entity_id)}</saml:Issuer>
  <samlp:NameIDPolicy Format="urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress" AllowCreate="true"/>
</samlp:AuthnRequest>`

      const redirect = resolveRedirect()
      const relayState = btoa(JSON.stringify({ provider: provider.provider, redirect }))
      const samlRequestB64 = btoa(unescape(encodeURIComponent(authnRequestXml)))

      const form = document.createElement('form')
      form.method = 'POST'
      form.action = samlConfig.idp_sso_url
      form.style.display = 'none'

      function addField(name, value) {
        const input = document.createElement('input')
        input.type = 'hidden'
        input.name = name
        input.value = value
        form.appendChild(input)
      }

      addField('SAMLRequest', samlRequestB64)
      addField('RelayState', relayState)

      document.body.appendChild(form)
      form.submit()
      document.body.removeChild(form)
      return
    }
    error.value = 'SAML provider is configured. Start from your IdP app and pass saml_response to /login query.'
  } catch (e) {
    error.value = e?.response?.data?.detail || t('login.ssoStartFailed')
  } finally {
    ssoLoading.value = false
  }
}
</script>

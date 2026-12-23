<template>
  <q-page class="q-pa-md ec-page">
    <div class="first-start">
      <div class="ec-page-title">{{ t('firstStart.title') }}</div>
      <div class="text-body2 ec-text-muted q-mb-md">{{ t('firstStart.intro') }}</div>

      <q-banner v-if="!online" dense class="bg-warning text-black rounded-borders q-mb-md">
        {{ t('firstStart.offline') }}
      </q-banner>
      <q-banner v-if="loadFailed" dense class="bg-negative text-white rounded-borders q-mb-md">
        {{ t('firstStart.loadFailed') }}
        <template #action>
          <q-btn flat :label="t('app.actions.refresh')" @click="start" />
        </template>
      </q-banner>

      <template v-if="current">
        <!-- keep-alive: going back must not lose what was typed. -->
        <q-stepper
          v-model="current"
          flat
          keep-alive
          animated
          class="ec-card"
          :contracted="$q.screen.lt.md"
          done-color="positive"
          active-color="primary"
        >
          <q-step
            v-for="step in GUIDE_STEPS"
            :key="step.key"
            :name="step.key"
            :title="t(`firstStart.steps.${step.key}`)"
            :icon="step.icon"
            :done="store.steps[step.key] === 'done'"
          >
            <SettingsCompanyTab v-if="step.key === 'company'" :ref="setStepRef(step.key)" guide @language="useLanguage" />
            <SettingsModulesTab v-else-if="step.key === 'modules'" />
            <FirstStartCategories v-else-if="step.key === 'categories'" :ref="setStepRef(step.key)" />
            <template v-else-if="step.key === 'email'">
              <div class="text-body2 q-mb-md">{{ t('firstStart.emailIntro') }}</div>
              <SettingsEmailTab :ref="setStepRef(step.key)" />
            </template>
            <UserInvitations v-else :ref="setStepRef(step.key)">
              <q-banner v-if="ssoCreatesUsers" dense class="ec-card--inset rounded-borders q-mb-md">
                {{ t('firstStart.ssoHint') }}
              </q-banner>
            </UserInvitations>
          </q-step>

          <q-step name="summary" :title="t('firstStart.steps.summary')" icon="flag">
            <div class="ec-card-title q-mb-sm">{{ t('firstStart.summary.title') }}</div>
            <q-list separator class="q-mb-md">
              <q-item v-for="step in GUIDE_STEPS" :key="step.key" :data-test="`summary-${step.key}`">
                <q-item-section avatar>
                  <q-icon
                    :name="store.steps[step.key] === 'done' ? 'check_circle' : 'radio_button_unchecked'"
                    :color="store.steps[step.key] === 'done' ? 'positive' : 'grey'"
                  />
                </q-item-section>
                <q-item-section>
                  <q-item-label>{{ t(`firstStart.steps.${step.key}`) }}</q-item-label>
                  <q-item-label caption>
                    {{ store.steps[step.key] === 'done' ? t('firstStart.summary.done') : t('firstStart.summary.skipped') }}
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <q-btn
                    flat dense no-caps color="primary"
                    :label="store.steps[step.key] === 'done' ? t('app.actions.edit') : t('firstStart.summary.doNow')"
                    @click="openFromSummary(step.key)"
                  />
                </q-item-section>
              </q-item>
            </q-list>

            <div class="ec-card-title q-mb-sm">{{ t('firstStart.next.title') }}</div>
            <q-list separator>
              <q-item clickable to="/inventory?tab=products">
                <q-item-section avatar><q-icon name="inventory_2" color="primary" /></q-item-section>
                <q-item-section>
                  <q-item-label>{{ t('firstStart.next.products') }}</q-item-label>
                  <q-item-label caption>{{ t('firstStart.next.productsHint') }}</q-item-label>
                </q-item-section>
              </q-item>
              <q-item clickable to="/inventory?tab=locations">
                <q-item-section avatar><q-icon name="warehouse" color="primary" /></q-item-section>
                <q-item-section>
                  <q-item-label>{{ t('firstStart.next.locations') }}</q-item-label>
                  <q-item-label caption>{{ t('firstStart.next.locationsHint') }}</q-item-label>
                </q-item-section>
              </q-item>
              <q-item v-if="!isHttps" clickable tag="a" :href="HTTPS_GUIDE" target="_blank" rel="noopener">
                <q-item-section avatar><q-icon name="lock" color="primary" /></q-item-section>
                <q-item-section>
                  <q-item-label>{{ t('firstStart.next.https') }}</q-item-label>
                  <q-item-label caption>{{ t('firstStart.next.httpsHint') }}</q-item-label>
                </q-item-section>
              </q-item>
            </q-list>
          </q-step>

          <template #navigation>
            <q-stepper-navigation class="row items-center q-gutter-sm">
              <q-btn v-if="index > 0 || fromSummary" flat no-caps color="primary" :label="t('common.back')" :disable="saving" @click="back" />
              <q-space />
              <template v-if="current === 'summary'">
                <q-btn unelevated no-caps color="primary" :label="t('firstStart.finish')" to="/" data-test="finish" />
              </template>
              <template v-else>
                <q-btn flat no-caps color="primary" :label="t('firstStart.skip')" :disable="saving || !online" data-test="skip" @click="skip" />
                <q-btn unelevated no-caps color="primary" :label="t('firstStart.saveNext')" :loading="saving" :disable="!online" data-test="next" @click="next" />
              </template>
            </q-stepper-navigation>
          </template>
        </q-stepper>
      </template>
      <q-inner-loading :showing="!current && !loadFailed" />
    </div>
  </q-page>
</template>

<script setup>
// The first start guide: takes a new admin through the settings a new install needs. The steps are
// the same components as in Settings, so the two stay alike.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'

import FirstStartCategories from '../components/FirstStartCategories.vue'
import UserInvitations from '../components/UserInvitations.vue'
import SettingsCompanyTab from '../components/settings/SettingsCompanyTab.vue'
import SettingsEmailTab from '../components/settings/SettingsEmailTab.vue'
import SettingsModulesTab from '../components/settings/SettingsModulesTab.vue'
import { setLocale, setUserLocalePreference } from '../i18n'
import { useAuthStore } from '../stores/auth'
import { useFirstStartStore } from '../stores/firstStart'
import { useSettingsStore } from '../stores/settings'
import { GUIDE_STEPS } from '../utils/first-start'

const HTTPS_GUIDE = 'https://github.com/sj-tech-sweden/stockwire-rental/blob/main/docs/HTTPS.md'

const $q = useQuasar()
const { t, locale } = useI18n()
const authStore = useAuthStore()
const settingsStore = useSettingsStore()
const store = useFirstStartStore()

const keys = [...GUIDE_STEPS.map(step => step.key), 'summary']
const current = ref(null)
const index = computed(() => keys.indexOf(current.value))
// A step opened from the summary leads back to it, not through the rest of the guide again.
const fromSummary = ref(false)
const saving = ref(false)
const loadFailed = ref(false)
const online = ref(navigator.onLine)
const isHttps = window.location.protocol === 'https:'
const ssoCreatesUsers = computed(() => settingsStore.authSsoSettings.enabled && settingsStore.authSsoSettings.auto_create_users)

const stepRefs = {}
const setStepRef = key => (component) => {
  if (component) stepRefs[key] = component
}

// The company's language is also the language the admin wants to read the rest of the guide in.
function useLanguage(language) {
  setUserLocalePreference(authStore.me?.id, language)
  setLocale(language)
}

async function finishStep(status) {
  await store.setStep(current.value, status)
  current.value = fromSummary.value ? 'summary' : keys[index.value + 1]
  fromSummary.value = false
  window.scrollTo?.(0, 0)
}

function openFromSummary(key) {
  fromSummary.value = true
  current.value = key
}

function back() {
  current.value = fromSummary.value ? 'summary' : keys[index.value - 1]
  fromSummary.value = false
}

async function run(action) {
  saving.value = true
  try {
    await action()
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
  } finally {
    saving.value = false
  }
}

const next = () => run(async () => {
  const step = stepRefs[current.value]
  // A step says 'skipped' when nothing was filled in, and false when it can't be left yet.
  const status = step ? await step.saveStep() : 'done'
  if (status) await finishStep(status)
})

const skip = () => run(() => finishStep('skipped'))

async function start() {
  loadFailed.value = false
  try {
    await Promise.all([store.fetch(), settingsStore.fetchCompanyProfile()])
    const profile = settingsStore.companyProfile
    const language = String(locale.value).split(/[-_]/)[0]
    // A new install where nobody has chosen a language yet: suggest the one the admin reads this in.
    if (!store.hidden && !store.steps.company && !profile.company_name && profile.default_language !== language) {
      await settingsStore.updateCompanyProfile({ ...profile, default_language: language })
    }
    current.value = store.nextStep || 'summary'
  } catch {
    loadFailed.value = true
  }
  // Only for a hint and for knowing whether there are colleagues already.
  authStore.fetchUsers().catch(() => {})
  settingsStore.fetchAuthSsoSettings().catch(() => {})
}

const updateOnline = () => { online.value = navigator.onLine }

onMounted(() => {
  window.addEventListener('online', updateOnline)
  window.addEventListener('offline', updateOnline)
  void start()
})
onBeforeUnmount(() => {
  window.removeEventListener('online', updateOnline)
  window.removeEventListener('offline', updateOnline)
})
</script>

<style scoped>
.first-start {
  max-width: 1000px;
  margin: 0 auto;
}
</style>

<template>
  <q-card class="ec-card q-pa-md">
    <div class="row items-center q-gutter-sm">
      <div class="text-subtitle1">{{ t('settings.company.title') }}</div>
      <q-space />
      <AutoSaveStatus :session-key="companyProfileAuto.key.value" />
      <UndoRedoBar :session-key="companyProfileAuto.key.value" @undo="requestProfileUndo" @redo="requestProfileRedo" @history="companyHistoryOpen = true" />
    </div>
    <div class="text-caption ec-text-muted q-mb-md">{{ t('settings.company.description') }}</div>

    <div class="text-subtitle2 q-mb-sm">{{ t('settings.company.branding') }}</div>
    <div class="row q-col-gutter-sm q-mb-sm">
      <div class="col-12 col-md-3">
        <q-select
          v-model="companyProfileDraft.default_language"
          v-on="companyProfileAuto.discrete('default_language')"
          @update:model-value="emit('language', $event)"
          :options="languageOptions"
          :label="t('settings.company.defaultLanguage')"
          outlined
          dense
          emit-value
          map-options
        />
      </div>
      <div class="col-12 col-md-6">
        <q-input v-model="companyProfileDraft.company_name" v-on="companyProfileAuto.typed('company_name')" :label="t('settings.company.companyName')" outlined dense />
      </div>
      <div class="col-12 col-md-3">
        <q-select
          v-model="companyProfileDraft.currency"
          v-on="companyProfileAuto.discrete('currency')"
          :options="companyCurrencyOptions"
          :label="t('settings.company.currencyIso')"
          outlined
          dense
          emit-value
          map-options
          use-input
          fill-input
          hide-selected
          input-debounce="0"
          @filter="filterCompanyCurrencyOptions"
        />
      </div>
      <div class="col-12 col-md-3">
        <q-input v-model="companyProfileDraft.vat_number" v-on="companyProfileAuto.typed('vat_number')" :label="t('settings.company.vatNumber')" outlined dense />
      </div>
      <div v-if="!guide" class="col-12 col-md-6">
        <div class="text-caption ec-text-muted">{{ t('settings.company.logoHint') }}</div>
      </div>
      <div class="col-12">
        <div class="text-caption ec-text-muted">{{ t('settings.company.defaultLanguageHint') }}</div>
      </div>
    </div>

    <div class="row q-col-gutter-md q-mb-sm">
      <div v-for="slot in shownLogoSlots" :key="slot.key" class="col-12 col-md-6">
        <q-card flat bordered class="q-pa-sm">
          <div class="text-subtitle2">{{ slot.label }}</div>
          <div class="text-caption ec-text-muted q-mb-sm">{{ guide ? t('firstStart.logoHint') : slot.hint }}</div>
          <div v-if="!guide" class="row q-gutter-xs q-mb-sm">
            <q-chip v-for="usage in slot.usage" :key="`${slot.key}-${usage}`" dense color="blue-1" text-color="blue-10">
              {{ usage }}
            </q-chip>
          </div>
          <q-file
            v-model="companyLogoFiles[slot.key]"
            :label="`${t('settings.company.upload')} ${slot.label}`"
            outlined
            dense
            clearable
            accept="image/*"
          />
          <div class="row items-center q-gutter-sm q-mt-sm">
            <q-btn
              color="primary"
              icon="upload"
              :label="t('settings.company.upload')"
              unelevated
              :disable="!companyLogoFiles[slot.key]"
              :loading="companyLogoUploading[slot.key]"
              @click="uploadCompanyLogo(slot.key)"
            />
            <q-btn flat color="negative" :label="t('scan.clear')" @click="clearCompanyLogoSlot(slot.key)" />
          </div>
          <div v-if="currentCompanyLogoPreviewUrl(slot)" class="q-mt-sm">
            <div class="text-caption ec-text-muted q-mb-xs">{{ t('settings.company.currentLogo') }}</div>
            <q-img :src="currentCompanyLogoPreviewUrl(slot)" style="width: 180px; height: 92px" fit="contain" :alt="slot.label" />
          </div>
        </q-card>
      </div>
    </div>

    <div v-if="!guide" class="row items-center q-gutter-sm q-mb-sm">
      <q-btn color="positive" icon="save" :label="t('settings.company.save')" unelevated @click="saveCompanyProfile" />
    </div>

    <q-separator class="q-my-md" />

    <div class="text-subtitle2 q-mb-sm">{{ t('settings.company.addressContact') }}</div>
    <div class="row q-col-gutter-sm">
      <div class="col-12 col-md-6"><q-input v-model="companyProfileDraft.address_line1" v-on="companyProfileAuto.typed('address_line1')" :label="t('settings.company.addressLine1')" outlined dense /></div>
      <div class="col-12 col-md-6"><q-input v-model="companyProfileDraft.address_line2" v-on="companyProfileAuto.typed('address_line2')" :label="t('settings.company.addressLine2')" outlined dense /></div>
      <div class="col-12 col-md-3"><q-input v-model="companyProfileDraft.postal_code" v-on="companyProfileAuto.typed('postal_code')" :label="t('settings.company.postalCode')" outlined dense /></div>
      <div class="col-12 col-md-3"><q-input v-model="companyProfileDraft.city" v-on="companyProfileAuto.typed('city')" :label="t('settings.company.city')" outlined dense /></div>
      <div class="col-12 col-md-3"><q-select v-model="companyProfileDraft.country" v-on="companyProfileAuto.discrete('country')" :options="COUNTRIES" :label="t('settings.company.country')" outlined dense clearable emit-value map-options /></div>
      <div class="col-12 col-md-3"><q-select v-model="companyProfileDraft.default_country" v-on="companyProfileAuto.discrete('default_country')" :options="COUNTRIES" :label="t('settings.company.defaultCountry')" outlined dense clearable emit-value map-options /></div>
      <div class="col-12 col-md-3"><q-input v-model="companyProfileDraft.contact_phone" v-on="companyProfileAuto.typed('contact_phone')" :label="t('settings.company.phone')" outlined dense /></div>
      <div class="col-12 col-md-6"><q-input v-model="companyProfileDraft.contact_email" v-on="companyProfileAuto.typed('contact_email')" :label="t('settings.company.contactEmail')" type="email" outlined dense /></div>
      <div class="col-12 col-md-6"><q-input v-model="companyProfileDraft.website" v-on="companyProfileAuto.typed('website')" :label="t('settings.company.website')" outlined dense /></div>
    </div>

    <div v-if="!guide" class="row q-mt-md">
      <q-btn color="positive" icon="save" :label="t('settings.company.save')" unelevated @click="saveCompanyProfile" />
    </div>
  </q-card>
  <HistoryPanel v-model="companyHistoryOpen" :session-key="companyProfileAuto.key.value" @undo="requestProfileUndo" @redo="requestProfileRedo" />
  <UndoConfirmDialog v-model="profileUndoDialogOpen" :entry="pendingProfileUndo" direction="undo" @cancel="pendingProfileUndo = null" @confirm="confirmProfileUndo" />
  <UndoConfirmDialog v-model="profileRedoDialogOpen" :entry="pendingProfileRedo" direction="redo" @cancel="pendingProfileRedo = null" @confirm="confirmProfileRedo" />
</template>

<script setup>
// Settings > Company: the company profile, logos and its change history.
import { computed, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useSettingsStore } from '../../stores/settings'
import { useAutoSaveForm } from '../../composables/useAutoSaveForm'
import { changeSummary } from '../../services/autosave/meta'
import AutoSaveStatus from '../AutoSaveStatus.vue'
import UndoRedoBar from '../UndoRedoBar.vue'
import HistoryPanel from '../HistoryPanel.vue'
import UndoConfirmDialog from '../UndoConfirmDialog.vue'
import {
  CURRENCY_OPTIONS,
  currencyOptionFor,
  filterCurrencyOptions,
  normalizeCurrencyCode,
} from '../../constants/currencies'
import { COUNTRIES } from '../../constants/countries'
import { getApiBaseUrl } from '../../utils/runtime-config'

const apiBaseUrl = getApiBaseUrl()

// In the first start guide: one logo, and no save buttons because the guide saves when moving on.
const props = defineProps({ guide: Boolean })
const emit = defineEmits(['language'])

const $q = useQuasar()
const { t } = useI18n()

const settingsStore = useSettingsStore()

const companyProfileDraft = ref({
  company_name: '',
  default_language: 'en',
  logo_file_id: null,
  logo_url: null,
  logo_light_wide_file_id: null,
  logo_light_wide_url: null,
  logo_light_small_file_id: null,
  logo_light_small_url: null,
  logo_dark_wide_file_id: null,
  logo_dark_wide_url: null,
  logo_dark_small_file_id: null,
  logo_dark_small_url: null,
  currency: 'SEK',
  vat_number: '',
  address_line1: '',
  address_line2: '',
  postal_code: '',
  city: '',
  country: '',
  default_country: '',
  contact_email: '',
  contact_phone: '',
  website: '',
})

const profileBaseline = ref({})
const companyHistoryOpen = ref(false)
const profileUndoDialogOpen = ref(false)
const profileRedoDialogOpen = ref(false)
const pendingProfileUndo = ref(null)
const pendingProfileRedo = ref(null)

const companyProfileAuto = useAutoSaveForm({
  entityType: 'company_profile',
  entityId: 1,
  baseline: () => profileBaseline.value,
  summary: (patch) => changeSummary(t, patch),
  sideEffects: () => [],
  save: (patch, meta) => settingsStore.updateCompanyProfile({ ...companyProfileDraft.value, ...patch }, { meta }),
  accept: (patch) => {
    profileBaseline.value = { ...profileBaseline.value, ...patch }
    companyProfileDraft.value = { ...companyProfileDraft.value, ...patch }
  },
  applyPatch: (patch) => { companyProfileDraft.value = { ...companyProfileDraft.value, ...patch } },
})

function requestProfileUndo(entry) {
  if (!entry) return
  pendingProfileUndo.value = entry
  profileUndoDialogOpen.value = true
}

function requestProfileRedo(entry) {
  if (!entry) return
  pendingProfileRedo.value = entry
  profileRedoDialogOpen.value = true
}

async function confirmProfileUndo() {
  const entry = pendingProfileUndo.value
  profileUndoDialogOpen.value = false
  pendingProfileUndo.value = null
  if (!entry) return
  const result = await companyProfileAuto.undo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.error })
}

async function confirmProfileRedo() {
  const entry = pendingProfileRedo.value
  profileRedoDialogOpen.value = false
  pendingProfileRedo.value = null
  if (!entry) return
  const result = await companyProfileAuto.redo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.error })
}

const companyLogoSlots = computed(() => [
  {
    key: 'default',
    label: t('labels.logoDefault'),
    hint: t('settings.company.logoDefaultHint'),
    usage: [t('settings.company.fallback'), t('settings.company.legacyPages')],
    publicVariant: 'default',
    fileIdField: 'logo_file_id',
    urlField: 'logo_url',
    category: 'logo',
  },
  {
    key: 'lightWide',
    label: t('labels.logoLightWide'),
    hint: t('settings.company.logoLightWideHint'),
    usage: [t('settings.company.authPage')],
    publicVariant: 'light-wide',
    fileIdField: 'logo_light_wide_file_id',
    urlField: 'logo_light_wide_url',
    category: 'logo-light-wide',
  },
  {
    key: 'lightSmall',
    label: t('labels.logoLightSmall'),
    hint: t('settings.company.logoLightSmallHint'),
    usage: [t('settings.company.headerInDarkMode')],
    publicVariant: 'light-small',
    fileIdField: 'logo_light_small_file_id',
    urlField: 'logo_light_small_url',
    category: 'logo-light-small',
  },
  {
    key: 'darkWide',
    label: t('labels.logoDarkWide'),
    hint: t('settings.company.logoDarkWideHint'),
    usage: [t('app.general.labels'), t('settings.company.legacyPages')],
    publicVariant: 'dark-wide',
    fileIdField: 'logo_dark_wide_file_id',
    urlField: 'logo_dark_wide_url',
    category: 'logo-dark-wide',
  },
  {
    key: 'darkSmall',
    label: t('labels.logoDarkSmall'),
    hint: t('settings.company.logoDarkSmallHint'),
    usage: [t('settings.company.headerInLightMode')],
    publicVariant: 'dark-small',
    fileIdField: 'logo_dark_small_file_id',
    urlField: 'logo_dark_small_url',
    category: 'logo-dark-small',
  },
])
const shownLogoSlots = computed(() => props.guide ? companyLogoSlots.value.slice(0, 1) : companyLogoSlots.value)
const companyLogoSlotByKey = computed(() => Object.fromEntries(companyLogoSlots.value.map(slot => [slot.key, slot]))
)
const companyLogoFiles = ref({
  default: null,
  lightWide: null,
  lightSmall: null,
  darkWide: null,
  darkSmall: null,
})
const companyLogoUploading = ref({
  default: false,
  lightWide: false,
  lightSmall: false,
  darkWide: false,
  darkSmall: false,
})
const languageOptions = computed(() => [
  { label: t('app.language.english'), value: 'en' },
  { label: t('app.language.swedish'), value: 'sv' },
])
const companyCurrencyOptions = ref([...CURRENCY_OPTIONS])

function ensureCompanyCurrencyOption(value) {
  const option = currencyOptionFor(value)
  if (!companyCurrencyOptions.value.some(item => item.value === option.value)) {
    companyCurrencyOptions.value = [...companyCurrencyOptions.value, option]
  }
}

function filterCompanyCurrencyOptions(val, update) {
  update(() => {
    companyCurrencyOptions.value = filterCurrencyOptions(CURRENCY_OPTIONS, val)
    ensureCompanyCurrencyOption(companyProfileDraft.value.currency)
  })
}

function applyCompanyProfileDraft(profile) {
  companyProfileDraft.value = {
    company_name: String(profile?.company_name || '').trim(),
    default_language: ['en', 'sv'].includes(String(profile?.default_language || '').trim().toLowerCase())
      ? String(profile?.default_language || '').trim().toLowerCase()
      : 'en',
    logo_file_id: Number(profile?.logo_file_id || 0) || null,
    logo_url: String(profile?.logo_url || '').trim() || null,
    logo_light_wide_file_id: Number(profile?.logo_light_wide_file_id || 0) || null,
    logo_light_wide_url: String(profile?.logo_light_wide_url || '').trim() || null,
    logo_light_small_file_id: Number(profile?.logo_light_small_file_id || 0) || null,
    logo_light_small_url: String(profile?.logo_light_small_url || '').trim() || null,
    logo_dark_wide_file_id: Number(profile?.logo_dark_wide_file_id || 0) || null,
    logo_dark_wide_url: String(profile?.logo_dark_wide_url || '').trim() || null,
    logo_dark_small_file_id: Number(profile?.logo_dark_small_file_id || 0) || null,
    logo_dark_small_url: String(profile?.logo_dark_small_url || '').trim() || null,
    currency: normalizeCurrencyCode(profile?.currency, 'SEK'),
    vat_number: String(profile?.vat_number || '').trim(),
    address_line1: String(profile?.address_line1 || '').trim(),
    address_line2: String(profile?.address_line2 || '').trim(),
    postal_code: String(profile?.postal_code || '').trim(),
    city: String(profile?.city || '').trim(),
    country: String(profile?.country || '').trim(),
    default_country: String(profile?.default_country || '').trim(),
    contact_email: String(profile?.contact_email || '').trim(),
    contact_phone: String(profile?.contact_phone || '').trim(),
    website: String(profile?.website || '').trim(),
  }
  profileBaseline.value = { ...companyProfileDraft.value }
  ensureCompanyCurrencyOption(companyProfileDraft.value.currency)
}

async function uploadCompanyLogo(slotKey) {
  const slot = companyLogoSlotByKey.value[slotKey]
  if (!slot) return
  const file = companyLogoFiles.value[slotKey]
  if (!file) {
    $q.notify({ type: 'warning', message: t('settings.company.selectLogoFirst') })
    return
  }

  companyLogoUploading.value[slotKey] = true
  try {
    const uploaded = await settingsStore.uploadStorageFile({
      file,
      entityType: 'company',
      category: slot.category,
    })
    companyProfileDraft.value[slot.fileIdField] = Number(uploaded?.id || 0) || null
    companyProfileDraft.value[slot.urlField] = String(uploaded?.download_url || '').trim() || null
    companyLogoFiles.value[slotKey] = null
    $q.notify({ type: 'positive', message: t('settings.company.logoUploaded', { slot: slot.label }) })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.company.logoUploadFailed') })
  } finally {
    companyLogoUploading.value[slotKey] = false
  }
}

function clearCompanyLogoSlot(slotKey) {
  const slot = companyLogoSlotByKey.value[slotKey]
  if (!slot) return
  companyProfileDraft.value[slot.fileIdField] = null
  companyProfileDraft.value[slot.urlField] = null
  companyLogoFiles.value[slotKey] = null
}

function currentCompanyLogoPreviewUrl(slot) {
  if (!slot || !slot.fileIdField) return ''
  const fileId = Number(companyProfileDraft.value?.[slot.fileIdField] || 0)
  if (!fileId) return ''
  if (slot.publicVariant === 'default') {
    return `${apiBaseUrl}/api/v1/storage/public/company-logo?v=${fileId}`
  }
  return `${apiBaseUrl}/api/v1/storage/public/company-logo/${encodeURIComponent(slot.publicVariant)}?v=${fileId}`
}

async function saveCompanyProfile() {
  try {
    await companyProfileAuto.flush('manual-save')
    companyProfileDraft.value.currency = normalizeCurrencyCode(companyProfileDraft.value.currency, 'SEK')
    const saved = await settingsStore.updateCompanyProfile({
      company_name: companyProfileDraft.value.company_name,
      default_language: companyProfileDraft.value.default_language,
      logo_file_id: companyProfileDraft.value.logo_file_id,
      logo_light_wide_file_id: companyProfileDraft.value.logo_light_wide_file_id,
      logo_light_small_file_id: companyProfileDraft.value.logo_light_small_file_id,
      logo_dark_wide_file_id: companyProfileDraft.value.logo_dark_wide_file_id,
      logo_dark_small_file_id: companyProfileDraft.value.logo_dark_small_file_id,
      currency: companyProfileDraft.value.currency,
      vat_number: companyProfileDraft.value.vat_number,
      address_line1: companyProfileDraft.value.address_line1,
      address_line2: companyProfileDraft.value.address_line2,
      postal_code: companyProfileDraft.value.postal_code,
      city: companyProfileDraft.value.city,
      country: companyProfileDraft.value.country,
      default_country: companyProfileDraft.value.default_country,
      contact_email: companyProfileDraft.value.contact_email,
      contact_phone: companyProfileDraft.value.contact_phone,
      website: companyProfileDraft.value.website,
    })
    applyCompanyProfileDraft(saved)
    if (!props.guide) $q.notify({ type: 'positive', message: t('settings.company.saved') })
    return true
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.company.failedSave') })
    return false
  }
}

// For the first start guide. Without a name the step counts as skipped.
async function saveStep() {
  if (companyLogoFiles.value.default) {
    await uploadCompanyLogo('default')
    // Still there: the upload failed and said why.
    if (companyLogoFiles.value.default) return false
  }
  if (!await saveCompanyProfile()) return false
  return companyProfileDraft.value.company_name ? 'done' : 'skipped'
}

defineExpose({ saveStep })

async function load() {
  // The guide has just loaded the profile. Loading it again would undo what is typed meanwhile.
  if (!props.guide) await settingsStore.fetchCompanyProfile()
  applyCompanyProfileDraft(settingsStore.companyProfile)
}

onMounted(load)
</script>

<template>
  <q-card v-if="mcpUrl" class="ec-card q-pa-md q-mb-md" data-test="mcp-card">
    <div class="ec-card-title q-mb-sm">{{ t('settings.llm.mcp.title') }}</div>
    <div class="text-caption ec-text-muted q-mb-md">{{ t('settings.llm.mcp.description') }}</div>
    <CopyField :value="mcpUrl" :label="t('settings.llm.mcp.address')" />
    <ol class="q-pl-md q-mt-md q-mb-none">
      <li>{{ t('settings.llm.mcp.stepAdd') }}</li>
      <li>{{ t('settings.llm.mcp.stepSignIn') }}</li>
      <li>{{ t('settings.llm.mcp.stepAsk') }}</li>
    </ol>
    <EcBanner v-if="!mcpUrl.startsWith('https://')" tone="warning" :text="t('settings.llm.mcp.needsHttps')" class="q-mt-md" />
  </q-card>

  <q-card class="ec-card q-pa-md">
     <div class="ec-card-title q-mb-sm">{{ t('settings.llm.title') }}</div>
    <div class="text-caption ec-text-muted q-mb-md">{{ t('settings.llm.description') }}</div>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-md-6">
        <q-input v-model="llmDraft.base_url" :label="t('settings.llm.baseUrl')" outlined dense :placeholder="t('settings.llm.baseUrlPlaceholder')" />
      </div>
      <div class="col-12 col-md-6">
        <PasswordField v-model="llmDraft.api_key" :label="t('settings.llm.apiKey')" :placeholder="keyIsKept && !llmDraft.api_key ? t('settings.secretSaved') : ''" />
        <div v-if="keyIsDropped" class="text-caption ec-text-muted q-mt-xs" data-test="key-dropped">{{ t('settings.llm.newServerNeedsKey') }}</div>
       </div>
     </div>
   </q-card>

   <q-card class="ec-card q-pa-md q-mt-md">
     <div class="ec-card-title q-mb-sm">{{ t('settings.llm.configuration') }}</div>
     <div class="q-mb-md">
       <div class="text-subtitle2 q-mb-xs">{{ t('settings.llm.model') }}</div>
      <div v-if="llmModels.length" class="q-mb-xs">
        <SearchSelect v-model="llmDraft.model" :options="llmModels.map(m => ({ label: m.id, value: m.id }))" :label="t('settings.llm.selectModel')" />
        <div class="row q-gutter-sm q-mt-xs">
          <q-btn
            v-if="llmDraft.model"
            flat
            dense
            color="primary"
            icon="play_arrow"
            :label="t('settings.llm.testModel')"
            :loading="testingModel"
            @click="testModel"
          />
          <EcBanner
            v-if="modelTestResult"
            :tone="modelTestResult.ok ? 'success' : 'danger'"
            :text="modelTestResult.ok ? modelTestResult.response : modelTestResult.error"
            class="col"
          />
        </div>
      </div>
      <div v-else>
        <q-input v-model="llmDraft.model" :label="t('settings.llm.model')" outlined dense :placeholder="t('settings.llm.modelPlaceholder')" :hint="t('settings.llm.modelHint')" />
      </div>
    </div>

    <div class="q-mb-md">
      <div class="text-subtitle2 q-mb-sm">{{ t('settings.llm.presets') }}</div>
      <div class="row q-gutter-sm">
        <q-btn outline color="primary" label="Ollama (Local)" @click="applyLlmPreset('ollama')" />
        <q-btn outline color="primary" label="Google Gemini" @click="applyLlmPreset('gemini')" />
        <q-btn outline color="primary" label="OpenAI" @click="applyLlmPreset('openai')" />
        <q-btn outline color="primary" label="OpenCode" @click="applyLlmPreset('opencode')" />
      </div>
    </div>

    <div class="row q-gutter-sm q-mb-md">
      <q-btn color="primary" icon="wifi_tethering" :label="t('settings.llm.testConnection')" outline :loading="llmTesting" @click="testLlmConnection" />
      <q-btn color="primary" icon="list" :label="t('settings.llm.fetchModels')" outline :loading="llmFetchingModels" @click="fetchLlmModels" />
    </div>

    <EcBanner v-if="llmTestResult" :tone="llmTestResult.ok ? 'success' : 'danger'" :text="llmTestResult.message" class="q-mb-md" />

    <div v-if="llmModels.length" class="q-mb-md">
      <div class="text-subtitle2 q-mb-sm">{{ t('settings.llm.availableModels') }} ({{ llmModels.length }})</div>
      <SearchSelect v-model="llmDraft.model" :options="llmModels.map(m => ({ label: m.id, value: m.id }))" :label="t('settings.llm.model')" />
    </div>

    <div class="row justify-end">
      <q-btn color="positive" :label="t('settings.llm.save')" unelevated :loading="llmSaving" @click="saveLlmSettings" />
    </div>
  </q-card>
</template>

<script setup>
// Settings > AI assistant: the language model connection.
import { computed, onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import { api } from '../../boot/axios'
import { useSettingsStore } from '../../stores/settings'
import SearchSelect from '../SearchSelect.vue'
import CopyField from '../CopyField.vue'
import PasswordField from '../PasswordField.vue'

const $q = useQuasar()
const { t } = useI18n()

const settingsStore = useSettingsStore()

const DEFAULT_LLM_SETTINGS = {
  base_url: 'http://localhost:11434/v1',
  api_key: 'ollama',
  model: 'qwen2.5-coder',
}

const llmDraft = ref({ ...DEFAULT_LLM_SETTINGS })
const llmSaving = ref(false)
const llmTesting = ref(false)
const llmFetchingModels = ref(false)
const llmTestResult = ref(null)
const llmModels = ref([])
const testingModel = ref(false)
const modelTestResult = ref(null)
const mcpUrl = ref('')

function origin(url) {
  return URL.canParse(url) ? new URL(url).origin : null
}

// A saved key is only used for the server that it was saved for.
const saved = computed(() => settingsStore.integrations?.llm)
const sameServer = computed(() => origin(llmDraft.value.base_url) === origin(saved.value?.base_url))
const keyIsKept = computed(() => Boolean(saved.value?.has_api_key) && sameServer.value)
const keyIsDropped = computed(() => Boolean(saved.value?.has_api_key) && !sameServer.value && !llmDraft.value.api_key)

function applyLlmPreset(preset) {
  const presets = {
    ollama: { base_url: 'http://localhost:11434/v1', api_key: 'ollama', model: 'qwen2.5-coder' },
    gemini: { base_url: 'https://generativelanguage.googleapis.com/v1beta/openai/', api_key: '', model: 'gemini-2.0-flash' },
    openai: { base_url: 'https://api.openai.com/v1', api_key: '', model: 'gpt-4o' },
    opencode: { base_url: 'https://opencode.ai/zen/go/v1', api_key: '', model: 'kimi-k2.7-code' },
  }
  llmDraft.value = { ...presets[preset] }
}

async function saveLlmSettings() {
  llmSaving.value = true
  try {
    // The integrations endpoint replaces the whole config: send what is stored,
    // so unsaved edits on the Integrations tab are not saved from here.
    const { base_url, api_key, model } = llmDraft.value
    await settingsStore.updateIntegrations({ ...settingsStore.integrations, llm: { base_url, api_key, model } })
    llmDraft.value = { ...settingsStore.integrations.llm }
    $q.notify({ type: 'positive', message: t('settings.llm.saved') })
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('settings.llm.saveFailed') })
  } finally {
    llmSaving.value = false
  }
}

async function testLlmConnection() {
  llmTesting.value = true
  llmTestResult.value = null
  try {
    const { data } = await api.get('/api/v1/assistant/test-connection')
    llmTestResult.value = data
  } catch (err) {
    llmTestResult.value = { ok: false, message: err?.response?.data?.detail || err.message || 'Connection failed' }
  } finally {
    llmTesting.value = false
  }
}

async function fetchLlmModels() {
  llmFetchingModels.value = true
  llmModels.value = []
  modelTestResult.value = null
  try {
    const { data } = await api.get('/api/v1/assistant/models')
    const models = data.models || []
    llmModels.value = models.map(m => ({
      ...m,
      id: m.id,
    }))
    if (!llmModels.value.length && data.error) {
      $q.notify({ type: 'warning', message: data.error })
    }
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || 'Failed to fetch models' })
  } finally {
    llmFetchingModels.value = false
  }
}

async function testModel() {
  if (!llmDraft.value.model) return
  testingModel.value = true
  modelTestResult.value = null
  try {
    const { data } = await api.post('/api/v1/assistant/test-model', { model: llmDraft.value.model })
    modelTestResult.value = data
  } catch (err) {
    modelTestResult.value = { ok: false, error: err?.response?.data?.detail || 'Test failed' }
  } finally {
    testingModel.value = false
  }
}

// The server knows the address that apps must use. Without it (offline, or no MCP server) the card is not shown.
async function loadMcpUrl() {
  try {
    const { data } = await api.get('/.well-known/oauth-protected-resource')
    mcpUrl.value = String(data?.resource || '')
  } catch {
    mcpUrl.value = ''
  }
}

onMounted(async () => {
  loadMcpUrl()
  await settingsStore.fetchIntegrations()
  if (settingsStore.integrations?.llm) {
    llmDraft.value = { ...settingsStore.integrations.llm }
  }
})
</script>

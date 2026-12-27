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

    <div class="text-subtitle2 q-mb-sm">{{ t('settings.llm.presets') }}</div>
    <div class="row q-gutter-sm q-mb-md">
      <q-btn
        v-for="(preset, key) in PRESETS"
        :key="key"
        :outline="key !== provider"
        :unelevated="key === provider"
        :aria-pressed="key === provider"
        color="primary"
        no-caps
        :label="preset.label"
        @click="applyPreset(preset)"
      />
    </div>

    <div v-if="provider === 'claude'" class="q-mb-md" data-test="claude-help">
      <ol class="q-pl-md q-my-none">
        <li>
          <i18n-t keypath="settings.llm.claude.stepKey" tag="span">
            <a href="https://platform.claude.com/keys/api-keys" target="_blank" rel="noopener">Claude Console</a>
          </i18n-t>
        </li>
        <li>{{ t('settings.llm.claude.stepTest') }}</li>
      </ol>
      <p class="text-caption ec-text-muted q-mt-sm q-mb-none">
        {{ t('settings.llm.claude.plan') }}
        <a href="https://support.claude.com/en/articles/17154008" target="_blank" rel="noopener">{{ t('settings.llm.claude.planLink') }}</a>
      </p>
    </div>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-md-6">
        <q-input v-model="llmDraft.base_url" :label="t('settings.llm.baseUrl')" outlined dense :placeholder="t('settings.llm.baseUrlPlaceholder')" />
      </div>
      <div class="col-12 col-md-6">
        <PasswordField v-model="llmDraft.api_key" :label="t('settings.llm.apiKey')" :placeholder="keyIsKept && !llmDraft.api_key ? t('settings.secretSaved') : ''" />
        <div v-if="keyIsDropped" class="text-caption ec-text-muted q-mt-xs" data-test="key-dropped">{{ t('settings.llm.newServerNeedsKey') }}</div>
      </div>
      <div class="col-12">
        <SearchSelect v-if="llmModels.length" v-model="llmDraft.model" :options="llmModels" :label="t('settings.llm.model')" />
        <q-input v-else v-model="llmDraft.model" :label="t('settings.llm.model')" outlined dense :placeholder="t('settings.llm.modelPlaceholder')" :hint="t('settings.llm.modelHint')" />
      </div>
    </div>

    <EcBanner v-if="testResult" :tone="testResult.ok ? 'success' : 'danger'" :text="testResult.text" class="q-mb-md" data-test="test-result" />

    <div class="row q-gutter-sm justify-end">
      <q-btn color="primary" icon="wifi_tethering" :label="t('settings.llm.testConnection')" outline :loading="fetchingModels" @click="fetchModels" />
      <q-btn color="primary" icon="play_arrow" :label="t('settings.llm.testModel')" outline :disable="!llmDraft.model" :loading="testingModel" @click="testModel" />
      <q-btn color="positive" :label="t('settings.llm.save')" unelevated :loading="llmSaving" @click="saveLlmSettings" />
    </div>
  </q-card>
</template>

<script setup>
// Settings > AI assistant: the language model connection.
import { computed, onMounted, ref, watch } from 'vue'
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

const PRESETS = {
  claude: { label: 'Claude', base_url: 'https://api.anthropic.com/v1/', model: 'claude-opus-5-6' },
  openai: { label: 'OpenAI', base_url: 'https://api.openai.com/v1', model: 'gpt-4o' },
  gemini: { label: 'Google Gemini', base_url: 'https://generativelanguage.googleapis.com/v1beta/openai/', model: 'gemini-2.0-flash' },
  opencode: { label: 'OpenCode', base_url: 'https://opencode.ai/zen/go/v1', model: 'kimi-k2.7-code' },
  ollama: { label: 'Ollama (Local)', ...DEFAULT_LLM_SETTINGS },
}

const llmDraft = ref({ ...DEFAULT_LLM_SETTINGS })
const llmSaving = ref(false)
const fetchingModels = ref(false)
const testingModel = ref(false)
const testResult = ref(null)
const llmModels = ref([])
const mcpUrl = ref('')

function origin(url) {
  return URL.canParse(url) ? new URL(url).origin : null
}

// A saved key is only used for the server that it was saved for.
const saved = computed(() => settingsStore.integrations?.llm)
const sameServer = computed(() => origin(llmDraft.value.base_url) === origin(saved.value?.base_url))
const keyIsKept = computed(() => Boolean(saved.value?.has_api_key) && sameServer.value)
const keyIsDropped = computed(() => Boolean(saved.value?.has_api_key) && !sameServer.value && !llmDraft.value.api_key)

const provider = computed(() => Object.keys(PRESETS).find(key => origin(PRESETS[key].base_url) === origin(llmDraft.value.base_url)))
const draft = () => {
  const { base_url, api_key, model } = llmDraft.value
  return { base_url, api_key, model }
}

function applyPreset({ base_url, model, api_key = '' }) {
  llmDraft.value = { base_url, model, api_key }
}

// The models and the result belong to the server that was asked.
watch(() => [llmDraft.value.base_url, llmDraft.value.api_key], () => {
  llmModels.value = []
  testResult.value = null
})

async function saveLlmSettings() {
  llmSaving.value = true
  try {
    // The integrations endpoint replaces the whole config: send what is stored,
    // so unsaved edits on the Integrations tab are not saved from here.
    await settingsStore.updateIntegrations({ ...settingsStore.integrations, llm: draft() })
    llmDraft.value = { ...settingsStore.integrations.llm }
    $q.notify({ type: 'positive', message: t('settings.llm.saved') })
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('settings.llm.saveFailed') })
  } finally {
    llmSaving.value = false
  }
}

// Both try what is on the page, so a key can be tested before it is saved.
async function fetchModels() {
  fetchingModels.value = true
  testResult.value = null
  try {
    const { data } = await api.post('/api/v1/assistant/models', draft())
    llmModels.value = data.models.map(({ id, name }) => ({ value: id, label: name === id ? id : `${name} (${id})` }))
    testResult.value = { ok: data.ok, text: data.ok ? t('settings.llm.connected', { count: data.models.length }) : data.error }
  } catch (err) {
    testResult.value = { ok: false, text: err?.response?.data?.detail || t('settings.llm.testFailed') }
  } finally {
    fetchingModels.value = false
  }
}

async function testModel() {
  testingModel.value = true
  testResult.value = null
  try {
    const { data } = await api.post('/api/v1/assistant/test-model', draft())
    testResult.value = { ok: data.ok, text: data.ok ? data.response : data.error }
  } catch (err) {
    testResult.value = { ok: false, text: err?.response?.data?.detail || t('settings.llm.testFailed') }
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

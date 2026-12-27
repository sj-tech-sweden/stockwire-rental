<template>
  <q-card v-if="mcpUrl" class="ec-card q-pa-md" data-test="mcp-card">
    <div class="ec-card-title q-mb-sm">{{ t('settings.llm.mcp.title') }}</div>
    <div class="text-caption ec-text-muted q-mb-md">{{ t('settings.llm.mcp.description') }}</div>
    <CopyField :value="mcpUrl" :label="t('settings.llm.mcp.address')" />
    <ol class="q-pl-md q-mt-md q-mb-sm">
      <li>{{ t('settings.llm.mcp.stepAdd') }}</li>
      <li>{{ t('settings.llm.mcp.stepSignIn') }}</li>
      <li>{{ t('settings.llm.mcp.stepAsk') }}</li>
    </ol>
    <div class="text-caption ec-text-muted">{{ t('settings.llm.mcp.organization') }}</div>
    <EcBanner v-if="!mcpUrl.startsWith('https://')" tone="warning" :text="t('settings.llm.mcp.needsHttps')" class="q-mt-md" />
    <q-btn flat no-caps color="primary" icon="help" :label="t('settings.llm.mcp.guide')" to="/help/claudeApp" class="q-mt-sm" />
  </q-card>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import { api } from '../boot/axios'
import CopyField from './CopyField.vue'

const { t } = useI18n()
const mcpUrl = ref('')

// The server knows the address that apps must use. Without it (offline, or no MCP server) the card is not shown.
onMounted(async () => {
  try {
    const { data } = await api.get('/.well-known/oauth-protected-resource')
    mcpUrl.value = String(data?.resource || '')
  } catch {
    mcpUrl.value = ''
  }
})
</script>

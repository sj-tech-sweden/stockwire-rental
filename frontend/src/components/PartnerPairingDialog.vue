<template>
  <EcDialog
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
    :title="mode === 'invite' ? t('settings.integrations.stockwire.pairing.inviteTitle') : t('settings.integrations.stockwire.pairing.connectTitle')"
    :subtitle="mode === 'invite' ? t('settings.integrations.stockwire.pairing.inviteHint') : t('settings.integrations.stockwire.pairing.connectHint')"
  >
    <q-input
      v-model="ownUrl"
      :label="t('settings.integrations.stockwire.pairing.ownUrl')"
      :hint="t('settings.integrations.stockwire.pairing.ownUrlHint')"
      outlined
      dense
      class="q-mb-sm"
      :disable="mode === 'invite' && !!code"
    />
    <template v-if="mode === 'invite'">
      <CopyField
        v-if="code"
        :value="code"
        type="textarea"
        autogrow
        :label="t('settings.integrations.stockwire.pairing.code')"
        :hint="t('settings.integrations.stockwire.pairing.codeHint', { expires: expiresLabel })"
      />
    </template>
    <template v-else>
      <q-input
        v-model="connectCode"
        type="textarea"
        autogrow
        outlined
        dense
        class="q-mb-sm"
        :label="t('settings.integrations.stockwire.pairing.code')"
      />
      <q-input
        v-model="instanceName"
        outlined
        dense
        :label="t('settings.integrations.stockwire.pairing.ownName')"
        :hint="t('settings.integrations.stockwire.pairing.ownNameHint')"
      />
    </template>
    <template #actions>
      <q-btn flat :label="t('app.actions.close')" @click="emit('update:modelValue', false)" />
      <q-btn
        v-if="mode === 'invite' && !code"
        color="primary"
        unelevated
        :loading="busy"
        :label="t('settings.integrations.stockwire.pairing.generate')"
        @click="createInvite"
      />
      <q-btn
        v-if="mode === 'connect'"
        color="primary"
        unelevated
        :loading="busy"
        :disable="!connectCode.trim()"
        :label="t('settings.integrations.stockwire.pairing.connect')"
        @click="connect"
      />
    </template>
  </EcDialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import { displayLocale } from '../utils/display-locale'
import { api } from '../boot/axios'
import { isOnline } from '../services/offline/orbitSync'
import { getApiBaseUrl } from '../utils/runtime-config'
import CopyField from './CopyField.vue'

const props = defineProps({
  modelValue: Boolean,
  mode: { type: String, default: 'invite' },
})
const emit = defineEmits(['update:modelValue', 'connected'])

const $q = useQuasar()
const { t } = useI18n()

const busy = ref(false)
const code = ref('')
const expiresAt = ref('')
const connectCode = ref('')
const instanceName = ref('')
const ownUrl = ref('')

const expiresLabel = computed(() => (expiresAt.value ? new Date(expiresAt.value).toLocaleString(displayLocale()) : ''))

function defaultOwnUrl() {
  return (getApiBaseUrl() || (typeof window !== 'undefined' ? window.location.origin : '')).replace(/\/+$/, '').replace(/\/api\/v1$/, '')
}

watch(() => props.modelValue, (open) => {
  if (!open) return
  code.value = ''
  expiresAt.value = ''
  connectCode.value = ''
  instanceName.value = ''
  ownUrl.value = defaultOwnUrl()
})

function requireOnline() {
  if (isOnline()) return true
  $q.notify({ type: 'warning', message: t('settings.integrations.stockwire.pairing.requiresConnection') })
  return false
}

async function createInvite() {
  if (!requireOnline()) return
  busy.value = true
  try {
    const { data } = await api.post('/api/v1/partner-links/invites', { api_url: ownUrl.value.trim() || null })
    code.value = data.code
    expiresAt.value = data.expires_at
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.stockwire.pairing.inviteFailed') })
  } finally {
    busy.value = false
  }
}

async function connect() {
  if (!requireOnline()) return
  busy.value = true
  try {
    const { data } = await api.post('/api/v1/partner-links/connect', {
      code: connectCode.value.trim(),
      api_url: ownUrl.value.trim(),
      instance_name: instanceName.value.trim() || null,
    })
    $q.notify({ type: 'positive', message: t('settings.integrations.stockwire.pairing.connected', { name: data.name }) })
    emit('connected', data)
    emit('update:modelValue', false)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.stockwire.pairing.connectFailed') })
  } finally {
    busy.value = false
  }
}
</script>

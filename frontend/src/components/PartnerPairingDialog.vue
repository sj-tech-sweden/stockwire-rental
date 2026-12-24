<template>
  <q-dialog :model-value="modelValue" @update:model-value="emit('update:modelValue', $event)">
    <q-card style="width: 520px; max-width: 95vw" class="ec-card">
      <q-card-section>
        <div class="text-h6">
          {{ mode === 'invite' ? t('settings.integrations.stockwire.pairing.inviteTitle') : t('settings.integrations.stockwire.pairing.connectTitle') }}
        </div>
        <div class="text-caption ec-text-muted q-mt-xs">
          {{ mode === 'invite' ? t('settings.integrations.stockwire.pairing.inviteHint') : t('settings.integrations.stockwire.pairing.connectHint') }}
        </div>
      </q-card-section>

      <q-card-section class="q-pt-none">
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
          <q-input
            v-if="code"
            :model-value="code"
            type="textarea"
            autogrow
            readonly
            outlined
            dense
            :label="t('settings.integrations.stockwire.pairing.code')"
            :hint="t('settings.integrations.stockwire.pairing.codeHint', { expires: expiresLabel })"
          >
            <template #append>
              <q-btn flat dense round icon="content_copy" :aria-label="t('app.actions.copy')" @click="copyCode" />
            </template>
          </q-input>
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
      </q-card-section>

      <q-card-actions align="right">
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
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { copyToClipboard, useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import { api } from '../boot/axios'
import { isOnline } from '../services/offline/orbitSync'
import { getApiBaseUrl } from '../utils/runtime-config'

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

async function copyCode() {
  try {
    await copyToClipboard(code.value)
    $q.notify({ type: 'positive', message: t('settings.integrations.stockwire.pairing.codeCopied') })
  } catch {
    $q.notify({ type: 'negative', message: t('settings.auth.apiKeyCopyFailed') })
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

<template>
  <q-dialog :model-value="modelValue" persistent @update:model-value="close">
    <q-card class="ec-card" style="width: 560px; max-width: 95vw">
      <q-card-section>
        <div class="text-h6">{{ t('backup.restore.title') }}</div>
      </q-card-section>

      <q-card-section class="q-pt-none">
        <q-banner v-if="error" class="bg-negative text-white q-mb-md rounded-borders" dense data-test="restore-error">{{ error }}</q-banner>

        <div v-if="running" class="column items-center q-py-lg">
          <q-spinner color="primary" size="40px" class="q-mb-md" />
          <div>{{ stepLabel({ t, te }, step) || t('backup.steps.starting') }}</div>
        </div>

        <div v-else-if="loading" class="column items-center q-py-lg">
          <q-spinner color="primary" size="40px" />
        </div>

        <q-form v-else-if="needsKey" @submit.prevent="inspect">
          <div class="text-body2 q-mb-sm">{{ t('backup.restore.needsKey') }}</div>
          <q-input v-model="key" :label="t('backup.key.label')" outlined dense autocomplete="off" autofocus data-test="restore-key" />
        </q-form>

        <template v-else-if="content">
          <div class="text-body2 q-mb-sm">
            {{ t('backup.restore.holds', { date: formatDate(content.created_at), version: content.app_version }) }}
          </div>
          <div v-if="content.uploads === 's3'" class="text-body2 q-mb-sm">{{ t('backup.restore.filesInS3') }}</div>

          <template v-if="content.environment.length">
            <q-banner class="bg-warning text-dark q-mb-sm rounded-borders" dense>{{ t('backup.restore.environment') }}</q-banner>
            <div class="row items-start no-wrap q-pa-sm q-mb-md environment">
              <pre class="col q-ma-none" data-test="environment">{{ content.environment.join('\n') }}</pre>
              <q-btn flat round dense icon="content_copy" color="primary" :aria-label="t('app.actions.copy')" @click="copyEnvironment" />
            </div>
          </template>

          <q-form id="restore-form" @submit.prevent="start">
            <template v-if="!setup">
              <div class="text-body2 text-weight-medium q-mb-sm">{{ t('backup.restore.warning') }}</div>
              <q-input
                v-if="hasPassword"
                v-model="password"
                type="password"
                :label="t('backup.restore.password')"
                autocomplete="current-password"
                outlined
                dense
                class="q-mb-sm"
                data-test="restore-password"
              />
              <q-input
                v-model="typed"
                :label="t('backup.restore.typeToConfirm', { word: confirmWord })"
                autocomplete="off"
                outlined
                dense
                data-test="restore-confirm"
              />
            </template>
            <div class="text-caption ec-text-muted q-mt-sm">{{ t('backup.restore.trust') }}</div>
          </q-form>
        </template>
      </q-card-section>

      <q-card-actions v-if="!running" align="right">
        <q-btn flat :label="t('app.actions.cancel')" @click="close" />
        <q-btn v-if="needsKey" color="primary" unelevated :label="t('app.actions.continue')" :disable="!key.trim()" :loading="loading" @click="inspect" />
        <q-btn
          v-else-if="content"
          type="submit"
          form="restore-form"
          :color="setup ? 'primary' : 'negative'"
          unelevated
          :label="t('backup.restore.start')"
          :disable="!ready"
          :loading="starting"
          data-test="restore-start"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
// Shows what a backup holds and restores it. Also used on a new server, before there are any users.
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { copyToClipboard, useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'

import { checkRestore, fetchRestoreStatus, rememberRestore } from '../services/restore'
import { useAuthStore } from '../stores/auth'
import { useBackupsStore } from '../stores/backups'
import { backupErrorText, errorCode, requestErrorText, stepLabel } from '../utils/backup-text'

const props = defineProps({
  modelValue: Boolean,
  name: { type: String, default: '' },
  setup: Boolean,
})
const emit = defineEmits(['update:modelValue'])

const $q = useQuasar()
const i18n = useI18n()
const { t, te } = i18n
const authStore = useAuthStore()
const store = useBackupsStore()

const loading = ref(false)
const starting = ref(false)
const running = ref(false)
const step = ref(null)
const needsKey = ref(false)
const key = ref('')
const content = ref(null)
const password = ref('')
const typed = ref('')
const error = ref('')
let timer = null
// Goes up each time the dialog asks, because the answer about an earlier backup can come late.
let asked = 0

const confirmWord = computed(() => t('backup.restore.word'))
// Someone who signs in with single sign-on has no password in the app.
const hasPassword = computed(() => (authStore.me?.auth_source || 'local') === 'local')
const ready = computed(() => props.setup || (
  typed.value.trim().toUpperCase() === confirmWord.value && (!hasPassword.value || Boolean(password.value))
))

function formatDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(displayLocale())
}

function close() {
  if (!running.value) emit('update:modelValue', false)
}

async function inspect() {
  asked += 1
  const mine = asked
  loading.value = true
  error.value = ''
  try {
    const answer = await store.inspect(props.name, key.value.trim())
    if (mine !== asked) return
    content.value = answer
    needsKey.value = false
  } catch (failure) {
    if (mine !== asked) return
    const code = errorCode(failure)
    needsKey.value = code === 'key_needed' || code === 'wrong_key'
    // The first time, the form itself says that a key is needed.
    if (code !== 'key_needed' && !(code === 'wrong_key' && !key.value)) error.value = requestErrorText(i18n, failure)
  } finally {
    if (mine === asked) loading.value = false
  }
}

async function start() {
  if (!ready.value || starting.value) return
  starting.value = true
  error.value = ''
  try {
    const id = await store.restore(props.name, key.value.trim(), password.value)
    rememberRestore(id)
    running.value = true
    follow(id)
  } catch (failure) {
    error.value = requestErrorText(i18n, failure)
  } finally {
    starting.value = false
  }
}

// Checking a large file takes a while, and the app stays open until that is done.
function follow(id) {
  timer = setTimeout(async () => {
    try {
      const status = await fetchRestoreStatus()
      step.value = status.step
      if (status.closed) return void checkRestore()
      if (status.last_id === id) {
        if (!status.last_error) return void finished()
        running.value = false
        error.value = backupErrorText(i18n, status.last_error)
        return
      }
      if (!status.step) {
        running.value = false
        error.value = t('backup.errors.interrupted')
        return
      }
    } catch {
      // Try again below.
    }
    follow(id)
  }, 1000)
}

async function finished() {
  await checkRestore()
  // A new server had nobody signed in, so nothing else sends this browser on.
  if (props.setup) window.location.assign('/login?reason=restored')
}

async function copyEnvironment() {
  try {
    await copyToClipboard(content.value.environment.join('\n'))
    $q.notify({ type: 'positive', message: t('backup.restore.environmentCopied') })
  } catch {
    $q.notify({ type: 'negative', message: t('backup.key.copyFailed') })
  }
}

watch(() => props.modelValue, (open) => {
  clearTimeout(timer)
  if (!open) return
  step.value = null
  needsKey.value = false
  content.value = null
  key.value = ''
  password.value = ''
  typed.value = ''
  inspect()
}, { immediate: true })

onBeforeUnmount(() => clearTimeout(timer))
</script>

<style scoped>
.environment {
  border: 1px solid var(--ec-border, rgba(128, 128, 128, 0.4));
  border-radius: 6px;
}
.environment pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>

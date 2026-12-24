<template>
  <q-card class="ec-card q-pa-md" v-bind="$attrs">
    <div class="ec-card-title q-mb-sm">{{ t('invitations.title') }}</div>
    <div class="text-body2 q-mb-md">{{ t('invitations.intro') }}</div>
    <slot />

    <q-form ref="formRef" class="row q-col-gutter-sm items-start" @submit.prevent="invite">
      <div class="col-12 col-md-4">
        <q-input
          v-model="form.full_name"
          :label="t('settings.auth.fullName')"
          maxlength="255"
          outlined
          dense
          hide-bottom-space
          lazy-rules="ondemand"
          :rules="[v => !!String(v || '').trim() || t('login.required')]"
        />
      </div>
      <div class="col-12 col-md-4">
        <q-input
          v-model="form.email"
          :label="t('settings.auth.email')"
          type="email"
          outlined
          dense
          hide-bottom-space
          lazy-rules="ondemand"
          :rules="[v => !!String(v || '').trim() || t('login.required')]"
        />
      </div>
      <div class="col-12 col-md">
        <q-select
          v-model="form.role"
          :options="roles"
          :label="t('settings.auth.role')"
          outlined
          dense
          emit-value
          map-options
        >
          <template #option="{ itemProps, opt }">
            <q-item v-bind="itemProps">
              <q-item-section>
                <q-item-label>{{ opt.label }}</q-item-label>
                <q-item-label caption>{{ opt.hint }}</q-item-label>
              </q-item-section>
            </q-item>
          </template>
        </q-select>
      </div>
      <div class="col-12 col-md-auto">
        <q-btn type="submit" color="primary" icon="send" unelevated :label="t('invitations.invite')" :loading="inviting" data-test="invite" />
      </div>
      <div class="col-12 text-caption ec-text-muted">{{ roleHint }}</div>
    </q-form>

    <q-list v-if="authStore.invitations.length" separator bordered class="q-mt-md rounded-borders">
      <q-item v-for="item in authStore.invitations" :key="item.id">
        <q-item-section>
          <q-item-label>{{ item.full_name }}</q-item-label>
          <q-item-label caption>{{ item.email }} · {{ roleLabel(item.role) }}</q-item-label>
          <q-item-label caption>
            <q-badge :color="stateOf(item).color" :label="stateOf(item).label" />
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <div class="row no-wrap">
            <q-btn
              flat dense round icon="forward_to_inbox" color="primary"
              :aria-label="t('invitations.resend')"
              :loading="busyId === item.id"
              @click="resend(item, true)"
            >
              <q-tooltip>{{ t('invitations.resend') }}</q-tooltip>
            </q-btn>
            <q-btn
              flat dense round icon="link" color="primary"
              :aria-label="t('invitations.newLink')"
              :disable="busyId === item.id"
              @click="resend(item, false)"
            >
              <q-tooltip>{{ t('invitations.newLink') }}</q-tooltip>
            </q-btn>
            <q-btn
              flat dense round icon="delete" color="negative"
              :aria-label="t('invitations.withdraw')"
              :disable="busyId === item.id"
              @click="withdraw(item)"
            >
              <q-tooltip>{{ t('invitations.withdraw') }}</q-tooltip>
            </q-btn>
          </div>
        </q-item-section>
      </q-item>
    </q-list>
  </q-card>

  <q-dialog v-model="linkOpen">
    <q-card class="ec-card" style="width: 520px; max-width: 95vw">
      <q-card-section>
        <div class="text-h6">{{ t('invitations.linkTitle', { name: shown.invitation.full_name }) }}</div>
      </q-card-section>
      <q-card-section class="q-pt-none q-gutter-sm">
        <q-banner v-if="shown.email_error" dense class="bg-negative text-white rounded-borders">
          {{ t('invitations.emailFailed', { error: shown.email_error }) }}
        </q-banner>
        <div class="text-body2">{{ t('invitations.linkHint') }}</div>
        <q-input :model-value="shown.link" readonly outlined dense data-test="invitation-link" @focus="$event.target.select()">
          <template #append>
            <q-btn flat dense round icon="content_copy" :aria-label="t('app.actions.copy')" @click="copyLink" />
          </template>
        </q-input>
        <q-banner v-if="linkIsLocal" dense class="bg-warning text-black rounded-borders">
          {{ t('invitations.localLink') }}
        </q-banner>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn color="primary" unelevated :label="t('app.actions.close')" @click="linkOpen = false" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
// Invite colleagues, and see who has not accepted yet. Used in Settings > Auth and the first start guide.
import { computed, onMounted, ref } from 'vue'
import { copyToClipboard, useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'

import { useAuthStore } from '../stores/auth'
import { isLocalLink } from '../utils/local-link'

defineOptions({ inheritAttrs: false })

const $q = useQuasar()
const { t } = useI18n()
const authStore = useAuthStore()

const EMPTY = { full_name: '', email: '', role: 'warehouse' }
const form = ref({ ...EMPTY })
const formRef = ref(null)
const inviting = ref(false)
const busyId = ref(null)
const linkOpen = ref(false)
const shown = ref({ invitation: {}, link: '', email_error: null })

const roles = computed(() => [
  { value: 'admin', label: t('settings.auth.roleAdmin'), hint: t('invitations.roles.admin') },
  { value: 'manager', label: t('settings.auth.roleManager'), hint: t('invitations.roles.manager') },
  { value: 'warehouse', label: t('settings.auth.roleWarehouse'), hint: t('invitations.roles.warehouse') },
  { value: 'viewer', label: t('settings.auth.roleViewer'), hint: t('invitations.roles.viewer') },
])
const roleLabel = role => roles.value.find(option => option.value === role)?.label || role
const roleHint = computed(() => roles.value.find(option => option.value === form.value.role)?.hint)
const linkIsLocal = computed(() => isLocalLink(shown.value.link))

function stateOf(invitation) {
  const expires = new Date(invitation.expires_at)
  if (expires <= new Date()) return { color: 'negative', label: t('invitations.expired') }
  if (invitation.email_status === 'failed') return { color: 'negative', label: t('invitations.notSent') }
  const label = invitation.email_status === 'sent' ? 'invitations.sentUntil' : 'invitations.linkUntil'
  return { color: 'primary', label: t(label, { date: expires.toLocaleDateString(displayLocale()) }) }
}

function notifyError(error) {
  const status = error?.response?.status
  const message = status === 409
    ? t('invitations.taken')
    : error?.response
      ? error.response.data?.detail || t('invitations.failed')
      : t('invitations.needsConnection')
  $q.notify({ type: 'negative', message })
}

// An e-mail that was sent needs nothing more. Otherwise the admin has to pass on the link.
function showResult(result, asked = false) {
  if (!asked && result.invitation.email_status === 'sent') {
    $q.notify({ type: 'positive', message: t('invitations.sentTo', { email: result.invitation.email }) })
    return
  }
  shown.value = result
  linkOpen.value = true
}

async function invite() {
  if (inviting.value || !await formRef.value.validate()) return false
  inviting.value = true
  try {
    const result = await authStore.inviteUser({
      full_name: form.value.full_name.trim(),
      email: form.value.email.trim(),
      role: form.value.role,
    })
    form.value = { ...EMPTY, role: form.value.role }
    formRef.value.resetValidation()
    showResult(result)
    return true
  } catch (error) {
    notifyError(error)
    return false
  } finally {
    inviting.value = false
  }
}

async function resend(invitation, sendEmail) {
  busyId.value = invitation.id
  try {
    showResult(await authStore.resendInvitation(invitation.id, sendEmail), !sendEmail)
  } catch (error) {
    notifyError(error)
  } finally {
    busyId.value = null
  }
}

function withdraw(invitation) {
  $q.dialog({
    title: t('invitations.withdraw'),
    message: t('invitations.withdrawConfirm', { name: invitation.full_name }),
    ok: { label: t('invitations.withdraw'), color: 'negative', unelevated: true },
    cancel: { label: t('app.actions.cancel'), flat: true },
  }).onOk(async () => {
    try {
      await authStore.withdrawInvitation(invitation.id)
    } catch (error) {
      notifyError(error)
    }
  })
}

async function copyLink() {
  try {
    await copyToClipboard(shown.value.link)
    $q.notify({ type: 'positive', message: t('invitations.copied') })
  } catch {
    $q.notify({ type: 'negative', message: t('invitations.copyFailed') })
  }
}

// For the first start guide: someone typed in but not invited yet is invited when moving on.
async function saveStep() {
  if (form.value.full_name.trim() || form.value.email.trim()) {
    if (!await invite()) return false
    // Stay while the link is shown: it can't be shown again.
    if (linkOpen.value) return false
  }
  return authStore.invitations.length || authStore.users.length > 1 ? 'done' : 'skipped'
}

defineExpose({ saveStep })

onMounted(() => authStore.fetchInvitations().catch(() => {}))
</script>

<template>
  <q-card class="ec-card q-pa-md">
    <div class="row items-center q-mb-sm">
      <div class="ec-card-title col">{{ t('settings.auth.title') }}</div>
      <q-btn color="primary" icon="person_add" :label="t('settings.auth.newUser')" unelevated @click="openCreateUser" />
    </div>

    <DataTable
      name="users"
      :rows="authStore.users"
      :columns="authColumns"
      :filter="authFilter"
      row-key="id"
      :grid="compactGrid"
      :hide-header="compactGrid"
      flat
      bordered
      :loading="authLoading"
      :pagination="{ rowsPerPage: 50 }"
      :rows-per-page-options="[25, 50, 100, 0]"
      :no-data-label="t('settings.auth.noUsers')"
      class="q-mb-md"
    >
      <template #top-right>
        <q-input v-model="authFilter" dense outlined :placeholder="t('settings.auth.searchUsers')" clearable>
          <template #prepend><q-icon name="search" /></template>
        </q-input>
      </template>
      <template #body-cell-role="props">
        <q-td :props="props">
          <EcStatusChip :label="props.value" :tone="roleTone(props.value)" />
        </q-td>
      </template>
      <template #body-cell-is_active="props">
        <q-td :props="props">
          <q-icon :name="props.value ? 'check_circle' : 'cancel'" :color="props.value ? 'positive' : 'negative'" />
        </q-td>
      </template>
      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" class="q-mr-xs" @click="openEditUser(props.row)" />
          <q-btn
            flat
            dense
            round
            icon="delete" :aria-label="t('app.actions.delete')"
            color="negative"
            :disable="props.row.id === authStore.me?.id"
            @click="confirmDeleteUser(props.row)"
          />
        </q-td>
      </template>
      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered>
            <q-card-section class="q-pb-sm">
              <div class="row items-center justify-between">
                <div class="text-subtitle2">{{ props.row.full_name || props.row.email }}</div>
                <EcStatusChip :label="props.row.role" :tone="roleTone(props.row.role)" />
              </div>
              <div class="text-caption ec-text-muted">{{ props.row.email }}</div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <div class="text-caption">{{ t('settings.auth.status') }}: {{ props.row.is_active ? t('settings.auth.active') : t('settings.auth.inactive') }}</div>
            </q-card-section>
            <q-card-actions align="right">
              <q-btn flat dense icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="openEditUser(props.row)" />
              <q-btn
                flat
                dense
                icon="delete" :aria-label="t('app.actions.delete')"
                color="negative"
                :disable="props.row.id === authStore.me?.id"
                @click="confirmDeleteUser(props.row)"
              />
            </q-card-actions>
          </q-card>
        </div>
      </template>
    </DataTable>
  </q-card>

  <UserInvitations v-if="authStore.isAdmin" class="q-mt-md" />

  <q-card class="ec-card q-pa-md q-mt-md">
    <div class="row items-center q-mb-sm">
      <div class="ec-card-title col">{{ t('settings.auth.apiKeys') }}</div>
      <q-btn color="primary" icon="vpn_key" :label="t('settings.auth.newApiKey')" unelevated @click="openCreateApiKey" />
    </div>

    <DataTable
      name="api-keys"
      :rows="authStore.apiKeys.filter(k => k.is_active !== false)"
      :columns="apiKeyColumns"
      row-key="id"
      :grid="compactGrid"
      :hide-header="compactGrid"
      flat
      bordered
      :loading="authLoading"
      :pagination="{ rowsPerPage: 50 }"
      :rows-per-page-options="[25, 50, 100, 0]"
      :no-data-label="t('settings.auth.noApiKeys')"
    >
      <template #body-cell-is_admin="props">
        <q-td :props="props">
          <EcStatusChip :label="props.value ? t('settings.auth.apiKeyAdmin') : t('settings.auth.apiKeyScoped')" :tone="props.value ? 'danger' : 'info'" />
        </q-td>
      </template>
      <template #body-cell-created_at="props">
        <q-td :props="props">{{ new Date(props.value).toLocaleDateString(displayLocale()) }}</q-td>
      </template>
      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="deleteApiKey(props.row)" />
        </q-td>
      </template>
      <template #item="props">
        <div class="col-12 col-sm-6 col-md-4 q-pa-xs">
          <q-card flat bordered>
            <q-card-section class="q-pb-sm">
              <div class="row items-center justify-between">
                <div class="text-subtitle2">{{ props.row.name }}</div>
                <EcStatusChip
                  :label="props.row.is_admin ? t('settings.auth.apiKeyAdmin') : t('settings.auth.apiKeyScoped')"
                  :tone="props.row.is_admin ? 'danger' : 'info'"
                />
              </div>
              <div class="text-caption ec-text-muted">Created: {{ new Date(props.row.created_at).toLocaleDateString(displayLocale()) }}</div>
            </q-card-section>
            <q-card-actions align="right">
              <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="deleteApiKey(props.row)" />
            </q-card-actions>
          </q-card>
        </div>
      </template>
    </DataTable>
  </q-card>

  <q-card class="ec-card q-pa-md q-mt-md" data-tour="settings-sso-card">
    <div class="ec-card-title q-mb-sm">{{ t('settings.sso.title') }}</div>
    <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.sso.description') }}</div>

    <div class="row q-col-gutter-sm q-mb-sm">
      <div class="col-12 col-md-3">
        <q-toggle v-model="authSsoDraft.enabled" :label="t('settings.sso.enableSso')" data-tour="settings-sso-enable" color="primary" />
      </div>
      <div class="col-12 col-md-3">
        <q-toggle v-model="authSsoDraft.auto_create_users" :label="t('settings.sso.autoCreateUsers')" color="primary" />
      </div>
      <div class="col-12 col-md-3">
        <q-toggle v-model="authSsoDraft.sync_roles_on_login" :label="t('settings.sso.syncRolesOnLogin')" color="primary" />
      </div>
      <div class="col-12 col-md-3">
        <q-select
          v-model="authSsoDraft.default_role"
          :options="roleOptions"
          :label="t('settings.sso.defaultRole')"
          outlined
          dense
          emit-value
          map-options
        />
      </div>
    </div>

    <div class="text-subtitle2 q-mt-md q-mb-sm">{{ t('settings.sso.groupRoleMapping') }}</div>
    <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.sso.groupRoleMappingHint') }}</div>
    <div
      v-for="(row, index) in authSsoDraft.group_role_rows"
      :key="`group-role-${index}`"
      class="row q-col-gutter-sm q-mb-xs"
    >
      <div class="col-12 col-md-6">
        <q-input v-model="row.group" :label="t('settings.sso.externalGroup')" outlined dense />
      </div>
      <div class="col-10 col-md-4">
        <q-select
          v-model="row.role"
          :options="roleOptions"
          :label="t('users.roles')"
          outlined
          dense
          emit-value
          map-options
        />
      </div>
      <div class="col-2 col-md-2 row items-center justify-end">
        <q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeGroupRoleRow(index)" />
      </div>
    </div>
    <q-btn flat dense icon="add" color="primary" :label="t('settings.sso.addGroupMapping')" class="q-mb-md" @click="addGroupRoleRow" />

    <div class="text-subtitle2 q-mb-sm">{{ t('settings.sso.oidcProviders') }}</div>
    <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.sso.oidcProvidersHint') }}</div>
    <div
      v-for="(provider, index) in authSsoDraft.oidc_providers"
      :key="`oidc-${provider._draftKey || index}`"
      class="ec-card ec-card--inset q-pa-md q-mb-md"
    >
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-md-3"><q-input v-model="provider.key" :label="t('settings.sso.providerKey')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.display_name" :label="t('settings.sso.displayName')" outlined dense /></div>
        <div class="col-12 col-md-2"><q-toggle v-model="provider.enabled" :label="t('settings.sso.enabled')" color="primary" /></div>
        <div class="col-12 col-md-2"><q-toggle v-model="provider.allow_auto_create" :label="t('settings.sso.autoCreate')" color="primary" /></div>
        <div class="col-12 col-md-2 row items-center justify-end"><q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeOidcProvider(index)" /></div>
      </div>
      <div class="row q-col-gutter-sm">
        <div class="col-12 col-md-6"><q-input v-model="provider.issuer" :label="t('settings.sso.issuer')" outlined dense /></div>
        <div class="col-12 col-md-6"><q-input v-model="provider.scopes" :label="t('settings.sso.scopes')" outlined dense /></div>
        <div class="col-12 col-md-6"><q-input v-model="provider.client_id" :label="t('settings.sso.clientId')" outlined dense /></div>
        <div class="col-12 col-md-6"><PasswordField v-model="provider.client_secret" :label="t('settings.sso.clientSecret')" /></div>
        <div class="col-12 col-md-4"><q-input v-model="provider.authorization_endpoint" :label="t('settings.sso.authorizationEndpoint')" outlined dense /></div>
        <div class="col-12 col-md-4"><q-input v-model="provider.token_endpoint" :label="t('settings.sso.tokenEndpoint')" outlined dense /></div>
        <div class="col-12 col-md-4"><q-input v-model="provider.jwks_uri" :label="t('settings.sso.jwksUri')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.group_claim" :label="t('settings.sso.groupClaim')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.email_claim" :label="t('settings.sso.emailClaim')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.name_claim" :label="t('settings.sso.nameClaim')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.subject_claim" :label="t('settings.sso.subjectClaim')" outlined dense /></div>
      </div>
    </div>
    <q-btn flat dense icon="add" color="primary" :label="t('settings.sso.addOidcProvider')" data-tour="settings-sso-add-oidc" class="q-mb-md" @click="addOidcProvider" />

    <div class="text-subtitle2 q-mb-sm">{{ t('settings.sso.samlProviders') }}</div>
    <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.sso.samlProvidersHint') }}</div>
    <div
      v-for="(provider, index) in authSsoDraft.saml_providers"
      :key="`saml-${provider._draftKey || index}`"
      class="ec-card ec-card--inset q-pa-md q-mb-md"
    >
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-md-3"><q-input v-model="provider.key" :label="t('settings.sso.providerKey')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.display_name" :label="t('settings.sso.displayName')" outlined dense /></div>
        <div class="col-12 col-md-2"><q-toggle v-model="provider.enabled" :label="t('settings.sso.enabled')" color="primary" /></div>
        <div class="col-12 col-md-2"><q-toggle v-model="provider.allow_auto_create" :label="t('settings.sso.autoCreate')" color="primary" /></div>
        <div class="col-12 col-md-2 row items-center justify-end"><q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeSamlProvider(index)" /></div>
      </div>
      <div class="row q-col-gutter-sm">
        <div class="col-12 col-md-4"><q-input v-model="provider.idp_entity_id" :label="t('settings.sso.idpEntityId')" outlined dense /></div>
        <div class="col-12 col-md-4"><q-input v-model="provider.idp_sso_url" :label="t('settings.sso.idpSsoUrl')" outlined dense /></div>
        <div class="col-12 col-md-4"><q-input v-model="provider.idp_x509_cert" :label="t('settings.sso.idpX509Cert')" outlined dense type="textarea" autogrow /></div>
        <div class="col-12 col-md-6"><q-input v-model="provider.sp_entity_id" :label="t('settings.sso.spEntityId')" outlined dense /></div>
        <div class="col-12 col-md-6"><q-input v-model="provider.acs_url" :label="t('settings.sso.acsUrl')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.group_attribute" :label="t('settings.sso.groupAttribute')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.email_attribute" :label="t('settings.sso.emailAttribute')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.name_attribute" :label="t('settings.sso.nameAttribute')" outlined dense /></div>
        <div class="col-12 col-md-3"><q-input v-model="provider.subject_attribute" :label="t('settings.sso.subjectAttribute')" outlined dense /></div>
      </div>
    </div>
    <q-btn flat dense icon="add" color="primary" :label="t('settings.sso.addSamlProvider')" data-tour="settings-sso-add-saml" class="q-mb-sm" @click="addSamlProvider" />

    <EcBanner v-if="authSsoValidationError" tone="warning" :text="authSsoValidationError" class="q-mb-sm" />

    <q-btn
      color="positive"
      :label="t('settings.sso.save')"
      unelevated
      :loading="authSsoSaving"
      @click="saveAuthSsoSettings"
    />
  </q-card>
  <SettingsUserDialog
    v-model="userDialogOpen"
    :user="userDialogEditing"
    @saved="onUserSaved"
  />
  <SettingsDeleteUserDialog
    v-model="deleteUserDialogOpen"
    :user="deleteUserTarget"
    @deleted="onUserDeleted"
  />
  <ApiKeyDialog
    v-model="apiKeyDialogOpen"
    @saved="onApiKeySaved"
  />
</template>

<script setup>
// Settings > Users and sign-in: users, API keys and single sign-on.
import { onMounted, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { displayLocale } from '../../utils/display-locale'
import { useAuthStore } from '../../stores/auth'
import { DEFAULT_AUTH_SSO_SETTINGS, useSettingsStore } from '../../stores/settings'
import { useCompactGrid } from '../../composables/useCompactGrid'
import SettingsUserDialog from '../SettingsUserDialog.vue'
import SettingsDeleteUserDialog from '../SettingsDeleteUserDialog.vue'
import ApiKeyDialog from '../ApiKeyDialog.vue'
import UserInvitations from '../UserInvitations.vue'
import PasswordField from '../PasswordField.vue'
import DataTable from '../DataTable.vue'

const $q = useQuasar()
const { t } = useI18n()
const compactGrid = useCompactGrid(1024)

const authStore = useAuthStore()
const authLoading = ref(false)
const authFilter = ref('')
const roleOptions = [
  { label: t('settings.auth.roleAdmin'), value: 'admin' },
  { label: t('settings.auth.roleManager'), value: 'manager' },
  { label: t('settings.auth.roleWarehouse'), value: 'warehouse' },
  { label: t('settings.auth.roleViewer'), value: 'viewer' },
]

const authColumns = [
  { name: 'full_name', label: t('users.name'), field: 'full_name', sortable: true, align: 'left' },
  { name: 'email', label: t('settings.auth.email'), field: 'email', sortable: true, align: 'left' },
  { name: 'role', label: t('settings.auth.role'), field: 'role', sortable: true, align: 'left' },
  { name: 'is_active', label: t('settings.auth.active'), field: 'is_active', sortable: true, align: 'center' },
  { name: 'actions', buttons: 2, label: '', field: 'actions', align: 'right' },
]

const apiKeyColumns = [
  { name: 'name', label: t('users.name'), field: 'name', sortable: true, align: 'left' },
  { name: 'is_admin', label: t('settings.auth.scope'), field: 'is_admin', sortable: true, align: 'left' },
  { name: 'created_at', label: t('settings.auth.created'), field: 'created_at', sortable: true, align: 'left', format: v => new Date(v).toLocaleDateString(displayLocale()) },
  { name: 'actions', buttons: 1, label: '', field: 'actions', align: 'right' },
]

const userDialogOpen = ref(false)
const userDialogEditing = ref(null)
const deleteUserDialogOpen = ref(false)
const deleteUserTarget = ref(null)
const apiKeyDialogOpen = ref(false)

function roleTone(role) {
  return { admin: 'danger', manager: 'warning', viewer: 'info' }[role] ?? 'neutral'
}

function openCreateUser() {
  userDialogEditing.value = null
  userDialogOpen.value = true
}

function openEditUser(user) {
  userDialogEditing.value = user
  userDialogOpen.value = true
}

function confirmDeleteUser(user) {
  deleteUserTarget.value = user
  deleteUserDialogOpen.value = true
}

function onUserSaved() {
  userDialogOpen.value = false
  userDialogEditing.value = null
}

function onUserDeleted() {
  deleteUserDialogOpen.value = false
  deleteUserTarget.value = null
}

function openCreateApiKey() {
  apiKeyDialogOpen.value = true
}

function onApiKeySaved() {
  apiKeyDialogOpen.value = false
}

async function deleteApiKey(row) {
  try {
    await authStore.deleteApiKey(row.id)
    $q.notify({ type: 'positive', message: t('settings.auth.apiKeyDisabled') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.deleteFailed') })
  }
}

const settingsStore = useSettingsStore()

const authSsoDraft = ref({ ...DEFAULT_AUTH_SSO_SETTINGS })
const authSsoValidationError = ref('')
const authSsoSaving = ref(false)

function nextSsoDraftKey(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

function emptyGroupRoleRow() {
  return { group: '', role: 'viewer' }
}

function emptyOidcProvider() {
  return {
    _draftKey: nextSsoDraftKey('oidc'),
    key: '',
    display_name: '',
    enabled: true,
    allow_auto_create: false,
    issuer: '',
    client_id: '',
    client_secret: '',
    authorization_endpoint: '',
    token_endpoint: '',
    jwks_uri: '',
    scopes: 'openid profile email',
    group_claim: 'groups',
    email_claim: 'email',
    name_claim: 'name',
    subject_claim: 'sub',
  }
}

function emptySamlProvider() {
  return {
    _draftKey: nextSsoDraftKey('saml'),
    key: '',
    display_name: '',
    enabled: true,
    allow_auto_create: false,
    idp_entity_id: '',
    idp_sso_url: '',
    idp_x509_cert: '',
    sp_entity_id: '',
    acs_url: '',
    group_attribute: 'groups',
    email_attribute: 'email',
    name_attribute: 'displayName',
    subject_attribute: 'nameid',
  }
}

function applyAuthSsoDraft(settings) {
  const normalized = settingsStore.normalizeAuthSsoSettings(settings || DEFAULT_AUTH_SSO_SETTINGS)

  const groupRows = Object.entries(normalized.group_role_map || {}).map(([group, role]) => ({
    group,
    role,
  }))

  authSsoDraft.value = {
    ...normalized,
    group_role_rows: groupRows,
    oidc_providers: (normalized.oidc_providers || []).map(item => ({ ...emptyOidcProvider(), ...item, _draftKey: nextSsoDraftKey('oidc') })),
    saml_providers: (normalized.saml_providers || []).map(item => ({ ...emptySamlProvider(), ...item, _draftKey: nextSsoDraftKey('saml') })),
  }
}

function addGroupRoleRow() {
  authSsoDraft.value.group_role_rows = [...(authSsoDraft.value.group_role_rows || []), emptyGroupRoleRow()]
}

function removeGroupRoleRow(index) {
  const rows = [...(authSsoDraft.value.group_role_rows || [])]
  rows.splice(index, 1)
  authSsoDraft.value.group_role_rows = rows
}

function addOidcProvider() {
  authSsoDraft.value.oidc_providers = [...(authSsoDraft.value.oidc_providers || []), emptyOidcProvider()]
}

function removeOidcProvider(index) {
  const rows = [...(authSsoDraft.value.oidc_providers || [])]
  rows.splice(index, 1)
  authSsoDraft.value.oidc_providers = rows
}

function addSamlProvider() {
  authSsoDraft.value.saml_providers = [...(authSsoDraft.value.saml_providers || []), emptySamlProvider()]
}

function removeSamlProvider(index) {
  const rows = [...(authSsoDraft.value.saml_providers || [])]
  rows.splice(index, 1)
  authSsoDraft.value.saml_providers = rows
}

function sanitizeProviderKey(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '')
}

function normalizeProviders(rows, kind) {
  const out = []
  const seen = new Set()
  for (const row of rows || []) {
    const key = sanitizeProviderKey(row?.key)
    if (!key) continue
    if (seen.has(key)) throw new Error(`${kind} provider keys must be unique`)
    seen.add(key)
    const normalized = {
      ...row,
      key,
      display_name: String(row?.display_name || '').trim() || key,
    }
    delete normalized._draftKey
    out.push(normalized)
  }
  return out
}

async function saveAuthSsoSettings() {
  authSsoValidationError.value = ''
  authSsoSaving.value = true
  try {
    const groupRoleMap = {}
    for (const row of authSsoDraft.value.group_role_rows || []) {
      const group = String(row?.group || '').trim()
      const role = String(row?.role || '').trim().toLowerCase()
      if (!group) continue
      if (!['admin', 'manager', 'warehouse', 'viewer'].includes(role)) {
        throw new Error(`Invalid role mapping for group ${group}`)
      }
      groupRoleMap[group] = role
    }

    const oidcProviders = normalizeProviders(authSsoDraft.value.oidc_providers || [], 'OIDC')
    const samlProviders = normalizeProviders(authSsoDraft.value.saml_providers || [], 'SAML')

    const saved = await settingsStore.updateAuthSsoSettings({
      enabled: !!authSsoDraft.value.enabled,
      auto_create_users: !!authSsoDraft.value.auto_create_users,
      sync_roles_on_login: !!authSsoDraft.value.sync_roles_on_login,
      default_role: authSsoDraft.value.default_role,
      group_role_map: groupRoleMap,
      oidc_providers: oidcProviders,
      saml_providers: samlProviders,
    })
    applyAuthSsoDraft(saved)
    $q.notify({ type: 'positive', message: t('settings.sso.updated') })
  } catch (error) {
    authSsoValidationError.value = error?.response?.data?.detail || error?.message || t('settings.sso.failedSave')
    $q.notify({ type: 'negative', message: authSsoValidationError.value })
  } finally {
    authSsoSaving.value = false
  }
}

onMounted(async () => {
  authLoading.value = true
  try {
    await Promise.allSettled([authStore.fetchUsers(), authStore.fetchApiKeys(), settingsStore.fetchAuthSsoSettings()])
    applyAuthSsoDraft(settingsStore.authSsoSettings)
  } finally {
    authLoading.value = false
  }
})
</script>

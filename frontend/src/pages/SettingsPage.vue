<template>
  <q-page class="q-pa-md ec-page">
    <div class="ec-page-title q-mb-md">{{ t('settings.title') }}</div>

    <q-tabs v-model="tab" inline-label align="left" class="q-mb-md">
      <q-tab name="auth" icon="manage_accounts" :label="t('settings.tabs.auth')" />
      <q-tab name="company" icon="business" :label="t('settings.tabs.company')" />
      <q-tab name="custom-fields" icon="list_alt" :label="t('settings.tabs.customFields')" />
      <q-tab name="inventory" icon="account_tree" :label="t('settings.tabs.inventory')" />
      <q-tab name="cases" icon="inventory_2" :label="t('cases.title')" />
      <q-tab name="integrations" icon="hub" :label="t('settings.tabs.integrations')" />
      <q-tab name="email" icon="email" :label="t('settings.tabs.email')" />
      <q-tab name="notifications" icon="notifications" :label="t('settings.tabs.notifications')" />
      <q-tab name="offline-queue" icon="sync" :label="t('settings.tabs.offlineQueue')" />
      <q-tab name="calendar-feeds" icon="calendar_month" :label="t('settings.tabs.calendarFeeds')" />
      <q-tab name="warehouse-leds" icon="developer_board" :label="t('settings.tabs.warehouseLeds')" />

      <q-tab v-if="authStore.isAdmin" name="sites" icon="warehouse" :label="t('settings.tabs.sites')" />
      <q-tab v-if="authStore.isAdmin" name="sync-log" icon="history" :label="t('settings.tabs.syncLog')" />
      <q-tab name="llm" icon="smart_toy" :label="t('settings.tabs.llm')" />
      <q-tab name="fxRates" icon="currency_exchange" :label="t('settings.tabs.fxRates')" />
      <q-tab name="about" icon="info" :label="t('settings.tabs.about')" />
    </q-tabs>

    <q-tab-panels v-model="tab" animated>
      <q-tab-panel name="auth" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <div class="row items-center q-mb-sm">
            <div class="ec-card-title col">{{ t('settings.auth.title') }}</div>
            <q-btn color="primary" icon="person_add" :label="t('settings.auth.newUser')" unelevated @click="openCreateUser" />
          </div>

          <q-table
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
                <q-badge :label="props.value" :color="roleColor(props.value)" />
              </q-td>
            </template>
            <template #body-cell-is_active="props">
              <q-td :props="props">
                <q-icon :name="props.value ? 'check_circle' : 'cancel'" :color="props.value ? 'positive' : 'negative'" />
              </q-td>
            </template>
            <template #body-cell-actions="props">
              <q-td :props="props" auto-width>
                <q-btn flat dense round icon="edit" color="primary" class="q-mr-xs" @click="openEditUser(props.row)" />
                <q-btn
                  flat
                  dense
                  round
                  icon="delete"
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
                      <q-badge :label="props.row.role" :color="roleColor(props.row.role)" />
                    </div>
                    <div class="text-caption ec-text-muted">{{ props.row.email }}</div>
                  </q-card-section>
                  <q-card-section class="q-pt-none q-pb-sm">
                    <div class="text-caption">{{ t('settings.auth.status') }}: {{ props.row.is_active ? t('settings.auth.active') : t('settings.auth.inactive') }}</div>
                  </q-card-section>
                  <q-card-actions align="right">
                    <q-btn flat dense icon="edit" color="primary" @click="openEditUser(props.row)" />
                    <q-btn
                      flat
                      dense
                      icon="delete"
                      color="negative"
                      :disable="props.row.id === authStore.me?.id"
                      @click="confirmDeleteUser(props.row)"
                    />
                  </q-card-actions>
                </q-card>
              </div>
            </template>
          </q-table>
        </q-card>

        <q-card class="ec-card q-pa-md q-mt-md">
          <div class="row items-center q-mb-sm">
            <div class="ec-card-title col">{{ t('settings.auth.apiKeys') }}</div>
            <q-btn color="primary" icon="vpn_key" :label="t('settings.auth.newApiKey')" unelevated @click="openCreateApiKey" />
          </div>

          <q-table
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
                <q-badge :label="props.value ? t('settings.auth.apiKeyAdmin') : t('settings.auth.apiKeyScoped')" :color="props.value ? 'negative' : 'primary'" />
              </q-td>
            </template>
            <template #body-cell-created_at="props">
              <q-td :props="props">{{ new Date(props.value).toLocaleDateString() }}</q-td>
            </template>
            <template #body-cell-actions="props">
              <q-td :props="props" auto-width>
                <q-btn flat dense round icon="delete" color="negative" @click="deleteApiKey(props.row)" />
              </q-td>
            </template>
            <template #item="props">
              <div class="col-12 col-sm-6 col-md-4 q-pa-xs">
                <q-card flat bordered>
                  <q-card-section class="q-pb-sm">
                    <div class="row items-center justify-between">
                      <div class="text-subtitle2">{{ props.row.name }}</div>
                      <q-badge :label="props.row.is_admin ? t('settings.auth.apiKeyAdmin') : t('settings.auth.apiKeyScoped')" :color="props.row.is_admin ? 'negative' : 'primary'" />
                    </div>
                    <div class="text-caption ec-text-muted">Created: {{ new Date(props.row.created_at).toLocaleDateString() }}</div>
                  </q-card-section>
                  <q-card-actions align="right">
                    <q-btn flat dense icon="delete" color="negative" @click="deleteApiKey(props.row)" />
                  </q-card-actions>
                </q-card>
              </div>
            </template>
          </q-table>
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
              <q-btn flat dense round icon="delete" color="negative" @click="removeGroupRoleRow(index)" />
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
              <div class="col-12 col-md-2 row items-center justify-end"><q-btn flat dense round icon="delete" color="negative" @click="removeOidcProvider(index)" /></div>
            </div>
            <div class="row q-col-gutter-sm">
              <div class="col-12 col-md-6"><q-input v-model="provider.issuer" :label="t('settings.sso.issuer')" outlined dense /></div>
              <div class="col-12 col-md-6"><q-input v-model="provider.scopes" :label="t('settings.sso.scopes')" outlined dense /></div>
              <div class="col-12 col-md-6"><q-input v-model="provider.client_id" :label="t('settings.sso.clientId')" outlined dense /></div>
              <div class="col-12 col-md-6"><q-input v-model="provider.client_secret" :label="t('settings.sso.clientSecret')" outlined dense type="password" /></div>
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
              <div class="col-12 col-md-2 row items-center justify-end"><q-btn flat dense round icon="delete" color="negative" @click="removeSamlProvider(index)" /></div>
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

          <q-banner v-if="authSsoValidationError" class="bg-warning text-dark rounded-borders q-mb-sm" dense>
            {{ authSsoValidationError }}
          </q-banner>

          <q-btn
            color="positive"
            :label="t('settings.sso.save')"
            unelevated
            :loading="authSsoSaving"
            @click="saveAuthSsoSettings"
          />
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="company" class="q-pa-none">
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
                input-debounce="0"
                @filter="filterCompanyCurrencyOptions"
              />
            </div>
            <div class="col-12 col-md-3">
              <q-input v-model="companyProfileDraft.vat_number" v-on="companyProfileAuto.typed('vat_number')" :label="t('settings.company.vatNumber')" outlined dense />
            </div>
            <div class="col-12 col-md-3">
              <q-select
                v-model="companyProfileDraft.default_language"
                v-on="companyProfileAuto.discrete('default_language')"
                :options="languageOptions"
                :label="t('settings.company.defaultLanguage')"
                outlined
                dense
                emit-value
                map-options
              />
            </div>
            <div class="col-12 col-md-6">
              <div class="text-caption ec-text-muted">{{ t('settings.company.logoHint') }}</div>
            </div>
            <div class="col-12">
              <div class="text-caption ec-text-muted">{{ t('settings.company.defaultLanguageHint') }}</div>
            </div>
          </div>

          <div class="row q-col-gutter-md q-mb-sm">
            <div v-for="slot in companyLogoSlots" :key="slot.key" class="col-12 col-md-6">
              <q-card flat bordered class="q-pa-sm">
                <div class="text-subtitle2">{{ slot.label }}</div>
                <div class="text-caption ec-text-muted q-mb-sm">{{ slot.hint }}</div>
                <div class="row q-gutter-xs q-mb-sm">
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

          <div class="row items-center q-gutter-sm q-mb-sm">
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

          <div class="row q-mt-md">
            <q-btn color="positive" icon="save" :label="t('settings.company.save')" unelevated @click="saveCompanyProfile" />
          </div>
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="custom-fields" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <div class="row items-center q-mb-sm">
            <div class="text-subtitle1 col">{{ t('settings.customFields.title') }}</div>
            <q-btn color="primary" icon="add" :label="t('settings.customFields.newField')" unelevated @click="openCreateField" />
          </div>

          <div class="row q-col-gutter-sm q-mb-sm">
            <div class="col-12 col-md-4">
              <q-select
                v-model="activeEntityType"
                :options="entityTypeOptions"
                :label="t('settings.customFields.entityType')"
                outlined
                dense
                emit-value
                map-options
              />
            </div>
          </div>

          <q-table
            :rows="filteredDefinitions"
            :columns="definitionColumns"
            row-key="id"
            :grid="compactGrid"
            :hide-header="compactGrid"
            flat
            bordered
            dense
            :loading="customFieldsStore.loading"
            :pagination="{ rowsPerPage: 50 }"
            :rows-per-page-options="[25, 50, 100, 0]"
            class="q-mb-sm"
          >
            <template #body-cell-value_type="props">
              <q-td :props="props">
                <q-badge color="primary" :label="props.value" />
              </q-td>
            </template>
            <template #body-cell-is_required="props">
              <q-td :props="props">
                <q-badge :color="props.value ? 'negative' : 'grey-7'" :label="props.value ? t('settings.customFields.required') : t('settings.customFields.optional')" />
              </q-td>
            </template>
            <template #body-cell-options="props">
              <q-td :props="props">{{ formatCustomFieldOptions(props.row.options) || '—' }}</q-td>
            </template>
            <template #body-cell-actions="props">
              <q-td :props="props" auto-width>
                <q-btn flat dense round icon="edit" color="primary" class="q-mr-xs" @click="openEditField(props.row)" />
                <q-btn flat dense round icon="delete" color="negative" @click="deleteField(props.row)" />
              </q-td>
            </template>
            <template #item="props">
              <div class="q-pa-xs col-12">
                <q-card flat bordered>
                  <q-card-section class="q-pb-sm">
                    <div class="row items-center justify-between">
                      <div class="text-subtitle2">{{ customFieldLabel(props.row.label) }}</div>
                      <q-badge color="primary" :label="props.row.value_type" />
                    </div>
                    <div class="text-caption ec-text-muted">{{ props.row.key }}</div>
                  </q-card-section>
                  <q-card-section class="q-pt-none q-pb-sm">
                    <div class="text-caption">{{ props.row.is_required ? t('settings.customFields.required') : t('settings.customFields.optional') }}</div>
                    <div class="text-caption" v-if="(props.row.options || []).length">{{ t('settings.customFields.options') }}: {{ formatCustomFieldOptions(props.row.options) }}</div>
                  </q-card-section>
                  <q-card-actions align="right">
                    <q-btn flat dense icon="edit" color="primary" @click="openEditField(props.row)" />
                    <q-btn flat dense icon="delete" color="negative" @click="deleteField(props.row)" />
                  </q-card-actions>
                </q-card>
              </div>
            </template>
          </q-table>
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="inventory" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
           <div class="ec-card-title q-mb-sm">{{ t('settings.inventory.title') }}</div>
          <div class="text-body2 q-mb-md">{{ t('settings.inventory.description') }}</div>

          <div class="text-subtitle2 q-mb-sm">{{ t('settings.inventory.locationTypeOptions') }}</div>
          <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.inventory.locationTypeOptionsHint') }}</div>

          <div class="row q-col-gutter-sm q-mb-sm">
            <div class="col-12 col-md-6">
              <q-input
                v-model="locationTypeInput"
                  :label="t('settings.inventory.addLocationType')"
                outlined
                dense
                @keyup.enter="addLocationType"
              />
            </div>
            <div class="col-12 col-md-6 row items-center q-gutter-sm">
              <q-btn color="primary" icon="add" :label="t('users.create')" unelevated @click="addLocationType" />
              <q-btn color="secondary" :label="t('settings.inventory.resetDefaults')" @click="resetLocationTypesToDefaults" />
              <q-btn color="positive" :label="t('app.actions.save')" unelevated @click="saveLocationTypes" />
            </div>
          </div>

          <div class="q-gutter-xs q-mb-md">
            <q-chip
              v-for="option in locationTypeDraft"
              :key="option"
              removable
              color="grey-3"
              text-color="dark"
              @remove="removeLocationType(option)"
            >
              {{ option }}
            </q-chip>
          </div>
        </q-card>

        <q-card class="ec-card q-pa-md q-mt-md">
          <div class="ec-card-title q-mb-sm">{{ t('settings.inventory.productBrandManufacturerDefaults') }}</div>
          <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.inventory.productBrandManufacturerDefaultsHint') }}</div>

          <div class="row q-col-gutter-sm q-mb-sm">
            <div class="col-12 col-md-6">
              <q-input
                v-model="brandOptionInput"
                  :label="t('settings.inventory.addBrandOption')"
                outlined
                dense
                @keyup.enter="addBrandOption"
              />
            </div>
            <div class="col-12 col-md-6 row items-center q-gutter-sm">
              <q-btn color="primary" icon="add" :label="t('settings.inventory.addBrand')" unelevated @click="addBrandOption" />
              <q-select
                v-model="defaultBrandDraft"
                :options="brandOptionsDraft.map(value => ({ label: value, value }))"
                :label="t('settings.inventory.defaultBrand')"
                outlined
                dense
                emit-value
                map-options
                style="min-width: 200px"
              />
            </div>
          </div>

          <div class="q-gutter-xs q-mb-sm">
            <q-chip
              v-for="option in brandOptionsDraft"
              :key="`brand-${option}`"
              removable
              color="grey-3"
              text-color="dark"
              @remove="removeBrandOption(option)"
            >
              {{ option }}
            </q-chip>
          </div>

          <div class="row q-col-gutter-sm q-mb-sm">
            <div class="col-12 col-md-6">
              <q-input
                v-model="manufacturerOptionInput"
                  :label="t('settings.inventory.addManufacturerOption')"
                outlined
                dense
                @keyup.enter="addManufacturerOption"
              />
            </div>
            <div class="col-12 col-md-6 row items-center q-gutter-sm">
              <q-btn color="primary" icon="add" :label="t('settings.inventory.addManufacturer')" unelevated @click="addManufacturerOption" />
              <q-select
                v-model="defaultManufacturerDraft"
                :options="manufacturerOptionsDraft.map(value => ({ label: value, value }))"
                :label="t('settings.inventory.defaultManufacturer')"
                outlined
                dense
                emit-value
                map-options
                style="min-width: 220px"
              />
            </div>
          </div>

          <div class="q-gutter-xs q-mb-sm">
            <q-chip
              v-for="option in manufacturerOptionsDraft"
              :key="`manufacturer-${option}`"
              removable
              color="grey-3"
              text-color="dark"
              @remove="removeManufacturerOption(option)"
            >
              {{ option }}
            </q-chip>
          </div>

          <div class="text-subtitle2 q-mb-sm">{{ t('settings.inventory.brandLinksPreferredManufacturer') }}</div>
          <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.inventory.brandLinksPreferredManufacturerHint') }}</div>
          <q-table
            :rows="brandRows"
            :columns="brandLinkColumns"
            row-key="brand"
            :grid="compactGrid"
            :hide-header="compactGrid"
            flat
            bordered
            dense
            class="q-mb-md"
            :pagination="{ rowsPerPage: 0 }"
            hide-pagination
          >
            <template #body-cell-brand="props">
              <q-td :props="props">{{ props.row.brand }}</q-td>
            </template>
            <template #body-cell-manufacturer="props">
              <q-td :props="props">
                <q-select
                  :model-value="brandManufacturerMapDraft[props.row.brand] || null"
                  :options="manufacturerOptionsDraft.map(value => ({ label: value, value }))"
                  outlined
                  dense
                  clearable
                  emit-value
                  map-options
                  @update:model-value="value => updateBrandManufacturerMap(props.row.brand, value)"
                />
              </q-td>
            </template>
            <template #body-cell-link="props">
              <q-td :props="props">
                <q-input
                  :model-value="brandLinksDraft[props.row.brand] || ''"
                  type="url"
                  outlined
                  dense
                  placeholder="https://..."
                  @update:model-value="value => updateBrandLink(props.row.brand, value)"
                />
              </q-td>
            </template>
            <template #item="props">
              <div class="q-pa-xs col-12">
                <q-card flat bordered>
                  <q-card-section class="q-pb-sm">
                    <div class="text-subtitle2">{{ props.row.brand }}</div>
                  </q-card-section>
                  <q-card-section class="q-pt-none q-pb-sm">
                    <q-select
                      :model-value="brandManufacturerMapDraft[props.row.brand] || null"
                      :options="manufacturerOptionsDraft.map(value => ({ label: value, value }))"
                      :label="t('settings.inventory.preferredManufacturer')"
                      outlined
                      dense
                      clearable
                      emit-value
                      map-options
                      class="q-mb-sm"
                      @update:model-value="value => updateBrandManufacturerMap(props.row.brand, value)"
                    />
                    <q-input
                      :model-value="brandLinksDraft[props.row.brand] || ''"
                      type="url"
                      :label="t('settings.inventory.brandLink')"
                      outlined
                      dense
                      :placeholder="t('settings.inventory.urlPlaceholder')"
                      @update:model-value="value => updateBrandLink(props.row.brand, value)"
                    />
                  </q-card-section>
                </q-card>
              </div>
            </template>
          </q-table>

          <div class="text-subtitle2 q-mb-sm">{{ t('settings.inventory.manufacturerLinks') }}</div>
          <q-table
            :rows="manufacturerRows"
            :columns="manufacturerLinkColumns"
            row-key="manufacturer"
            :grid="compactGrid"
            :hide-header="compactGrid"
            flat
            bordered
            dense
            class="q-mb-sm"
            :pagination="{ rowsPerPage: 0 }"
            hide-pagination
          >
            <template #body-cell-manufacturer="props">
              <q-td :props="props">{{ props.row.manufacturer }}</q-td>
            </template>
            <template #body-cell-link="props">
              <q-td :props="props">
                <q-input
                  :model-value="manufacturerLinksDraft[props.row.manufacturer] || ''"
                  type="url"
                  outlined
                  dense
                  :placeholder="t('settings.inventory.urlPlaceholder')"
                  @update:model-value="value => updateManufacturerLink(props.row.manufacturer, value)"
                />
              </q-td>
            </template>
            <template #item="props">
              <div class="q-pa-xs col-12">
                <q-card flat bordered>
                  <q-card-section class="q-pb-sm">
                    <div class="text-subtitle2">{{ props.row.manufacturer }}</div>
                  </q-card-section>
                  <q-card-section class="q-pt-none q-pb-sm">
                    <q-input
                      :model-value="manufacturerLinksDraft[props.row.manufacturer] || ''"
                      type="url"
                      :label="t('settings.inventory.manufacturerLink')"
                      outlined
                      dense
                      :placeholder="t('settings.inventory.urlPlaceholder')"
                      @update:model-value="value => updateManufacturerLink(props.row.manufacturer, value)"
                    />
                  </q-card-section>
                </q-card>
              </div>
            </template>
          </q-table>

          <q-banner
            v-if="productDefaultsValidationErrors.length"
            class="bg-warning text-dark rounded-borders q-mb-sm"
            dense
          >
            <div class="text-weight-medium q-mb-xs">{{ t('settings.inventory.fixProductDefaultsBeforeSaving') }}</div>
            <div v-for="error in productDefaultsValidationErrors" :key="error" class="text-caption">• {{ error }}</div>
          </q-banner>

          <q-btn
            color="positive"
            :label="t('settings.inventory.saveProductDefaults')"
            unelevated
            :disable="!canSaveProductDefaults"
            @click="saveProductDefaults"
          />
          <q-btn
            class="q-ml-sm"
            color="secondary"
            :label="t('settings.inventory.resetProductDefaults')"
            @click="resetProductDefaultsToDefaults"
          />

        </q-card>

        <q-card class="ec-card q-pa-md q-mt-md">
          <div class="ec-card-title q-mb-sm">{{ t('settings.inventory.categoryPrefillTitle') }}</div>
          <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.inventory.categoryPrefillHint') }}</div>
          <q-input
            v-model="categoryPrefillDraftText"
            type="textarea"
            autogrow
            outlined
            dense
            :rows="8"
            class="q-mb-sm"
            :label="t('settings.inventory.categoryPrefillPaths')"
            :error="categoryPrefillValidationErrors.length > 0"
            :error-message="categoryPrefillValidationErrors[0] || ''"
          />
          <q-banner
            v-if="categoryPrefillValidationErrors.length"
            class="bg-warning text-dark rounded-borders q-mb-sm"
            dense
          >
            <div class="text-weight-medium q-mb-xs">{{ t('settings.inventory.categoryPrefillIssues') }}</div>
            <div v-for="error in categoryPrefillValidationErrors" :key="error" class="text-caption">• {{ error }}</div>
          </q-banner>
          <q-banner class="bg-grey-2 text-dark rounded-borders q-mb-sm" dense>
            <div class="text-weight-medium q-mb-xs">{{ t('settings.inventory.categoryPrefillLocalizedPreview') }}</div>
            <div v-for="line in localizedCategoryPrefillPreviewLines" :key="line" class="text-caption">• {{ line }}</div>
          </q-banner>
          <div class="row q-gutter-sm q-mb-md">
            <q-btn color="secondary" :label="t('settings.inventory.resetCategoryDefaults')" @click="resetCategoryPrefillToDefaults" />
            <q-btn
              color="positive"
              :label="t('settings.inventory.saveCategoryPrefill')"
              unelevated
              :disable="!canSaveCategoryPrefill"
              @click="saveCategoryPrefill"
            />
          </div>
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="cases" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <div class="ec-card-title q-mb-sm">{{ t('cases.title') }}</div>
          <div class="text-caption text-grey q-mb-md">{{ t('cases.settingsHelp') }}</div>

          <div class="text-subtitle2 q-mb-sm">{{ t('cases.buffersTitle') }}</div>
          <div class="row q-col-gutter-sm q-mb-md">
            <div class="col-12 col-md-3">
              <CalcInput live integer v-model="caseSettingsDraft.dateBuffers.pre_days" :min="0" :max="30"
                       :label="t('cases.preDays')" outlined dense />
            </div>
            <div class="col-12 col-md-3">
              <CalcInput live integer v-model="caseSettingsDraft.dateBuffers.post_days" :min="0" :max="30"
                       :label="t('cases.postDays')" outlined dense />
            </div>
          </div>

          <div class="text-subtitle2 q-mb-sm">{{ t('cases.rulesTitle') }}</div>
          <CaseRulesEditor v-model="caseSettingsDraft.rules" :products="inventoryStore.products" />
        </q-card>
        <div class="row justify-end q-mt-md">
          <q-btn color="positive" icon="save" :label="t('app.actions.save')" unelevated
                 :loading="caseSettingsSaving" @click="saveCaseSettings" />
        </div>
      </q-tab-panel>

      <q-tab-panel name="integrations" class="q-pa-none">
         <q-card class="ec-card q-pa-md">
           <div class="ec-card-title q-mb-sm">{{ t('settings.integrations.title') }}</div>
           <div class="text-body2 q-mb-md">{{ t('settings.integrations.description') }}</div>
         </q-card>

         <StagewireInstancesCard />

         <q-card class="ec-card q-pa-md q-mt-md">
           <div class="row items-center justify-between q-mb-sm">
             <div class="ec-card-title">{{ t('settings.integrations.eventoryInstances') }}</div>
             <q-btn color="secondary" icon="add" :label="t('settings.integrations.addInstance')" dense unelevated @click="addEventoryInstance" />
           </div>
           <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.integrations.eventoryInstancesHint') }}</div>

           <div
             v-for="(instance, index) in integrationsDraft.eventory_instances"
             :key="instance._draftKey || index"
             class="ec-card ec-card--inset q-pa-md q-mb-md"
           >
            <div class="row q-col-gutter-sm q-mb-sm">
              <div class="col-12 col-md-4">
                <q-input
                  v-model="instance.name"
                  :label="t('settings.integrations.instanceName')"
                  outlined
                  dense
                  @update:model-value="value => onEventoryInstanceNameInput(index, value)"
                />
              </div>
              <div class="col-12 col-md-4">
                <q-input
                  v-model="instance.id"
                  :label="t('settings.integrations.instanceKey')"
                  outlined
                  dense
                  :hint="t('settings.integrations.instanceKeyHint')"
                  @update:model-value="value => onEventoryInstanceIdInput(index, value)"
                  @blur="() => onEventoryInstanceIdBlur(index)"
                />
              </div>
              <div class="col-12 col-md-4 row items-center justify-end">
                <q-toggle v-model="instance.enabled" :label="t('settings.sso.enabled')" color="primary" class="q-mr-sm" />
                <q-btn flat dense icon="delete" color="negative" :disable="integrationsDraft.eventory_instances.length <= 1" @click="removeEventoryInstance(index)" />
              </div>
            </div>
            <div class="row q-col-gutter-sm q-mb-sm">
              <div class="col-12 col-md-3">
                <q-select
                  v-model="instance.sync_interval_minutes"
                  :options="integrationSyncIntervalOptions"
                  :label="t('settings.integrations.syncInterval')"
                  outlined
                  dense
                  emit-value
                  map-options
                />
              </div>
              <div class="col-12 col-md-3">
                <q-input v-model="instance.supplier_name" :label="t('settings.integrations.supplierName')" :hint="t('settings.integrations.supplierNameHint')" outlined dense />
              </div>
              <div class="col-12 col-md-3">
                <q-input v-model="instance.api_url" :label="t('settings.integrations.apiUrl')" outlined dense :placeholder="t('settings.integrations.apiUrlPlaceholder')" />
              </div>
              <div class="col-12 col-md-3">
                <q-input v-model="instance.api_key" :label="t('settings.integrations.apiKey')" outlined dense type="password" autocomplete="new-password" :placeholder="instance.has_api_key && !instance.api_key ? t('settings.secretSaved') : ''" />
              </div>
              <div class="col-12 col-md-3">
                <q-input v-model="instance.username" :label="t('settings.integrations.username')" outlined dense />
              </div>
              <div class="col-12 col-md-3">
                <q-input v-model="instance.password" :label="t('settings.integrations.password')" outlined dense type="password" autocomplete="new-password" :placeholder="instance.has_password && !instance.password ? t('settings.secretSaved') : ''" />
              </div>
              <div class="col-12 col-md-3">
                <q-input v-model="instance.token_endpoint" :label="t('settings.integrations.tokenEndpoint')" outlined dense :placeholder="t('settings.integrations.tokenEndpointPlaceholder')" />
              </div>
              <div class="col-12 col-md-3">
                <CalcInput live nullable v-model="instance.price_margin_percent" :min="0" :label="t('settings.integrations.priceMarginPercent')" outlined dense />
              </div>
            </div>
            <div class="row q-col-gutter-sm q-mb-sm">
              <div class="col-12 col-md-3">
                <q-toggle v-model="instance.create_jobs" :label="t('settings.integrations.createEventoryJobs')" color="primary" />
              </div>
              <div v-if="instance.create_jobs" class="col-12 col-md-4">
                <q-input v-model="instance.rental_customer_id" :label="t('settings.integrations.rentalCustomerId')" :hint="t('settings.integrations.rentalCustomerIdHint')" outlined dense />
              </div>
            </div>
            <div class="row items-center q-gutter-sm">
              <q-btn
                color="secondary"
                icon="wifi_tethering"
                :label="t('settings.integrations.testConnection')"
                unelevated
                :loading="isIntegrationTesting('eventory', instance.id)"
                @click="testIntegration('eventory', instance, instance.id)"
              />
              <q-btn
                color="primary"
                icon="preview"
                :label="t('settings.integrations.previewProducts')"
                unelevated
                :loading="isEventoryPreviewLoading(instance.id)"
                @click="previewEventoryProducts(instance.id)"
              />
              <q-btn
                color="accent"
                icon="sync"
                :label="t('settings.integrations.syncNow')"
                unelevated
                :loading="isEventorySyncLoading(instance.id)"
                @click="syncEventoryProducts(instance.id)"
              />
              <q-badge
                :class="integrationHealth('eventory', instance.id).chipClass"
                :label="integrationHealth('eventory', instance.id).label"
              />
              <span v-if="integrationResult('eventory', instance.id)" class="text-caption ec-text-muted">
                {{ integrationResult('eventory', instance.id).message }}
              </span>
            </div>
            <div v-if="eventoryPreviewResult(instance.id)" class="text-caption ec-text-muted q-mt-xs">
              {{ t('settings.integrations.previewCount', { count: eventoryPreviewResult(instance.id).count }) }}
            </div>
            <q-table
              v-if="eventoryPreviewResult(instance.id)?.products?.length"
              :rows="eventoryPreviewResult(instance.id).products.slice(0, 8)"
              :columns="eventoryPreviewColumns"
              row-key="id"
              dense
              flat
              bordered
              hide-pagination
              class="q-mt-sm"
            />
            <div v-if="eventorySyncResult(instance.id)" class="text-caption ec-text-muted q-mt-xs">
              {{ eventorySyncResult(instance.id).message }}
            </div>
            <q-banner
              v-if="isEventorySyncLoading(instance.id)"
              class="bg-info text-white rounded-borders q-mt-sm"
              dense
            >
              <div class="text-caption q-mb-xs">{{ eventorySyncProgressLabel(instance.id) }}</div>
              <q-linear-progress
                :value="eventorySyncProgress(instance.id) / 100"
                color="white"
                track-color="rgba(255,255,255,0.35)"
              />
            </q-banner>
            <div class="text-caption ec-text-muted q-mt-xs">
              {{ t('settings.integrations.lastSync') }}: {{ eventorySyncStamp(instance) }}
            </div>
          </div>

           <div class="row justify-end q-mt-sm">
             <q-btn color="positive" :label="t('settings.integrations.eventory.save')" unelevated :loading="integrationsSaving" @click="saveIntegrations" />
           </div>
         </q-card>

         <q-card class="ec-card q-pa-md q-mt-md">
           <div class="row items-center justify-between q-mb-sm">
             <div class="ec-card-title">{{ t('settings.integrations.productionplanner.title') }}</div>
             <q-toggle
               v-model="integrationsDraft.productionplanner.enabled"
               :label="t('settings.integrations.productionplanner.enabled')"
               color="primary"
             />
           </div>
           <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.integrations.productionplanner.description') }}</div>

            <div class="row q-col-gutter-sm q-mb-sm">
               <div class="col-12 col-md-6">
                 <q-input
                   v-model="integrationsDraft.productionplanner.api_key"
                  :label="t('settings.integrations.productionplanner.apiKey')"
                  :placeholder="integrationsDraft.productionplanner.has_api_key && !integrationsDraft.productionplanner.api_key ? t('settings.integrations.productionplanner.apiKeySaved') : t('settings.integrations.productionplanner.apiKeyPlaceholder')"
                  :hint="integrationsDraft.productionplanner.has_api_key && !integrationsDraft.productionplanner.api_key ? t('settings.integrations.productionplanner.apiKeySavedHint') : t('settings.integrations.productionplanner.apiKeyHint')"
                  outlined
                  dense
                  type="password"
                />
              </div>
              <div class="col-12 col-md-6">
                <q-input
                  v-model="integrationsDraft.productionplanner.base_url"
                  :label="t('settings.integrations.productionplanner.baseUrl')"
                  :placeholder="t('settings.integrations.productionplanner.baseUrlDefault')"
                  outlined
                  dense
                />
              </div>
            </div>
            <div v-if="integrationsDraft.productionplanner.enabled" class="row items-center q-gutter-sm">
              <q-btn
                color="secondary"
                icon="wifi_tethering"
                :label="t('settings.integrations.productionplanner.connectionTest')"
                unelevated
                :loading="isIntegrationTesting('productionplanner', 'productionplanner')"
                @click="testIntegration('productionplanner', integrationsDraft.productionplanner, 'productionplanner')"
              />
              <q-badge
                :class="integrationHealth('productionplanner', 'productionplanner').chipClass"
                :label="integrationHealth('productionplanner', 'productionplanner').label"
              />
              <span v-if="integrationResult('productionplanner', 'productionplanner')" class="text-caption ec-text-muted">
                {{ integrationResult('productionplanner', 'productionplanner').message }}
              </span>
            </div>
             <div class="row justify-end q-mt-sm">
               <q-btn color="positive" :label="t('settings.integrations.productionplanner.save')" unelevated :loading="integrationsSaving" @click="saveProductionPlanner" />
             </div>
         </q-card>

         <q-card class="ec-card q-pa-md q-mt-md">
           <div class="row items-center justify-between q-mb-sm">
             <div class="ec-card-title">{{ t('settings.integrations.twenty.title') }}</div>
             <q-toggle
               v-model="twentyDraft.enabled"
               :label="t('settings.integrations.twenty.enabled')"
               color="primary"
             />
           </div>
           <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.integrations.twenty.description') }}</div>

            <div class="row q-col-gutter-sm q-mb-sm">
               <div class="col-12 col-md-5">
                 <q-input
                   v-model="twentyDraft.api_key"
                  :label="t('settings.integrations.twenty.apiKey')"
                  :placeholder="twentyDraft.has_api_key && !twentyDraft.api_key ? t('settings.integrations.twenty.apiKeySaved') : t('settings.integrations.twenty.apiKeyPlaceholder')"
                  :hint="twentyDraft.has_api_key && !twentyDraft.api_key ? t('settings.integrations.twenty.apiKeySavedHint') : t('settings.integrations.twenty.apiKeyHint')"
                  outlined
                  dense
                  type="password"
                />
              </div>
              <div class="col-12 col-md-5">
                <q-input
                  v-model="twentyDraft.base_url"
                  :label="t('settings.integrations.twenty.baseUrl')"
                  :placeholder="t('settings.integrations.twenty.baseUrlDefault')"
                  outlined
                  dense
                />
              </div>
              <div class="col-12 col-md-2">
                <q-select
                  v-model="twentyDraft.sync_interval_minutes"
                  :options="integrationSyncIntervalOptions"
                  :label="t('settings.integrations.twenty.syncInterval')"
                  outlined
                  dense
                  emit-value
                  map-options
                />
              </div>
            </div>
            <div class="row q-col-gutter-sm q-mb-sm">
              <div class="col-12 col-md-6">
                <q-input
                  v-model="twentyDraft.webhook_secret"
                  :label="t('settings.integrations.twenty.webhookSecret')"
                  :placeholder="twentyDraft.has_webhook_secret && !twentyDraft.webhook_secret ? t('settings.integrations.twenty.webhookSecretSaved') : t('settings.integrations.twenty.webhookSecretPlaceholder')"
                  :hint="twentyDraft.has_webhook_secret && !twentyDraft.webhook_secret ? t('settings.integrations.twenty.webhookSecretSavedHint') : t('settings.integrations.twenty.webhookSecretHint')"
                  outlined
                  dense
                  type="password"
                >
                  <template #append>
                    <q-btn flat dense icon="autorenew" size="sm" color="secondary" @click="generateWebhookSecret" :title="t('settings.integrations.twenty.generateSecret')" />
                  </template>
                </q-input>
              </div>
              <div class="col-12 col-md-6">
                <q-input
                  v-model="twentyDraft.webhook_base_url"
                  :label="t('settings.integrations.twenty.webhookBaseUrl')"
                  :placeholder="twentyDraft.default_webhook_base_url || t('settings.integrations.twenty.webhookBaseUrlPlaceholder')"
                  :hint="twentyDraft.webhook_base_url_is_env ? t('settings.integrations.twenty.webhookBaseUrlLockedHint') : t('settings.integrations.twenty.webhookBaseUrlHint')"
                  :disable="twentyDraft.webhook_base_url_is_env"
                  outlined
                  dense
                  clearable
                />
              </div>
            </div>
            <div v-if="twentyDraft.enabled" class="row items-center q-gutter-sm q-mb-sm">
              <q-btn
                color="secondary"
                icon="wifi_tethering"
                :label="t('settings.integrations.twenty.testConnection')"
                unelevated
                :loading="twentyTesting"
                @click="testTwentyConnection"
              />
              <q-badge
                :class="integrationHealth('twenty', 'twenty').chipClass"
                :label="integrationHealth('twenty', 'twenty').label"
              />
              <span v-if="twentyTestResult" class="text-caption ec-text-muted">
                {{ twentyTestResult.message }}
                <template v-if="twentyTestResult.workspace_name"> — {{ twentyTestResult.workspace_name }}</template>
              </span>
            </div>

            <template v-if="twentyDraft.enabled">
              <q-separator class="q-my-sm" />

              <div class="text-subtitle2 q-mb-sm">{{ t('settings.integrations.twenty.syncStatus') }}</div>
              <div v-if="twentySyncStatus" class="row q-col-gutter-sm q-mb-sm">
                <div class="col-12 col-md-4">
                  <div class="text-caption ec-text-muted">{{ t('settings.integrations.twenty.lastSync') }}</div>
                  <div>{{ twentySyncStatus.last_sync_at ? new Date(twentySyncStatus.last_sync_at).toLocaleString() : t('settings.integrations.twenty.never') }}</div>
                </div>
                <div class="col-12 col-md-4">
                  <div class="text-caption ec-text-muted">{{ t('settings.integrations.twenty.totalSynced') }}</div>
                  <div>{{ twentySyncStatus.total_synced }}</div>
                </div>
                <div class="col-12 col-md-4">
                  <div class="text-caption ec-text-muted">{{ t('settings.integrations.twenty.totalFailed') }}</div>
                  <div :class="twentySyncStatus.total_failed > 0 ? 'text-negative' : ''">{{ twentySyncStatus.total_failed }}</div>
                </div>
                <div v-if="twentySyncStatus.next_sync_at" class="col-12">
                  <div class="text-caption ec-text-muted">{{ t('settings.integrations.twenty.nextSync') }}</div>
                  <div>{{ new Date(twentySyncStatus.next_sync_at).toLocaleString() }}</div>
                </div>
              </div>
              <div class="row items-center q-gutter-sm q-mb-sm">
                <q-btn
                  color="accent"
                  icon="sync"
                  :label="t('settings.integrations.twenty.syncNow')"
                  unelevated
                  :loading="twentySyncing"
                  :disable="twentySyncJob?.status === 'running'"
                  @click="triggerTwentySync"
                />
                <q-btn
                  v-if="twentyDraft.enabled"
                  color="secondary"
                  icon="schema"
                  :label="t('settings.integrations.twenty.runSchemaSetup')"
                  unelevated
                  :loading="twentySchemaProvisioning"
                  :disable="twentySchemaJob?.status === 'running' || twentySchemaJob?.status === 'pending'"
                  @click="provisionTwentySchema"
                />
                <q-badge
                  v-if="twentyDraft.schema_provisioned"
                  color="positive"
                  :label="t('settings.integrations.twenty.schemaProvisioned')"
                />
              </div>
              <div v-if="twentySchemaJob && ['pending', 'running'].includes(twentySchemaJob.status)" class="q-mb-sm">
                <q-linear-progress
                  :value="twentySchemaJob.total ? twentySchemaJob.processed / twentySchemaJob.total : 0"
                  :indeterminate="!twentySchemaJob.total"
                  color="secondary"
                  class="q-mt-xs"
                />
                <div class="text-caption ec-text-muted q-mt-xs">
                  {{ t('settings.integrations.twenty.schemaProvisioning', {
                    stage: twentySchemaJob.stage || t('settings.integrations.twenty.syncQueued'),
                    processed: twentySchemaJob.processed ?? 0,
                    total: twentySchemaJob.total ?? '?'
                  }) }}
                  <span v-if="twentySchemaJob.message"> — {{ twentySchemaJob.message }}</span>
                </div>
              </div>
              <div v-if="twentySyncJob && ['pending', 'running'].includes(twentySyncJob.status)" class="q-mb-sm">
                <q-linear-progress
                  :value="twentySyncJob.total ? twentySyncJob.processed / twentySyncJob.total : 0"
                  color="accent"
                  class="q-mt-xs"
                  :indeterminate="!twentySyncJob.total"
                />
                <div class="text-caption ec-text-muted q-mt-xs">
                  {{ t('settings.integrations.twenty.syncProgress', {
                    stage: twentySyncJob.stage || t('settings.integrations.twenty.syncQueued'),
                    processed: twentySyncJob.processed ?? 0,
                    total: twentySyncJob.total ?? '?'
                  }) }}
                  <span v-if="twentySyncJob.synced || twentySyncJob.failed">
                    — {{ t('settings.integrations.twenty.syncCounts', {
                      synced: twentySyncJob.synced ?? 0,
                      failed: twentySyncJob.failed ?? 0
                    }) }}
                  </span>
                </div>
              </div>
              <div v-if="twentySyncStatus?.recent_logs?.length" class="q-mt-sm">
                <div class="text-caption ec-text-muted q-mb-xs">{{ t('settings.integrations.twenty.recentLogs') }}</div>
                <q-table
                  :rows="twentySyncStatus.recent_logs.slice(0, 10)"
                  :columns="twentyLogColumns"
                  row-key="id"
                  dense
                  flat
                  bordered
                  hide-pagination
                />
              </div>
            </template>

             <div class="row justify-end q-mt-sm">
               <q-btn color="positive" :label="t('settings.integrations.twenty.save')" unelevated :loading="integrationsSaving" @click="saveTwentyConfig" />
             </div>
         </q-card>

         <q-card class="ec-card q-pa-md q-mt-md">
           <div class="row items-center justify-between q-mb-sm">
             <div class="ec-card-title">{{ t('settings.integrations.stockwire.title') }}</div>
             <div class="row q-gutter-xs">
               <q-btn color="primary" icon="person_add" :label="t('settings.integrations.stockwire.pairing.inviteButton')" dense unelevated no-caps @click="openPairing('invite')" />
               <q-btn color="primary" outline icon="link" :label="t('settings.integrations.stockwire.pairing.connectButton')" dense no-caps @click="openPairing('connect')" />
               <q-btn color="secondary" icon="add" :label="t('settings.integrations.stockwire.addInstance')" dense unelevated @click="addStockwireInstance" />
             </div>
           </div>
           <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.integrations.stockwire.description') }}</div>

          <div
            v-for="(instance, index) in integrationsDraft.stockwire_instances"
            :key="instance.id || index"
            class="ec-card ec-card--inset q-pa-md q-mb-md"
          >
            <div class="row q-col-gutter-sm q-mb-sm">
              <div class="col-12 col-md-4">
                <q-input
                  v-model="instance.name"
                  :label="t('settings.integrations.stockwire.instanceName')"
                  outlined
                  dense
                />
              </div>
              <div class="col-12 col-md-4">
                <q-input
                  v-model="instance.id"
                  :label="t('settings.integrations.stockwire.instanceKey')"
                  outlined
                  dense
                  :hint="t('settings.integrations.stockwire.instanceKeyHint')"
                />
              </div>
              <div class="col-12 col-md-4 row items-center justify-end">
                <q-toggle v-model="instance.enabled" :label="t('settings.sso.enabled')" color="primary" class="q-mr-sm" />
                <q-btn flat dense icon="delete" color="negative" @click="removeStockwireInstance(index)" />
              </div>
            </div>
            <div class="row q-col-gutter-sm q-mb-sm">
              <div class="col-12 col-md-6">
                <q-input
                  v-model="instance.api_url"
                  :label="t('settings.integrations.stockwire.apiUrl')"
                  outlined
                  dense
                  :placeholder="t('settings.integrations.stockwire.apiUrlPlaceholder')"
                />
              </div>
              <div class="col-12 col-md-6">
                <q-input
                  v-model="instance.api_key"
                  :label="t('settings.integrations.stockwire.apiKey')"
                  :hint="t('settings.integrations.stockwire.apiKeyHint')"
                  outlined
                  dense
                  type="password"
                />
              </div>
              <div class="col-12 col-md-6">
                <q-select
                  v-model="instance.supplier_company_id"
                  :options="companiesStore.companies.map(c => ({ label: c.name, value: c.id }))"
                  :label="t('settings.integrations.stockwire.supplierCustomer')"
                  :hint="t('settings.integrations.stockwire.supplierCustomerHint')"
                  outlined
                  dense
                  emit-value
                  map-options
                  clearable
                />
              </div>
              <div class="col-12 col-md-6">
                <q-input
                  v-model="instance.remote_customer_id"
                  :label="t('settings.integrations.stockwire.remoteCustomerId')"
                  :hint="t('settings.integrations.stockwire.remoteCustomerIdHint')"
                  outlined
                  dense
                />
              </div>
            </div>
            <div class="row q-col-gutter-md q-mb-sm">
              <div class="col-12">
                <q-toggle
                  :model-value="!!(instance.create_subrent_jobs && instance.accept_subrent_jobs)"
                  :label="t('settings.integrations.stockwire.subrentBothWays')"
                  color="primary"
                  @update:model-value="setSubrentBothWays(instance, $event)"
                />
              </div>
              <div class="col-12 col-md-6">
                <q-toggle v-model="instance.create_subrent_jobs" :label="t('settings.integrations.stockwire.createSubrentJobs')" color="primary" />
              </div>
              <div class="col-12 col-md-6">
                <q-toggle v-model="instance.accept_subrent_jobs" :label="t('settings.integrations.stockwire.acceptSubrentJobs')" color="primary" />
              </div>
              <div class="col-12 text-caption ec-text-muted">
                {{ t('settings.integrations.stockwire.subrentPermissionHint') }}
              </div>
            </div>
            <div class="q-mb-sm">
              <div class="row items-center q-mb-xs">
                <div class="text-caption ec-text-muted col">{{ t('settings.integrations.stockwire.productMappings') }}</div>
                <q-btn
                  dense
                  unelevated
                  no-caps
                  color="primary"
                  icon="auto_fix_high"
                  :disable="!instance.has_api_key || !instance.api_url"
                  :label="t('settings.integrations.stockwire.mapping.open')"
                  @click="openMapping(instance)"
                />
              </div>
              <div
                v-for="(mapping, mappingIndex) in instance.product_mappings"
                :key="`${instance.id}-mapping-${mappingIndex}`"
                class="row q-col-gutter-sm items-center q-mb-xs"
              >
                <div class="col-12 col-md-5">
                  <q-select
                    v-model="mapping.local_product_id"
                    :options="stockwireMappingProductOptions(instance, mapping)"
                    :label="t('settings.integrations.stockwire.localProduct')"
                    outlined
                    dense
                    emit-value
                    map-options
                    clearable
                  />
                </div>
                <div class="col-10 col-md-5">
                  <q-input
                    v-model="mapping.remote_product_sku"
                    :label="t('settings.integrations.stockwire.remoteRentalSku')"
                    outlined
                    dense
                  />
                </div>
                <div class="col-2 col-md-2">
                  <q-btn flat dense round icon="delete" color="negative" @click="removeStockwireProductMapping(instance, mappingIndex)" />
                </div>
              </div>
              <q-btn
                flat
                dense
                no-caps
                icon="add"
                color="secondary"
                :label="t('settings.integrations.stockwire.addProductMapping')"
                @click="addStockwireProductMapping(instance)"
              />
            </div>
            <div class="row items-center q-gutter-sm q-mb-sm">
              <q-btn
                color="secondary"
                icon="wifi_tethering"
                :label="t('settings.integrations.stockwire.testConnection')"
                unelevated
                :loading="isStockwireTesting(instance.id)"
                @click="testStockwireConnection(instance, instance.id)"
              />
              <q-badge
                v-if="instance.link_status"
                :class="partnerLinkBadge(instance).chipClass"
                :label="partnerLinkBadge(instance).label"
              />
              <q-badge
                v-else
                :class="integrationHealth('stockwire', instance.id).chipClass"
                :label="integrationHealth('stockwire', instance.id).label"
              />
              <span v-if="stockwireTestResult(instance.id)" class="text-caption ec-text-muted">
                {{ stockwireTestResult(instance.id).message }}
              </span>
              <span v-if="instance.link_last_ok_at" class="text-caption ec-text-muted">
                {{ t('settings.integrations.stockwire.link.lastContact', { when: formatLinkTime(instance.link_last_ok_at) }) }}
              </span>
            </div>
            <div class="row items-center q-gutter-sm q-mb-sm">
              <q-btn
                color="accent"
                icon="sync"
                unelevated
                :label="t('settings.integrations.stockwire.catalogSync.button')"
                :disable="!instance.has_api_key || !instance.api_url"
                :loading="!!partnerSyncing[instance.id]"
                @click="syncPartnerCatalog(instance)"
              />
              <q-select
                v-model="instance.catalog_sync_interval_minutes"
                :options="partnerSyncIntervalOptions"
                :label="t('settings.integrations.stockwire.catalogSync.interval')"
                outlined
                dense
                emit-value
                map-options
                style="min-width: 190px"
              />
              <span class="text-caption ec-text-muted">
                <template v-if="partnerSyncing[instance.id]">{{ instance.catalog_sync_message || t('settings.integrations.stockwire.catalogSync.running') }}</template>
                <template v-else-if="instance.catalog_last_sync_at">
                  {{ t('settings.integrations.stockwire.catalogSync.last', {
                    when: formatLinkTime(instance.catalog_last_sync_at),
                    total: instance.catalog_last_total,
                    imported: instance.catalog_last_imported,
                    updated: instance.catalog_last_updated,
                    skipped: instance.catalog_last_skipped,
                  }) }}
                </template>
                <template v-else>{{ instance.catalog_sync_message || t('settings.integrations.stockwire.catalogSync.never') }}</template>
              </span>
            </div>
            <div class="q-mb-sm">
              <div class="text-caption ec-text-muted q-mb-xs">{{ t('settings.integrations.stockwire.searchRemoteCustomers') }}</div>
              <div class="row q-col-gutter-sm">
                <div class="col-12 col-md-8">
                  <q-input
                    v-model="stockwireSearchQuery[instance.id]"
                    :placeholder="t('settings.integrations.stockwire.searchPlaceholder')"
                    outlined
                    dense
                    @keyup.enter="searchStockwireCustomers(instance.id, stockwireSearchQuery[instance.id])"
                  >
                    <template #append>
                      <q-btn
                        flat
                        dense
                        round
                        icon="search"
                        :loading="stockwireSearchLoading[instance.id]"
                        @click="instance.api_url ? searchStockwireCustomers(instance.id, stockwireSearchQuery[instance.id]) : $q.notify({ type: 'warning', message: t('settings.integrations.stockwire.noApiUrl') })"
                      />
                    </template>
                  </q-input>
                </div>
              </div>
              <div v-if="stockwireSearchResults[instance.id]" class="q-mt-sm">
                <div v-if="!stockwireSearchResults[instance.id].customers.length" class="text-caption ec-text-muted">
                  {{ t('settings.integrations.stockwire.noSearchResults') }}
                </div>
                <div v-else class="text-caption ec-text-muted q-mb-xs">
                  {{ t('settings.integrations.stockwire.searchResults', { count: stockwireSearchResults[instance.id].count }) }}
                </div>
                <q-list v-if="stockwireSearchResults[instance.id].customers.length" dense bordered separator class="rounded-borders">
                  <q-item
                    v-for="customer in stockwireSearchResults[instance.id].customers.slice(0, 10)"
                    :key="customer.id"
                    clickable
                    @click="instance.remote_customer_id = String(customer.id)"
                  >
                    <q-item-section>
                      <q-item-label>{{ customer.name }}</q-item-label>
                      <q-item-label caption>{{ [customer.email, customer.city, customer.country].filter(Boolean).join(' · ') }}</q-item-label>
                    </q-item-section>
                    <q-item-section side>
                      <q-btn flat dense size="sm" icon="person_pin" :label="t('settings.integrations.stockwire.selectAsMyId')" @click.stop="instance.remote_customer_id = String(customer.id)" />
                    </q-item-section>
                  </q-item>
                </q-list>
              </div>
            </div>
          </div>

          <div v-if="integrationsDraft.stockwire_instances.length" class="row justify-end q-mt-sm">
            <q-btn
              color="positive"
              :label="t('settings.integrations.stockwire.save')"
              unelevated
              :loading="integrationsSaving"
              :disable="hasIncompleteStockwireMappings"
              @click="saveStockwireInstances"
            />
          </div>
        </q-card>
      </q-tab-panel>

       <q-tab-panel name="email" class="q-pa-none">
         <q-card class="ec-card q-pa-md">
           <div class="ec-card-title q-mb-sm">{{ t('settings.email.title') }}</div>
           <div class="text-body2 q-mb-md">{{ t('settings.email.description') }}</div>

           <q-banner v-if="settingsStore.smtpSettings.env_managed" class="bg-info text-white q-mb-md rounded-borders" dense>
             {{ t('settings.email.envManagedBanner') }}
           </q-banner>
         </q-card>

         <q-form @submit.prevent="saveSmtpSettings" class="q-mt-md">
           <q-card class="ec-card ec-card--inset q-pa-md q-mb-md">
             <div class="ec-card-title q-mb-sm">{{ t('settings.email.resendTitle') }}</div>
            <div class="row q-col-gutter-sm q-mb-md">
              <div class="col-12">
                <q-input
                  v-model="smtpDraft.resend_api_key"
                  :label="t('settings.email.resendApiKey')"
                  :placeholder="settingsStore.smtpSettings.has_resend_api_key && !smtpDraft.resend_api_key ? t('settings.secretSaved') : ''"
                  type="password"
                  outlined
                  dense
                  :disable="settingsStore.smtpSettings.env_managed"
                  autocomplete="new-password"
                />
              </div>
             </div>
           </q-card>

           <q-card class="ec-card ec-card--inset q-pa-md q-mb-md">
             <div class="ec-card-title q-mb-sm">{{ t('settings.email.connection') }}</div>
            <div class="row q-col-gutter-sm q-mb-md">
              <div class="col-12 col-md-6">
                <q-input
                  v-model="smtpDraft.host"
                  :label="t('settings.email.host')"
                  outlined
                  dense
                  :disable="settingsStore.smtpSettings.env_managed"
                  :hint="settingsStore.smtpSettings.env_managed ? t('settings.email.envManaged') : ''"
                />
              </div>
              <div class="col-12 col-md-3">
                <CalcInput live integer
                  v-model="smtpDraft.port"
                  :label="t('settings.email.port')"
                  outlined
                  dense
                  :disable="settingsStore.smtpSettings.env_managed"
                  :min="1"
                  :max="65535"
                />
              </div>
              <div class="col-12 col-md-3" style="padding-top: 18px">
                <q-toggle
                  v-model="smtpDraft.use_tls"
                  :label="t('settings.email.useTls')"
                  color="primary"
                  :disable="settingsStore.smtpSettings.env_managed"
                />
              </div>
             </div>
           </q-card>

           <q-card class="ec-card ec-card--inset q-pa-md q-mb-md">
             <div class="ec-card-title q-mb-sm">{{ t('settings.email.senderInfo') }}</div>
            <div class="row q-col-gutter-sm q-mb-md">
              <div class="col-12 col-md-4">
                <q-input
                  v-model="smtpDraft.username"
                  :label="t('settings.email.username')"
                  outlined
                  dense
                  :disable="settingsStore.smtpSettings.env_managed"
                />
              </div>
              <div class="col-12 col-md-4">
                <q-input
                  v-model="smtpDraft.password"
                  :label="t('settings.email.password')"
                  :placeholder="settingsStore.smtpSettings.has_password && !smtpDraft.password ? t('settings.secretSaved') : ''"
                  type="password"
                  outlined
                  dense
                  :disable="settingsStore.smtpSettings.env_managed"
                  autocomplete="new-password"
                />
              </div>
              <div class="col-12 col-md-4">
                <q-input
                  v-model="smtpDraft.from_email"
                  :label="t('settings.email.fromEmail')"
                  type="email"
                  outlined
                  dense
                  :disable="settingsStore.smtpSettings.env_managed"
                />
              </div>
              <div class="col-12 col-md-4">
                <q-input
                  v-model="smtpDraft.from_name"
                  :label="t('settings.email.fromName')"
                  outlined
                  dense
                  :disable="settingsStore.smtpSettings.env_managed"
                />
              </div>
            </div>

            <q-banner v-if="smtpError" class="bg-negative text-white q-mb-md rounded-borders" dense>
              {{ smtpError }}
            </q-banner>

            <div class="row items-center q-gutter-sm q-mb-md">
              <q-btn
                v-if="!settingsStore.smtpSettings.env_managed"
                type="submit"
                color="positive"
                :label="t('settings.email.save')"
                unelevated
                :loading="smtpSaving"
              />
              <q-input
                v-model="smtpTestEmail"
                :label="t('settings.email.testEmailPlaceholder')"
                outlined
                dense
                type="email"
                class="col"
                :disable="smtpTesting"
              />
              <q-btn
                color="secondary"
                icon="send"
                :label="t('settings.email.testEmail')"
                unelevated
                :loading="smtpTesting"
                :disable="!smtpTestEmail || !smtpTestEmail.includes('@')"
                @click="testSmtpSettings"
              />
             </div>
           </q-card>
           </q-form>
       </q-tab-panel>

      <q-tab-panel name="notifications" class="q-pa-none">
        <NotificationsSettings />
      </q-tab-panel>

      <q-tab-panel name="offline-queue" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <div class="row items-center q-mb-sm">
            <div class="text-subtitle1 col">{{ t('settings.offlineQueue.title') }}</div>
            <q-badge :color="offlineOnline ? 'positive' : 'warning'" :label="offlineOnline ? t('settings.offlineQueue.online') : t('settings.offlineQueue.offline')" class="q-mr-sm" />
            <q-btn flat dense icon="refresh" :label="t('app.actions.refresh')" @click="loadOfflineQueue" class="q-mr-sm" />
            <q-btn color="primary" dense unelevated icon="cloud_upload" :label="t('settings.offlineQueue.flushNow')" :loading="offlineQueueFlushing" @click="flushOfflineQueueNow" class="q-mr-sm" />
            <q-btn
              color="warning"
              dense
              unelevated
              icon="replay"
              :label="t('settings.offlineQueue.retryFailed')"
              :loading="offlineQueueRetryingFailed"
              :disable="!offlineQueueFailedIds.length"
              @click="retryFailedOfflineQueue"
              class="q-mr-sm"
            />
            <q-btn
              color="deep-orange"
              dense
              unelevated
              icon="rule_folder"
              :label="t('settings.offlineQueue.clearBlocked')"
              :disable="!offlineQueueDeferredIds.length"
              @click="clearBlockedOfflineQueue"
              class="q-mr-sm"
            />
            <q-btn color="negative" dense unelevated icon="delete_sweep" :label="t('settings.offlineQueue.clearAll')" :disable="!offlineQueueRows.length" @click="clearOfflineQueueAll" />
          </div>

          <div class="row items-center q-gutter-xs q-mb-sm">
            <div class="text-caption ec-text-muted q-mr-xs">{{ t('settings.offlineQueue.policy') }}:</div>
            <q-badge color="secondary" :label="t('settings.offlineQueue.policyMerge')" />
            <q-badge color="primary" :label="t('settings.offlineQueue.policyLww')" />
            <q-badge color="warning" text-color="dark" :label="t('settings.offlineQueue.policyGuarded')" />
          </div>

          <div class="text-caption ec-text-muted q-mb-sm">
            Pending operations: {{ offlineQueueRows.length }}
            <span v-if="offlineQueueFailedIds.length"> · Failed pending retry: {{ offlineQueueFailedIds.length }}</span>
            <span v-if="offlineQueueDeferredIds.length"> · Blocked unresolved: {{ offlineQueueDeferredIds.length }}</span>
            <span v-if="offlineQueueLastResult"> · Last flush: {{ offlineQueueLastResult.flushed }} flushed, {{ offlineQueueLastResult.failed }} failed</span>
          </div>

          <q-table
            :rows="offlineQueueRows"
            :columns="offlineQueueColumns"
            row-key="id"
            flat
            bordered
            dense
            :pagination="{ rowsPerPage: 50 }"
            :rows-per-page-options="[25, 50, 100, 0]"
            class="q-mb-md"
          >
            <template #body-cell-conflictPolicy="props">
              <q-td :props="props">
                <q-badge
                  :color="props.value === 'merge' ? 'secondary' : props.value === 'guarded' ? 'warning' : 'primary'"
                  :label="props.value || t('settings.offlineQueue.defaultPolicy')"
                />
              </q-td>
            </template>
            <template #body-cell-status="props">
              <q-td :props="props">
                <q-badge :color="props.value === 'failed' ? 'negative' : props.value === 'blocked' ? 'deep-orange' : 'grey-7'" :label="props.value" />
                <div v-if="props.row.rejected?.detail" class="text-caption text-negative">{{ props.row.rejected.detail }}</div>
              </q-td>
            </template>
            <template #body-cell-createdAt="props">
              <q-td :props="props">{{ formatOfflineDate(props.value) }}</q-td>
            </template>
            <template #body-cell-actions="props">
              <q-td :props="props" auto-width>
                <q-btn flat dense round icon="delete" color="negative" @click="removeOfflineQueueRow(props.row)" />
              </q-td>
            </template>
          </q-table>
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="warehouse-leds" class="q-pa-none">
        <WarehouseLedsSettings />
      </q-tab-panel>

      <q-tab-panel name="calendar-feeds" class="q-pa-none">
        <CalendarFeedsSettings />
      </q-tab-panel>

      <q-tab-panel name="llm" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
           <div class="ec-card-title q-mb-sm">{{ t('settings.llm.title') }}</div>
          <div class="text-caption ec-text-muted q-mb-md">{{ t('settings.llm.description') }}</div>

          <div class="row q-col-gutter-sm q-mb-md">
            <div class="col-12 col-md-6">
              <q-input v-model="llmDraft.base_url" :label="t('settings.llm.baseUrl')" outlined dense :placeholder="t('settings.llm.baseUrlPlaceholder')" />
            </div>
            <div class="col-12 col-md-6">
              <q-input v-model="llmDraft.api_key" :label="t('settings.llm.apiKey')" outlined dense :type="showLlmApiKey ? 'text' : 'password'" :placeholder="llmDraft.has_api_key && !llmDraft.api_key ? t('settings.secretSaved') : ''">
                <template #append>
                  <q-btn flat dense round :icon="showLlmApiKey ? 'visibility_off' : 'visibility'" @click="showLlmApiKey = !showLlmApiKey" />
                </template>
              </q-input>
             </div>
           </div>
         </q-card>

         <q-card class="ec-card q-pa-md q-mt-md">
           <div class="ec-card-title q-mb-sm">{{ t('settings.llm.configuration') }}</div>
           <div class="q-mb-md">
             <div class="text-subtitle2 q-mb-xs">{{ t('settings.llm.model') }}</div>
            <div v-if="llmModels.length" class="q-mb-xs">
              <q-select
                v-model="llmDraft.model"
                :options="llmModels.map(m => ({ label: m.id, value: m.id }))"
                :label="t('settings.llm.selectModel')"
                outlined
                dense
                emit-value
                map-options
                use-input
                fill-input
              />
              <div class="row q-gutter-sm q-mt-xs">
                <q-btn
                  v-if="llmDraft.model"
                  flat
                  dense
                  color="secondary"
                  icon="play_arrow"
                  :label="t('settings.llm.testModel')"
                  :loading="testingModel"
                  @click="testModel"
                />
                <q-banner v-if="modelTestResult" :color="modelTestResult.ok ? 'positive' : 'negative'" class="text-white col" dense>
                  {{ modelTestResult.ok ? modelTestResult.response : modelTestResult.error }}
                </q-banner>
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
            <q-btn color="secondary" icon="wifi_tethering" :label="t('settings.llm.testConnection')" unelevated :loading="llmTesting" @click="testLlmConnection" />
            <q-btn color="secondary" icon="list" :label="t('settings.llm.fetchModels')" unelevated :loading="llmFetchingModels" @click="fetchLlmModels" />
          </div>

          <q-banner v-if="llmTestResult" :color="llmTestResult.ok ? 'positive' : 'negative'" class="text-white q-mb-md rounded-borders">
            {{ llmTestResult.message }}
          </q-banner>

          <div v-if="llmModels.length" class="q-mb-md">
            <div class="text-subtitle2 q-mb-sm">{{ t('settings.llm.availableModels') }} ({{ llmModels.length }})</div>
            <q-select
              v-model="llmDraft.model"
              :options="llmModels.map(m => ({ label: m.id, value: m.id }))"
              :label="t('settings.llm.model')"
              outlined
              dense
              emit-value
              map-options
              use-input
              fill-input
            />
          </div>

          <div class="row justify-end">
            <q-btn color="positive" :label="t('settings.llm.save')" unelevated :loading="llmSaving" @click="saveLlmSettings" />
          </div>
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="about" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
           <div class="ec-card-title q-mb-sm">{{ t('settings.about.title') }}</div>
           <div class="text-caption ec-text-muted q-mb-md">{{ t('settings.about.description') }}</div>
         </q-card>

         <q-card class="ec-card q-pa-md q-mt-md">
           <div class="ec-card-title q-mb-sm">{{ t('settings.about.systemInfo') }}</div>
           <div class="row q-col-gutter-sm q-mb-md items-center">
             <div class="col-12 col-md-6">
               <div class="text-body2 ec-text-muted">{{ t('settings.about.imageTag') }}</div>
               <div class="text-h6">{{ versionInfo.image_tag || '—' }}</div>
             </div>
            <div class="col-12 col-md-6">
              <div class="text-body2 ec-text-muted">{{ t('settings.about.valkeyVersion') }}</div>
              <div class="text-h6">{{ versionInfo.valkey_version || '—' }}</div>
            </div>
            <div class="col-12 col-md-6">
               <div class="text-body2 ec-text-muted">{{ t('settings.about.postgresVersion') }}</div>
               <div class="text-h6">{{ versionInfo.postgres_version || '—' }}</div>
             </div>
           </div>
         </q-card>

         <q-card class="ec-card q-pa-md q-mt-md">
           <div class="ec-card-title q-mb-sm">{{ t('settings.about.updates') }}</div>
           <div class="row q-col-gutter-sm q-mb-md items-center">
             <div class="col-auto">
              <q-btn
                color="primary"
                icon="system_update"
                :label="t('settings.about.checkForUpdates')"
                unelevated
                :loading="versionCheckLoading"
                @click="checkForUpdates"
              />
            </div>
            <div v-if="versionCheckResult" class="col-auto">
              <q-chip
                v-if="versionCheckResult.up_to_date"
                icon="check_circle"
                color="positive"
                text-color="white"
                :label="t('settings.about.upToDate')"
              />
              <q-chip
                v-else-if="versionCheckResult.latest_version"
                icon="new_releases"
                color="warning"
                text-color="white"
                :label="t('settings.about.updateAvailable', { version: versionCheckResult.latest_version })"
              />
            </div>
            <div v-if="versionCheckError" class="col-auto text-negative text-caption">
              {{ t('settings.about.failedToCheck') }}
            </div>
          </div>

          <div class="row q-col-gutter-sm q-mb-md items-center">
            <div class="col-auto">
              <q-btn
                color="warning"
                icon="refresh"
                :label="t('settings.about.clearCache')"
                unelevated
                :loading="clearCacheLoading"
                @click="clearCacheAndUpdate"
              />
            </div>
            <div class="col-auto text-caption ec-text-muted">
              {{ t('settings.about.clearCacheHint') }}
            </div>
          </div>

          <template v-if="safeLatestReleaseUrl">
            <q-btn
              flat
              dense
              color="primary"
              icon="open_in_new"
              :label="t('settings.about.viewRelease')"
              :href="safeLatestReleaseUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="q-mb-md"
            />
          </template>

          <template v-if="versionCheckResult">
            <div class="text-subtitle2 q-mb-sm">{{ t('settings.about.releaseNotes') }}</div>
            <q-card flat bordered class="q-pa-sm">
              <pre v-if="versionCheckResult.latest_release_notes" class="text-body2" style="white-space: pre-wrap; margin: 0">{{ versionCheckResult.latest_release_notes }}</pre>
              <div v-else class="text-caption ec-text-muted">{{ t('settings.about.noReleaseNotes') }}</div>
            </q-card>
          </template>
        </q-card>
      </q-tab-panel>

      <q-tab-panel v-if="authStore.isAdmin" name="sites" class="q-pa-md">
        <div class="text-h6 q-mb-md">{{ t('sites.title') }}</div>
        <SitesSettings />
      </q-tab-panel>

      <q-tab-panel v-if="authStore.isAdmin" name="sync-log" class="q-pa-md">
        <div class="text-h6 q-mb-md">{{ t('settings.syncLog.title') }}</div>
        <IntegrationSyncLog />
      </q-tab-panel>

      <q-tab-panel name="fxRates" class="q-pa-md">
        <div class="text-h6 q-mb-md">{{ t('purchasing.fxTitle') }}</div>
        <FxRatesManager />
      </q-tab-panel>
    </q-tab-panels>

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

    <PartnerPairingDialog
      v-model="partnerPairingOpen"
      :mode="partnerPairingMode"
      @connected="onPartnerConnected"
    />

    <PartnerProductMappingDialog
      v-model="partnerMappingOpen"
      :instance="partnerMappingInstance"
      @update:mappings="onPartnerMappingsChanged"
    />

    <FieldDialog
      v-model="fieldDialogOpen"
      :field="fieldDialogEditing"
      :entity-type="fieldDialogEntityType"
      @saved="onFieldSaved"
    />

    <HistoryPanel v-model="companyHistoryOpen" :session-key="companyProfileAuto.key.value" @undo="requestProfileUndo" @redo="requestProfileRedo" />
    <UndoConfirmDialog v-model="profileUndoDialogOpen" :entry="pendingProfileUndo" direction="undo" @cancel="pendingProfileUndo = null" @confirm="confirmProfileUndo" />
    <UndoConfirmDialog v-model="profileRedoDialogOpen" :entry="pendingProfileRedo" direction="redo" @cancel="pendingProfileRedo = null" @confirm="confirmProfileRedo" />
  </q-page>
</template>

<script setup>
import CalcInput from '../components/CalcInput.vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { subscribeRealtime } from '../services/realtime/client'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'

import { api } from '../boot/axios'

import { useAuthStore } from '../stores/auth'
import { useCustomFieldsStore, CUSTOM_FIELD_ENTITY_TYPES, CUSTOM_FIELD_VALUE_TYPES } from '../stores/customFields'
import { useInventoryStore } from '../stores/inventory'
import { useJobsStore } from '../stores/jobs'
import {
  DEFAULT_AUTH_SSO_SETTINGS,
  DEFAULT_BRAND_LINKS,
  DEFAULT_SMTP_SETTINGS,
  DEFAULT_BRAND_MANUFACTURER_MAP,
  DEFAULT_BRAND_OPTIONS,
  DEFAULT_CATEGORY_PREFILL_PATHS,
  DEFAULT_INTEGRATIONS,
  DEFAULT_LOCATION_TYPES,
  DEFAULT_MANUFACTURER_LINKS,
  DEFAULT_MANUFACTURER_OPTIONS,
  useSettingsStore,
} from '../stores/settings'
import { useCompaniesStore } from '../stores/companies'
import { useCompactGrid } from '../composables/useCompactGrid'
import { useAutoSaveForm } from '../composables/useAutoSaveForm'
import { changeSummary } from '../services/autosave/meta'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoRedoBar from '../components/UndoRedoBar.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'
import CaseRulesEditor from '../components/CaseRulesEditor.vue'
import { useCaseSuggestionsStore } from '../stores/caseSuggestions'
import {
  clearQueuedMutations,
  flushQueuedMutations,
  isOnline,
  listQueuedMutations,
  pruneStaleBlockedQueuedMutations,
  removeQueuedMutation,
} from '../services/offline/orbitSync'
import {
  translateMaybePrefillCustomFieldLabel,
  translateMaybePrefillCustomFieldOption,
  translatePrefillCategoryLine,
} from '../i18n/prefillContent'
import {
  CURRENCY_OPTIONS,
  currencyOptionFor,
  filterCurrencyOptions,
  normalizeCurrencyCode,
} from '../constants/currencies'
import { COUNTRIES } from '../constants/countries'
import { getApiBaseUrl } from '../utils/runtime-config'

import SettingsUserDialog from '../components/SettingsUserDialog.vue'
import StagewireInstancesCard from '../components/StagewireInstancesCard.vue'
import SettingsDeleteUserDialog from '../components/SettingsDeleteUserDialog.vue'
import ApiKeyDialog from '../components/ApiKeyDialog.vue'
import PartnerPairingDialog from '../components/PartnerPairingDialog.vue'
import PartnerProductMappingDialog from '../components/PartnerProductMappingDialog.vue'
import FieldDialog from '../components/FieldDialog.vue'
import FxRatesManager from '../components/FxRatesManager.vue'
import WarehouseLedsSettings from '../components/WarehouseLedsSettings.vue'
import CalendarFeedsSettings from '../components/CalendarFeedsSettings.vue'
import IntegrationSyncLog from '../components/IntegrationSyncLog.vue'
import SitesSettings from '../components/SitesSettings.vue'
import NotificationsSettings from '../components/NotificationsSettings.vue'

const route = useRoute()
const apiBaseUrl = getApiBaseUrl()
const knownTabs = new Set(['auth', 'company', 'custom-fields', 'inventory', 'cases', 'integrations', 'offline-queue', 'calendar-feeds', 'warehouse-leds', 'llm', 'about'])
const requestedTab = String(route.query.tab || '')
const tab = ref(knownTabs.has(requestedTab) ? requestedTab : 'auth')

const caseSuggestionsStore = useCaseSuggestionsStore()
const caseSettingsDraft = ref({ dateBuffers: { pre_days: 1, post_days: 1 }, rules: [] })
const caseSettingsSaving = ref(false)

watch(tab, (next) => {
  if (next === 'cases') void loadCaseSettings()
})

async function loadCaseSettings() {
  if (!inventoryStore.products?.length) {
    try { await inventoryStore.fetchAll() } catch { /* suggestions still work without the picker */ }
  }
  await caseSuggestionsStore.fetchSettings()
  const current = caseSuggestionsStore.settings || {}
  caseSettingsDraft.value = {
    dateBuffers: { ...current.dateBuffers },
    rules: JSON.parse(JSON.stringify(current.rules || [])),
  }
}

async function saveCaseSettings() {
  caseSettingsSaving.value = true
  try {
    const result = await caseSuggestionsStore.saveSettings({
      dateBuffers: {
        pre_days: Number(caseSettingsDraft.value.dateBuffers?.pre_days ?? 1),
        post_days: Number(caseSettingsDraft.value.dateBuffers?.post_days ?? 1),
      },
      rules: caseSettingsDraft.value.rules || [],
    })
    if (!result.ok) throw new Error(result.error)
    await caseSuggestionsStore.fetchSettings()
    $q.notify({ type: 'positive', message: t('cases.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.message || t('common.errorOccurred') })
  } finally {
    caseSettingsSaving.value = false
  }
}

const $q = useQuasar()
const { t } = useI18n()
const compactGrid = useCompactGrid(1024)

const authStore = useAuthStore()
const authLoading = ref(false)
const authFilter = ref('')
const roleOptions = [
  { label: t('settings.auth.roleAdmin'), value: 'admin' },
  { label: t('settings.auth.roleManager'), value: 'manager' },
  { label: t('settings.auth.roleViewer'), value: 'viewer' },
]

const authColumns = [
  { name: 'full_name', label: t('users.name'), field: 'full_name', sortable: true, align: 'left' },
  { name: 'email', label: t('settings.auth.email'), field: 'email', sortable: true, align: 'left' },
  { name: 'role', label: t('settings.auth.role'), field: 'role', sortable: true, align: 'left' },
  { name: 'is_active', label: t('settings.auth.active'), field: 'is_active', sortable: true, align: 'center' },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
]

const apiKeyColumns = [
  { name: 'name', label: t('users.name'), field: 'name', sortable: true, align: 'left' },
  { name: 'is_admin', label: t('settings.auth.scope'), field: 'is_admin', sortable: true, align: 'left' },
  { name: 'created_at', label: t('settings.auth.created'), field: 'created_at', sortable: true, align: 'left', format: v => new Date(v).toLocaleDateString() },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
]

const userDialogOpen = ref(false)
const userDialogEditing = ref(null)
const deleteUserDialogOpen = ref(false)
const deleteUserTarget = ref(null)
const apiKeyDialogOpen = ref(false)

function roleColor(role) {
  return { admin: 'negative', manager: 'warning', viewer: 'primary' }[role] ?? 'grey'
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

const customFieldsStore = useCustomFieldsStore()
const inventoryStore = useInventoryStore()
const jobsStore = useJobsStore()
const settingsStore = useSettingsStore()
const companiesStore = useCompaniesStore()
const hasIncompleteStockwireMappings = computed(() => (
  (integrationsDraft.value.stockwire_instances || []).some(instance => (
    (instance.product_mappings || []).some(mapping => (
      !Number(mapping.local_product_id)
      || !String(mapping.remote_product_sku || '').trim()
    ))
  ))
))

const locationTypeInput = ref('')
const locationTypeDraft = ref([...DEFAULT_LOCATION_TYPES])
const brandOptionInput = ref('')
const manufacturerOptionInput = ref('')
const brandOptionsDraft = ref([...DEFAULT_BRAND_OPTIONS])
const manufacturerOptionsDraft = ref([...DEFAULT_MANUFACTURER_OPTIONS])
const defaultBrandDraft = ref(DEFAULT_BRAND_OPTIONS[0])
const defaultManufacturerDraft = ref(DEFAULT_MANUFACTURER_OPTIONS[0])
const brandManufacturerMapDraft = ref({ ...DEFAULT_BRAND_MANUFACTURER_MAP })
const brandLinksDraft = ref({ ...DEFAULT_BRAND_LINKS })
const manufacturerLinksDraft = ref({ ...DEFAULT_MANUFACTURER_LINKS })
const categoryPrefillDraftText = ref('')
const integrationsDraft = ref({
  eventory_instances: DEFAULT_INTEGRATIONS.eventory_instances.map(instance => ({ ...instance })),
  productionplanner: { ...DEFAULT_INTEGRATIONS.productionplanner },
  stockwire_instances: [],
})

const DEFAULT_LLM_SETTINGS = {
  base_url: 'http://localhost:11434/v1',
  api_key: 'ollama',
  model: 'qwen2.5-coder',
}

const llmDraft = ref({ ...DEFAULT_LLM_SETTINGS })
const llmSaving = ref(false)
const showLlmApiKey = ref(false)
const llmTesting = ref(false)
const llmFetchingModels = ref(false)
const llmTestResult = ref(null)
const llmModels = ref([])
const testingModel = ref(false)
const modelTestResult = ref(null)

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
    await api.put('/api/v1/settings/integrations', {
      ...integrationsDraft.value,
      llm: {
        base_url: llmDraft.value.base_url,
        api_key: llmDraft.value.api_key,
        model: llmDraft.value.model,
      },
    })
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

const authSsoDraft = ref({ ...DEFAULT_AUTH_SSO_SETTINGS })
const authSsoValidationError = ref('')
const authSsoSaving = ref(false)
const smtpDraft = ref({ ...DEFAULT_SMTP_SETTINGS })
const smtpSaving = ref(false)
const smtpError = ref('')
const smtpTestEmail = ref('')
const smtpTesting = ref(false)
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
const integrationsSaving = ref(false)
const integrationTesting = ref({
  eventoryInstances: {},
  productionplanner: false,
})
const integrationTestResults = ref({
  eventoryInstances: {},
  productionplanner: null,
})
const eventoryPreviewLoading = ref({})
const eventoryPreviewResults = ref({})
const eventorySyncLoading = ref({})
const eventorySyncResults = ref({})
const eventorySyncPollTimers = ref({})
const eventoryDraftCounter = ref(0)

const twentyDraft = ref({
  enabled: false,
  api_key: '',
  base_url: 'https://api.twenty.com',
  has_api_key: false,
  sync_interval_minutes: 0,
  webhook_secret: '',
  has_webhook_secret: false,
  webhook_base_url: '',
  webhook_base_url_is_env: false,
  default_webhook_base_url: '',
  schema_provisioned: false,
})
const twentySchemaProvisioning = ref(false)
const twentySchemaJob = ref(null)
const twentySchemaPollInterval = ref(null)
const twentySchemaUnsubscribe = ref(null)
const twentyTesting = ref(false)
const twentyTestResult = ref(null)
const twentySyncing = ref(false)
const twentySyncJob = ref(null)
const twentySyncPollInterval = ref(null)
const twentySyncUnsubscribe = ref(null)
const twentySyncStatus = ref(null)
const twentyLogColumns = [
  { name: 'direction', label: t('settings.integrations.twenty.logDirection'), field: 'direction', align: 'left', sortable: true },
  { name: 'entity_type', label: t('settings.integrations.twenty.logEntity'), field: 'entity_type', align: 'left', sortable: true },
  { name: 'operation', label: t('settings.integrations.twenty.logOperation'), field: 'operation', align: 'left', sortable: true },
  { name: 'status', label: t('settings.integrations.twenty.logStatus'), field: 'status', align: 'left', sortable: true },
  { name: 'created_at', label: t('settings.integrations.twenty.logDate'), field: 'created_at', align: 'left', sortable: true, format: v => v ? new Date(v).toLocaleString() : '' },
]
const offlineQueueRows = ref([])
const offlineQueueFlushing = ref(false)
const offlineQueueRetryingFailed = ref(false)
const offlineQueueLastResult = ref(null)
const offlineQueueFailedIds = ref([])
const offlineQueueDeferredIds = ref([])

const offlineQueueFailedIdSet = computed(() => new Set(offlineQueueFailedIds.value))
const offlineQueueDeferredIdSet = computed(() => new Set(offlineQueueDeferredIds.value))

const versionCheckLoading = ref(false)
const versionCheckResult = ref(null)
const versionCheckError = ref(false)
const clearCacheLoading = ref(false)
const safeLatestReleaseUrl = computed(() => {
  const rawUrl = versionCheckResult.value?.latest_release_url
  if (typeof rawUrl !== 'string' || !rawUrl.trim()) return null
  try {
    const parsed = new URL(rawUrl)
    if (parsed.protocol !== 'https:') return null
    if (parsed.hostname !== 'github.com' && parsed.hostname !== 'www.github.com') return null
    if (parsed.username || parsed.password) return null
    return parsed.href
  } catch {
    return null
  }
})
const versionInfo = reactive({
  backend_version: null,
  image_tag: null,
  valkey_version: null,
  postgres_version: null,
})

function applyVersionInfo(data) {
  versionInfo.backend_version = data?.backend_version ?? data?.version ?? null
  versionInfo.image_tag = data?.image_tag ?? null
  versionInfo.valkey_version = data?.valkey_version ?? null
  versionInfo.postgres_version = data?.postgres_version ?? null
}

async function fetchVersionInfo() {
  try {
    const { data } = await api.get('/api/v1/settings/version')
    applyVersionInfo(data)
  } catch {
    versionInfo.backend_version = null
    versionInfo.image_tag = null
    versionInfo.valkey_version = null
    versionInfo.postgres_version = null
  }
}

async function checkForUpdates() {
  versionCheckLoading.value = true
  versionCheckError.value = false
  versionCheckResult.value = null
  try {
    const { data } = await api.get('/api/v1/settings/version', { params: { check_updates: true } })
    versionCheckResult.value = data
    applyVersionInfo(data)
  } catch {
    versionCheckError.value = true
  } finally {
    versionCheckLoading.value = false
  }
}

async function clearCacheAndUpdate() {
  clearCacheLoading.value = true
  try {
    if ('serviceWorker' in navigator) {
      const registrations = await navigator.serviceWorker.getRegistrations()
      await Promise.allSettled(registrations.map(r => r.unregister()))
    }
    if ('caches' in window) {
      const cacheNames = await caches.keys()
      await Promise.allSettled(cacheNames.map(name => caches.delete(name)))
    }
  } catch (error) {
    console.error('Failed to clear cached app data before reload.', error)
  } finally {
    clearCacheLoading.value = false
    window.location.reload()
  }
}

const offlineQueueColumns = [
  { name: 'method', label: 'Method', field: 'method', align: 'left' },
  { name: 'url', label: 'URL', field: 'url', align: 'left' },
  { name: 'conflictPolicy', label: 'Policy', field: 'conflictPolicy', align: 'left' },
  { name: 'status', label: 'Status', field: 'status', align: 'left' },
  { name: 'createdAt', label: 'Queued At', field: 'createdAt', align: 'left' },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
]

const integrationSyncIntervalOptions = [
  { label: 'Disabled', value: 0 },
  { label: '15 minutes', value: 15 },
  { label: '30 minutes', value: 30 },
  { label: '1 hour', value: 60 },
  { label: '2 hours', value: 120 },
  { label: '4 hours', value: 240 },
  { label: '8 hours', value: 480 },
  { label: '24 hours', value: 1440 },
]

const eventoryPreviewColumns = [
  { name: 'name', label: 'Name', field: 'name', align: 'left' },
  { name: 'category', label: 'Category', field: 'category', align: 'left' },
  { name: 'price', label: 'Daily Rate', field: row => Number(row.price || 0).toFixed(2), align: 'right' },
]

const offlineOnline = computed(() => isOnline())

const productDefaultsValidationErrors = computed(() => {
  const errors = []
  if (!brandOptionsDraft.value.length) {
    errors.push(t('settings.inventory.brandOptionsCannotBeEmpty'))
  }
  if (!manufacturerOptionsDraft.value.length) {
    errors.push(t('settings.inventory.manufacturerOptionsCannotBeEmpty'))
  }

  const defaultBrand = String(defaultBrandDraft.value || '').trim().toLowerCase()
  const defaultManufacturer = String(defaultManufacturerDraft.value || '').trim().toLowerCase()
  const brands = brandOptionsDraft.value.map(option => String(option || '').trim().toLowerCase())
  const manufacturers = manufacturerOptionsDraft.value.map(option => String(option || '').trim().toLowerCase())

  if (!defaultBrand) {
    errors.push(t('settings.inventory.defaultBrandRequired'))
  } else if (!brands.includes(defaultBrand)) {
    errors.push(t('settings.inventory.defaultBrandMustExist'))
  }

  if (!defaultManufacturer) {
    errors.push(t('settings.inventory.defaultManufacturerRequired'))
  } else if (!manufacturers.includes(defaultManufacturer)) {
    errors.push(t('settings.inventory.defaultManufacturerMustExist'))
  }

  return errors
})

const canSaveProductDefaults = computed(() => productDefaultsValidationErrors.value.length === 0)

const brandRows = computed(() => brandOptionsDraft.value.map(brand => ({ brand })))
const manufacturerRows = computed(() => manufacturerOptionsDraft.value.map(manufacturer => ({ manufacturer })))

const brandLinkColumns = [
  { name: 'brand', label: t('inventory.brand'), field: 'brand', align: 'left' },
  { name: 'manufacturer', label: t('settings.inventory.preferredManufacturer'), field: 'manufacturer', align: 'left' },
  { name: 'link', label: t('settings.inventory.brandLink'), field: 'link', align: 'left' },
]

const manufacturerLinkColumns = [
  { name: 'manufacturer', label: t('inventory.manufacturer'), field: 'manufacturer', align: 'left' },
  { name: 'link', label: t('settings.inventory.manufacturerLink'), field: 'link', align: 'left' },
]

const categoryPrefillValidationErrors = computed(() => {
  const errors = []
  const lines = String(categoryPrefillDraftText.value || '')
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean)

  if (!lines.length) {
    errors.push(t('settings.inventory.categoryPathRequired'))
    return errors
  }

  const malformed = []
  const duplicateLines = []
  const seen = new Set()

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]
    const parts = line.split('>').map(part => part.trim())
    const hasEmptySegment = parts.some(part => !part)
    if (hasEmptySegment) {
      malformed.push(i + 1)
      continue
    }

    const key = parts.map(part => part.toLowerCase()).join(' > ')
    if (seen.has(key)) {
      duplicateLines.push(i + 1)
      continue
    }
    seen.add(key)
  }

  if (malformed.length) {
    errors.push(t('settings.inventory.categoryMalformedLines', { lines: malformed.join(', ') }))
  }
  if (duplicateLines.length) {
    errors.push(t('settings.inventory.categoryDuplicateLines', { lines: duplicateLines.join(', ') }))
  }

  return errors
})

const canSaveCategoryPrefill = computed(() => categoryPrefillValidationErrors.value.length === 0)

const entityTypeOptions = computed(() => CUSTOM_FIELD_ENTITY_TYPES.map(option => ({
  ...option,
  label: t(`settings.customFields.entityType_${option.value}`),
})))
const valueTypeOptions = computed(() => CUSTOM_FIELD_VALUE_TYPES.map(option => ({
  ...option,
  label: t(`settings.customFields.valueType_${option.value}`),
})))

const activeEntityType = ref('product')

const definitionColumns = computed(() => [
  { name: 'label', label: t('settings.customFields.label'), field: 'label', sortable: true, align: 'left' },
  { name: 'key', label: t('settings.customFields.key'), field: 'key', sortable: true, align: 'left' },
  { name: 'value_type', label: t('settings.customFields.type'), field: 'value_type', sortable: true, align: 'left' },
  { name: 'is_required', label: t('settings.customFields.required'), field: 'is_required', sortable: true, align: 'left' },
  { name: 'options', label: t('settings.customFields.options'), field: 'options', sortable: false, align: 'left' },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
])

const filteredDefinitions = computed(() =>
  customFieldsStore.definitions.filter(definition => definition.entity_type === activeEntityType.value)
)

const localizedCategoryPrefillPreviewLines = computed(() => {
  const lines = String(categoryPrefillDraftText.value || '')
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean)
  return lines.map(line => translatePrefillCategoryLine(line, t))
})

function customFieldLabel(label) {
  return translateMaybePrefillCustomFieldLabel(label, t)
}

function customFieldOption(option) {
  return translateMaybePrefillCustomFieldOption(option, t)
}

function formatCustomFieldOptions(options) {
  return (options || []).map(option => customFieldOption(option)).join(', ')
}

const fieldDialogOpen = ref(false)
const fieldDialogEditing = ref(null)
const fieldDialogEntityType = ref(null)

function openCreateField() {
  fieldDialogEditing.value = null
  fieldDialogEntityType.value = activeEntityType.value
  fieldDialogOpen.value = true
}

function openEditField(definition) {
  fieldDialogEditing.value = definition
  fieldDialogEntityType.value = definition.entity_type
  fieldDialogOpen.value = true
}

function onFieldSaved() {
  fieldDialogOpen.value = false
  fieldDialogEditing.value = null
  fieldDialogEntityType.value = null
}

async function deleteField(definition) {
  try {
    await customFieldsStore.deleteDefinition(definition.id)
    $q.notify({ type: 'positive', message: t('settings.customFields.fieldDeleted') })
    await loadDefinitions()
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.deleteFailed') })
  }
}

async function loadDefinitions() {
  await customFieldsStore.fetchDefinitions()
}

function addLocationType() {
  const value = String(locationTypeInput.value || '').trim().toLowerCase()
  if (!value) return
  if (!locationTypeDraft.value.includes(value)) {
    locationTypeDraft.value = [...locationTypeDraft.value, value]
  }
  locationTypeInput.value = ''
}

function removeLocationType(value) {
  locationTypeDraft.value = locationTypeDraft.value.filter(item => item !== value)
}

function resetLocationTypesToDefaults() {
  locationTypeDraft.value = [...DEFAULT_LOCATION_TYPES]
}

async function saveLocationTypes() {
  try {
    const saved = await settingsStore.updateLocationTypes(locationTypeDraft.value)
    locationTypeDraft.value = [...saved]
    inventoryStore.locationTypes = [...saved]
    $q.notify({ type: 'positive', message: t('settings.inventory.locationTypesUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.inventory.failedUpdateLocationTypes') })
  }
}

function addBrandOption() {
  const value = String(brandOptionInput.value || '').trim()
  if (!value) return
  const exists = brandOptionsDraft.value.some(option => option.toLowerCase() === value.toLowerCase())
  if (!exists) {
    brandOptionsDraft.value = [...brandOptionsDraft.value, value]
  }
  if (!defaultBrandDraft.value) {
    defaultBrandDraft.value = value
  }
  brandOptionInput.value = ''
}

function removeBrandOption(value) {
  brandOptionsDraft.value = brandOptionsDraft.value.filter(item => item !== value)
  if (brandManufacturerMapDraft.value[value]) {
    const nextMap = { ...brandManufacturerMapDraft.value }
    delete nextMap[value]
    brandManufacturerMapDraft.value = nextMap
  }
  if (brandLinksDraft.value[value]) {
    const nextLinks = { ...brandLinksDraft.value }
    delete nextLinks[value]
    brandLinksDraft.value = nextLinks
  }
  if (!brandOptionsDraft.value.some(item => item === defaultBrandDraft.value)) {
    defaultBrandDraft.value = brandOptionsDraft.value[0] || null
  }
}

function addManufacturerOption() {
  const value = String(manufacturerOptionInput.value || '').trim()
  if (!value) return
  const exists = manufacturerOptionsDraft.value.some(option => option.toLowerCase() === value.toLowerCase())
  if (!exists) {
    manufacturerOptionsDraft.value = [...manufacturerOptionsDraft.value, value]
  }
  if (!defaultManufacturerDraft.value) {
    defaultManufacturerDraft.value = value
  }
  manufacturerOptionInput.value = ''
}

function removeManufacturerOption(value) {
  manufacturerOptionsDraft.value = manufacturerOptionsDraft.value.filter(item => item !== value)
  if (manufacturerLinksDraft.value[value]) {
    const nextLinks = { ...manufacturerLinksDraft.value }
    delete nextLinks[value]
    manufacturerLinksDraft.value = nextLinks
  }
  const nextMap = { ...brandManufacturerMapDraft.value }
  let changed = false
  for (const [brand, manufacturer] of Object.entries(nextMap)) {
    if (manufacturer === value) {
      delete nextMap[brand]
      changed = true
    }
  }
  if (changed) {
    brandManufacturerMapDraft.value = nextMap
  }
  if (!manufacturerOptionsDraft.value.some(item => item === defaultManufacturerDraft.value)) {
    defaultManufacturerDraft.value = manufacturerOptionsDraft.value[0] || null
  }
}

function updateBrandManufacturerMap(brand, manufacturer) {
  const next = { ...brandManufacturerMapDraft.value }
  if (!manufacturer) {
    delete next[brand]
  } else {
    next[brand] = manufacturer
  }
  brandManufacturerMapDraft.value = next
}

function updateBrandLink(brand, value) {
  const next = { ...brandLinksDraft.value }
  const normalized = String(value || '').trim()
  if (!normalized) {
    delete next[brand]
  } else {
    next[brand] = normalized
  }
  brandLinksDraft.value = next
}

function updateManufacturerLink(manufacturer, value) {
  const next = { ...manufacturerLinksDraft.value }
  const normalized = String(value || '').trim()
  if (!normalized) {
    delete next[manufacturer]
  } else {
    next[manufacturer] = normalized
  }
  manufacturerLinksDraft.value = next
}

function categoryPathsToText(paths) {
  return (paths || []).map(path => path.join(' > ')).join('\n')
}

function textToCategoryPaths(text) {
  return String(text || '')
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean)
    .map(line => line.split('>').map(part => part.trim()).filter(Boolean))
    .filter(parts => parts.length)
}

function resetCategoryPrefillToDefaults() {
  categoryPrefillDraftText.value = categoryPathsToText(DEFAULT_CATEGORY_PREFILL_PATHS)
}

async function saveCategoryPrefill() {
  if (!canSaveCategoryPrefill.value) {
    $q.notify({ type: 'warning', message: t('settings.inventory.fixCategoryPrefillValidation') })
    return
  }
  try {
    const paths = textToCategoryPaths(categoryPrefillDraftText.value)
    const saved = await settingsStore.updateCategoryPrefillPaths(paths)
    categoryPrefillDraftText.value = categoryPathsToText(saved)
    $q.notify({ type: 'positive', message: t('settings.inventory.categoryPrefillUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.inventory.failedCategoryPrefillUpdate') })
  }
}

async function saveProductDefaults() {
  if (!canSaveProductDefaults.value) {
    $q.notify({ type: 'warning', message: t('settings.inventory.fixProductDefaultsValidation') })
    return
  }
  try {
    const saved = await settingsStore.updateProductDefaults({
      brand_options: brandOptionsDraft.value,
      manufacturer_options: manufacturerOptionsDraft.value,
      default_brand: defaultBrandDraft.value,
      default_manufacturer: defaultManufacturerDraft.value,
      brand_manufacturer_map: brandManufacturerMapDraft.value,
      brand_links: brandLinksDraft.value,
      manufacturer_links: manufacturerLinksDraft.value,
    })
    brandOptionsDraft.value = [...saved.brand_options]
    manufacturerOptionsDraft.value = [...saved.manufacturer_options]
    defaultBrandDraft.value = saved.default_brand
    defaultManufacturerDraft.value = saved.default_manufacturer
    brandManufacturerMapDraft.value = { ...(saved.brand_manufacturer_map || {}) }
    brandLinksDraft.value = { ...(saved.brand_links || {}) }
    manufacturerLinksDraft.value = { ...(saved.manufacturer_links || {}) }
    $q.notify({ type: 'positive', message: t('settings.inventory.productDefaultsUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.inventory.failedUpdateProductDefaults') })
  }
}

function resetProductDefaultsToDefaults() {
  brandOptionsDraft.value = [...DEFAULT_BRAND_OPTIONS]
  manufacturerOptionsDraft.value = [...DEFAULT_MANUFACTURER_OPTIONS]
  defaultBrandDraft.value = DEFAULT_BRAND_OPTIONS[0] || null
  defaultManufacturerDraft.value = DEFAULT_MANUFACTURER_OPTIONS[0] || null
  brandManufacturerMapDraft.value = { ...DEFAULT_BRAND_MANUFACTURER_MAP }
  brandLinksDraft.value = { ...DEFAULT_BRAND_LINKS }
  manufacturerLinksDraft.value = { ...DEFAULT_MANUFACTURER_LINKS }
}

function normalizeEventoryInstanceKey(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '')
}

function nextEventoryDraftKey() {
  eventoryDraftCounter.value += 1
  return `eventory-draft-${eventoryDraftCounter.value}`
}

function prefillEventoryInstanceKey(nameValue, index) {
  return normalizeEventoryInstanceKey(nameValue) || `eventory-${index + 1}`
}

function withEventoryDraftMeta(instances) {
  return (instances || []).map((instance, index) => {
    const normalizedId = normalizeEventoryInstanceKey(instance.id)
    const normalizedName = String(instance.name || '').trim() || `Eventory ${index + 1}`
    const defaultId = `eventory-${index + 1}`
    const generatedFromName = prefillEventoryInstanceKey(normalizedName, index)
    const hasManualKey = !!normalizedId && normalizedId !== defaultId && normalizedId !== generatedFromName
    return {
      ...instance,
      id: normalizedId || prefillEventoryInstanceKey(normalizedName, index),
      name: normalizedName,
      _draftKey: instance._draftKey || nextEventoryDraftKey(),
      _keyManuallyEdited: Boolean(instance._keyManuallyEdited || hasManualKey),
    }
  })
}

function onEventoryInstanceNameInput(index, value) {
  const current = integrationsDraft.value.eventory_instances || []
  const instance = current[index]
  if (!instance) return

  const nextName = String(value || '')
  const nextInstances = [...current]
  const nextInstance = {
    ...instance,
    name: nextName,
  }

  if (!nextInstance._keyManuallyEdited || !String(nextInstance.id || '').trim()) {
    nextInstance.id = prefillEventoryInstanceKey(nextName, index)
  }

  nextInstances[index] = nextInstance
  integrationsDraft.value = {
    ...integrationsDraft.value,
    eventory_instances: nextInstances,
  }
}

function onEventoryInstanceIdInput(index, value) {
  const current = integrationsDraft.value.eventory_instances || []
  const instance = current[index]
  if (!instance) return

  const nextRaw = String(value || '')
  const nextInstances = [...current]
  nextInstances[index] = {
    ...instance,
    id: nextRaw,
    _keyManuallyEdited: nextRaw.trim().length > 0,
  }
  integrationsDraft.value = {
    ...integrationsDraft.value,
    eventory_instances: nextInstances,
  }
}

function onEventoryInstanceIdBlur(index) {
  const current = integrationsDraft.value.eventory_instances || []
  const instance = current[index]
  if (!instance) return

  const sanitized = normalizeEventoryInstanceKey(instance.id)
  const fallback = prefillEventoryInstanceKey(instance.name, index)
  const nextId = sanitized || fallback
  const nextInstances = [...current]
  nextInstances[index] = {
    ...instance,
    id: nextId,
    _keyManuallyEdited: Boolean(sanitized),
  }
  integrationsDraft.value = {
    ...integrationsDraft.value,
    eventory_instances: nextInstances,
  }
}

function addEventoryInstance() {
  const nextIndex = (integrationsDraft.value.eventory_instances || []).length + 1
  const name = `Eventory ${nextIndex}`
  integrationsDraft.value.eventory_instances = [
    ...(integrationsDraft.value.eventory_instances || []),
    {
      id: prefillEventoryInstanceKey(name, nextIndex - 1),
      name,
      enabled: false,
      api_url: 'https://api.eventory.se',
      api_key: '',
      username: '',
      password: '',
      token_endpoint: '',
      supplier_name: 'Eventory',
      sync_interval_minutes: 0,
      price_margin_percent: 0,
      create_jobs: false,
      rental_customer_id: '',
      last_sync_at: null,
      last_sync_imported: 0,
      last_sync_updated: 0,
      last_sync_skipped: 0,
      last_sync_total: 0,
      sync_running: false,
      sync_started_at: null,
      sync_finished_at: null,
      sync_progress_current: 0,
      sync_progress_total: 0,
      sync_progress_percent: 0,
      sync_message: null,
      _draftKey: nextEventoryDraftKey(),
      _keyManuallyEdited: false,
    },
  ]
}

function removeEventoryInstance(index) {
  const current = [...(integrationsDraft.value.eventory_instances || [])]
  if (current.length <= 1) return
  current.splice(index, 1)
  integrationsDraft.value.eventory_instances = current
}

function addStockwireInstance() {
  const nextIndex = (integrationsDraft.value.stockwire_instances || []).length + 1
  const name = `Stockwire ${nextIndex}`
  const id = name.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || `stockwire-${nextIndex}`
  integrationsDraft.value.stockwire_instances = [
    ...(integrationsDraft.value.stockwire_instances || []),
    {
      id,
      name,
      enabled: false,
      api_url: null,
      api_key: null,
      has_api_key: false,
      supplier_company_id: null,
      remote_customer_id: null,
      create_subrent_jobs: false,
      accept_subrent_jobs: false,
      catalog_sync_interval_minutes: 0,
      product_mappings: [],
    },
  ]
}

function removeStockwireInstance(index) {
  const current = [...(integrationsDraft.value.stockwire_instances || [])]
  current.splice(index, 1)
  integrationsDraft.value.stockwire_instances = current
}

function stockwireMappingProductOptions(instance, currentMapping) {
  const mappedProductIds = new Set(
    (instance.product_mappings || [])
      .filter(mapping => mapping !== currentMapping)
      .map(mapping => Number(mapping.local_product_id))
      .filter(Boolean),
  )
  return inventoryStore.products
    .filter(product => !mappedProductIds.has(Number(product.id)))
    .map(product => ({
      label: `${product.sku} - ${product.name}`,
      value: product.id,
    }))
}

const partnerSyncing = ref({})
const partnerSyncIntervalOptions = computed(() => [
  { label: t('settings.integrations.stockwire.catalogSync.off'), value: 0 },
  { label: t('settings.integrations.stockwire.catalogSync.every', { n: 15, unit: t('settings.integrations.stockwire.catalogSync.minutes') }), value: 15 },
  { label: t('settings.integrations.stockwire.catalogSync.every', { n: 1, unit: t('settings.integrations.stockwire.catalogSync.hour') }), value: 60 },
  { label: t('settings.integrations.stockwire.catalogSync.every', { n: 6, unit: t('settings.integrations.stockwire.catalogSync.hours') }), value: 360 },
  { label: t('settings.integrations.stockwire.catalogSync.every', { n: 24, unit: t('settings.integrations.stockwire.catalogSync.hours') }), value: 1440 },
])
const partnerSyncTimers = {}

function stopPartnerSyncPolling(instanceId) {
  if (partnerSyncTimers[instanceId]) clearInterval(partnerSyncTimers[instanceId])
  delete partnerSyncTimers[instanceId]
}

async function pollPartnerSync(instance, notifyWhenDone) {
  try {
    const { data } = await api.get(`/api/v1/partner-links/${encodeURIComponent(instance.id)}/sync-catalog`)
    instance.catalog_sync_message = data.message
    if (data.running) return
    stopPartnerSyncPolling(instance.id)
    partnerSyncing.value = { ...partnerSyncing.value, [instance.id]: false }
    instance.catalog_last_sync_at = data.finished_at
    instance.catalog_last_imported = data.imported
    instance.catalog_last_updated = data.updated
    instance.catalog_last_skipped = data.skipped
    instance.catalog_last_total = data.total
    await inventoryStore.fetchAll()
    if (notifyWhenDone) {
      const failed = String(data.message || '').startsWith('Sync failed')
      $q.notify({
        type: failed ? 'negative' : 'positive',
        message: failed ? data.message : t('settings.integrations.stockwire.catalogSync.done', { total: data.total, imported: data.imported }),
      })
    }
  } catch {
    stopPartnerSyncPolling(instance.id)
    partnerSyncing.value = { ...partnerSyncing.value, [instance.id]: false }
  }
}

function startPartnerSyncPolling(instance, notifyWhenDone = true) {
  stopPartnerSyncPolling(instance.id)
  partnerSyncing.value = { ...partnerSyncing.value, [instance.id]: true }
  partnerSyncTimers[instance.id] = setInterval(() => pollPartnerSync(instance, notifyWhenDone), 2000)
}

async function syncPartnerCatalog(instance) {
  if (!isOnline()) {
    $q.notify({ type: 'warning', message: t('settings.integrations.stockwire.catalogSync.requiresConnection') })
    return
  }
  try {
    const { data } = await api.post(`/api/v1/partner-links/${encodeURIComponent(instance.id)}/sync-catalog`)
    $q.notify({ type: 'info', message: data.started ? t('settings.integrations.stockwire.catalogSync.started') : data.message })
    startPartnerSyncPolling(instance)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.stockwire.catalogSync.failed') })
  }
}

onBeforeUnmount(() => {
  Object.keys(partnerSyncTimers).forEach(stopPartnerSyncPolling)
})

const partnerPairingOpen = ref(false)
const partnerPairingMode = ref('invite')
const partnerMappingOpen = ref(false)
const partnerMappingInstance = ref(null)

function openPairing(mode) {
  partnerPairingMode.value = mode
  partnerPairingOpen.value = true
}

// Pairing writes the partner config on the server, so reload the draft from it.
async function onPartnerConnected() {
  await settingsStore.fetchIntegrations()
  integrationsDraft.value = {
    ...integrationsDraft.value,
    stockwire_instances: (settingsStore.integrations?.stockwire_instances || []).map(instance => ({ ...instance })),
  }
  await checkAllPartnerLinks()
}

// A partner that pairs with us (realtime `settings.updated`) shows up without a reload;
// existing draft instances are left untouched so unsaved edits aren't lost.
watch(
  () => settingsStore.integrations?.stockwire_instances,
  (instances) => {
    const known = new Set((integrationsDraft.value.stockwire_instances || []).map(instance => instance.id))
    const added = (instances || []).filter(instance => !known.has(instance.id))
    if (!added.length) return
    integrationsDraft.value = {
      ...integrationsDraft.value,
      stockwire_instances: [...integrationsDraft.value.stockwire_instances, ...added.map(instance => ({ ...instance }))],
    }
  },
)

function openMapping(instance) {
  partnerMappingInstance.value = instance
  partnerMappingOpen.value = true
}

function onPartnerMappingsChanged(mappings) {
  if (partnerMappingInstance.value) partnerMappingInstance.value.product_mappings = mappings
}

function addStockwireProductMapping(instance) {
  if (!Array.isArray(instance.product_mappings)) instance.product_mappings = []
  instance.product_mappings.push({ local_product_id: null, remote_product_sku: '' })
}

function removeStockwireProductMapping(instance, index) {
  instance.product_mappings = (instance.product_mappings || []).filter((_, itemIndex) => itemIndex !== index)
}

async function saveStockwireInstances() {
  if (hasIncompleteStockwireMappings.value) {
    $q.notify({ type: 'negative', message: t('settings.integrations.stockwire.incompleteProductMapping') })
    return
  }
  integrationsSaving.value = true
  try {
    const stockwireInstances = (integrationsDraft.value.stockwire_instances || []).map(instance => ({
      id: String(instance.id || '').trim() || `stockwire-${Date.now()}`,
      name: String(instance.name || '').trim() || 'Stockwire',
      enabled: Boolean(instance.enabled),
      api_url: String(instance.api_url || '').trim() || null,
      api_key: String(instance.api_key || '').trim() || null,
      supplier_company_id: instance.supplier_company_id != null ? Number(instance.supplier_company_id) : null,
      remote_customer_id: String(instance.remote_customer_id || '').trim() || null,
      create_subrent_jobs: Boolean(instance.create_subrent_jobs),
      accept_subrent_jobs: Boolean(instance.accept_subrent_jobs),
      catalog_sync_interval_minutes: Math.max(0, Number(instance.catalog_sync_interval_minutes || 0)),
      product_mappings: (instance.product_mappings || []).map(mapping => ({
        local_product_id: Number(mapping.local_product_id),
        remote_product_sku: String(mapping.remote_product_sku || '').trim(),
      })),
    }))
    const saved = await settingsStore.updateIntegrations({
      eventory_instances: (integrationsDraft.value.eventory_instances || []).map((instance, index) => {
        const { _draftKey, _keyManuallyEdited, ...persistedFields } = instance
        return {
          ...persistedFields,
          id: normalizeEventoryInstanceKey(instance.id) || prefillEventoryInstanceKey(instance.name, index),
          name: String(instance.name || '').trim() || `Eventory ${index + 1}`,
        }
      }),
      productionplanner: integrationsDraft.value.productionplanner ? {
        enabled: Boolean(integrationsDraft.value.productionplanner.enabled),
        api_key: String(integrationsDraft.value.productionplanner.api_key || ''),
        base_url: String(integrationsDraft.value.productionplanner.base_url || DEFAULT_INTEGRATIONS.productionplanner.base_url),
      } : { ...DEFAULT_INTEGRATIONS.productionplanner },
      stockwire_instances: stockwireInstances,
    })
    integrationsDraft.value = {
      ...integrationsDraft.value,
      stockwire_instances: saved.stockwire_instances || [],
    }
    $q.notify({ type: 'positive', message: t('settings.integrations.stockwire.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.stockwire.failedSave') })
  } finally {
    integrationsSaving.value = false
  }
}

const LINK_STATUS_CHIPS = {
  connected: 'ec-chip ec-chip--success',
  key_rejected: 'ec-chip ec-chip--danger',
  unreachable: 'ec-chip ec-chip--danger',
  not_configured: 'ec-chip ec-chip--warning',
}

function partnerLinkBadge(instance) {
  const status = instance.link_status
  return {
    label: t(`settings.integrations.stockwire.link.status.${status}`),
    chipClass: LINK_STATUS_CHIPS[status] || 'ec-chip ec-chip--neutral',
  }
}

function formatLinkTime(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString()
}

// "Both ways" is a shortcut for the two directional permissions below it.
function setSubrentBothWays(instance, value) {
  instance.create_subrent_jobs = !!value
  instance.accept_subrent_jobs = !!value
}

// Probe a saved partner with the server-held key and show the persisted health.
async function checkPartnerLink(instance) {
  const { data } = await api.post(`/api/v1/partner-links/${encodeURIComponent(instance.id)}/check`)
  instance.link_status = data.status
  instance.link_message = data.message
  instance.link_checked_at = data.checked_at
  instance.link_last_ok_at = data.last_ok_at
  return data
}

async function checkAllPartnerLinks() {
  if (!isOnline()) return
  const saved = (integrationsDraft.value.stockwire_instances || []).filter(
    instance => instance.enabled && instance.has_api_key && instance.api_url,
  )
  await Promise.allSettled(saved.map(instance => checkPartnerLink(instance)))
}

function usesSavedStockwireKey(instance) {
  return !!instance.has_api_key && !String(instance.api_key || '').trim() && isOnline()
}

async function testStockwireConnection(instance, instanceId) {
  if (usesSavedStockwireKey(instance)) {
    integrationTesting.value = {
      ...integrationTesting.value,
      stockwireInstances: { ...(integrationTesting.value.stockwireInstances || {}), [instanceId]: true },
    }
    try {
      const data = await checkPartnerLink(instance)
      const message = t(`settings.integrations.stockwire.link.status.${data.status}`)
      integrationTestResults.value = {
        ...integrationTestResults.value,
        stockwireInstances: {
          ...(integrationTestResults.value.stockwireInstances || {}),
          [instanceId]: { ok: data.status === 'connected', message: data.message || message },
        },
      }
      $q.notify({ type: data.status === 'connected' ? 'positive' : 'warning', message: `${instance.name || instanceId}: ${message}` })
    } catch (error) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.stockwire.connectionTestFailed') })
    } finally {
      integrationTesting.value = {
        ...integrationTesting.value,
        stockwireInstances: { ...(integrationTesting.value.stockwireInstances || {}), [instanceId]: false },
      }
    }
    return
  }
  const config = {
    api_url: String(instance.api_url || '').trim() || null,
    api_key: String(instance.api_key || '').trim() || null,
  }
  integrationTesting.value = {
    ...integrationTesting.value,
    stockwireInstances: {
      ...(integrationTesting.value.stockwireInstances || {}),
      [instanceId]: true,
    },
  }
  try {
    const result = await settingsStore.testIntegrationConnection('stockwire', config)
    integrationTestResults.value = {
      ...integrationTestResults.value,
      stockwireInstances: {
        ...(integrationTestResults.value.stockwireInstances || {}),
        [instanceId]: result,
      },
    }
    $q.notify({
      type: result.ok ? 'positive' : 'warning',
      message: t('settings.integrations.connectionTestResult', {
        plugin: 'Stockwire',
        target: ` (${instance.name || instanceId})`,
        message: result.message,
      }),
    })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.stockwire.connectionTestFailed')
    integrationTestResults.value = {
      ...integrationTestResults.value,
      stockwireInstances: {
        ...(integrationTestResults.value.stockwireInstances || {}),
        [instanceId]: { ok: false, message },
      },
    }
    $q.notify({ type: 'negative', message })
  } finally {
    integrationTesting.value = {
      ...integrationTesting.value,
      stockwireInstances: {
        ...(integrationTesting.value.stockwireInstances || {}),
        [instanceId]: false,
      },
    }
  }
}

function stockwireTestResult(instanceId) {
  return integrationTestResults.value.stockwireInstances?.[instanceId] || null
}

function isStockwireTesting(instanceId) {
  return !!integrationTesting.value.stockwireInstances?.[instanceId]
}

const stockwireSearchQuery = ref({})
const stockwireSearchResults = ref({})
const stockwireSearchLoading = ref({})

async function searchStockwireCustomers(instanceId, query) {
  const key = String(instanceId || '').trim()
  if (!key) return
  stockwireSearchLoading.value = { ...stockwireSearchLoading.value, [key]: true }
  try {
    const result = await settingsStore.searchStockwireCustomers(key, query)
    stockwireSearchResults.value = { ...stockwireSearchResults.value, [key]: result }
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.stockwire.searchFailed')
    $q.notify({ type: 'negative', message })
    stockwireSearchResults.value = { ...stockwireSearchResults.value, [key]: { customers: [], count: 0 } }
  } finally {
    stockwireSearchLoading.value = { ...stockwireSearchLoading.value, [key]: false }
  }
}

function integrationResult(plugin, target = 'default') {
  if (plugin === 'eventory') {
    return integrationTestResults.value.eventoryInstances?.[target] || null
  }
  return integrationTestResults.value[plugin] || null
}

function isIntegrationTesting(plugin, target = 'default') {
  if (plugin === 'eventory') {
    return !!integrationTesting.value.eventoryInstances?.[target]
  }
  return !!integrationTesting.value[plugin]
}

function integrationEnabled(plugin, target = 'default') {
  if (plugin === 'eventory') {
    const instance = (integrationsDraft.value.eventory_instances || []).find(i => String(i?.id || '').trim() === String(target || '').trim())
    return !!instance?.enabled
  }
  if (plugin === 'productionplanner') return !!integrationsDraft.value.productionplanner?.enabled
  if (plugin === 'twenty') return !!twentyDraft.value.enabled
  if (plugin === 'stockwire') {
    const instance = (integrationsDraft.value.stockwire_instances || []).find(i => String(i?.id || '').trim() === String(target || '').trim())
    return !!instance?.enabled
  }
  return false
}

function integrationConnectedLabel(plugin) {
  if (plugin === 'productionplanner') return t('settings.integrations.productionplanner.connected')
  if (plugin === 'twenty') return t('settings.integrations.twenty.connected')
  if (plugin === 'stockwire') return t('settings.integrations.stockwire.connected')
  return t('settings.integrations.connected')
}

function integrationFailedLabel(plugin) {
  if (plugin === 'productionplanner') return t('settings.integrations.productionplanner.failed')
  if (plugin === 'twenty') return t('settings.integrations.twenty.failed')
  if (plugin === 'stockwire') return t('settings.integrations.stockwire.failed')
  return t('settings.integrations.failed')
}

function integrationHealth(plugin, target = 'default') {
  let res = integrationResult(plugin, target)
  if (plugin === 'twenty' && twentyTestResult.value) {
    res = { ok: !!twentyTestResult.value.success, message: twentyTestResult.value.message }
  }
  if (res) {
    return {
      ok: res.ok,
      label: res.ok ? integrationConnectedLabel(plugin) : integrationFailedLabel(plugin),
      chipClass: res.ok ? 'ec-chip ec-chip--success' : 'ec-chip ec-chip--danger',
    }
  }
  if (integrationEnabled(plugin, target)) {
    return { ok: null, label: t('settings.integrations.notTested'), chipClass: 'ec-chip ec-chip--warning' }
  }
  return { ok: null, label: t('settings.integrations.disabled'), chipClass: 'ec-chip ec-chip--neutral' }
}

function isEventoryPreviewLoading(instanceId) {
  return !!eventoryPreviewLoading.value[String(instanceId || '').trim()]
}

function isEventorySyncLoading(instanceId) {
  const key = String(instanceId || '').trim()
  if (!key) return false
  if (eventorySyncLoading.value[key]) return true
  const instance = (integrationsDraft.value.eventory_instances || []).find(item => String(item?.id || '').trim() === key)
  return Boolean(instance?.sync_running)
}

function eventoryPreviewResult(instanceId) {
  return eventoryPreviewResults.value[String(instanceId || '').trim()] || null
}

function eventorySyncResult(instanceId) {
  return eventorySyncResults.value[String(instanceId || '').trim()] || null
}

function eventorySyncStamp(instance) {
  const ts = String(instance?.last_sync_at || '').trim()
  if (!ts) return 'never'

  const parsed = new Date(ts)
  const dateText = Number.isNaN(parsed.getTime()) ? ts : parsed.toLocaleString()
  const imported = Number(instance?.last_sync_imported || 0)
  const updated = Number(instance?.last_sync_updated || 0)
  const skipped = Number(instance?.last_sync_skipped || 0)
  const total = Number(instance?.last_sync_total || 0)
  return `${dateText} (${imported} imported, ${updated} updated, ${skipped} skipped, ${total} total)`
}

function eventorySyncProgress(instanceId) {
  const key = String(instanceId || '').trim()
  if (!key) return 0
  const instance = (integrationsDraft.value.eventory_instances || []).find(item => String(item?.id || '').trim() === key)
  if (!instance) return 0

  const current = Math.max(0, Number(instance.sync_progress_current || 0))
  const total = Math.max(0, Number(instance.sync_progress_total || 0))
  const percent = Math.max(0, Math.min(100, Number(instance.sync_progress_percent || 0)))
  if (total > 0) {
    return Math.max(percent, Math.min(100, Math.round((current / total) * 100)))
  }
  return percent
}

function eventorySyncProgressLabel(instanceId) {
  const key = String(instanceId || '').trim()
  const instance = (integrationsDraft.value.eventory_instances || []).find(item => String(item?.id || '').trim() === key)
  if (!instance) return 'Sync in progress...'

  const current = Math.max(0, Number(instance.sync_progress_current || 0))
  const total = Math.max(0, Number(instance.sync_progress_total || 0))
  const percent = eventorySyncProgress(key)
  const message = String(instance.sync_message || '').trim()
  const suffix = total > 0 ? `${current}/${total}` : `${current}`
  if (message) {
    return `${message} (${percent}% • ${suffix})`
  }
  return `Sync in progress (${percent}% • ${suffix})`
}

function stopEventorySyncPolling(instanceId) {
  const key = String(instanceId || '').trim()
  if (!key) return
  const timer = eventorySyncPollTimers.value[key]
  if (timer) {
    clearInterval(timer)
    eventorySyncPollTimers.value = {
      ...eventorySyncPollTimers.value,
      [key]: null,
    }
  }
}

function applyEventorySyncStatus(instanceId, status) {
  const key = String(instanceId || '').trim()
  const currentInstances = integrationsDraft.value.eventory_instances || []
  integrationsDraft.value = {
    ...integrationsDraft.value,
    eventory_instances: currentInstances.map(instance => {
      if (String(instance?.id || '').trim() !== key) return instance
      return {
        ...instance,
        sync_running: Boolean(status?.running),
        sync_started_at: status?.started_at || instance.sync_started_at || null,
        sync_finished_at: status?.finished_at || null,
        sync_progress_current: Math.max(0, Number(status?.progress_current || 0)),
        sync_progress_total: Math.max(0, Number(status?.progress_total || 0)),
        sync_progress_percent: Math.max(0, Math.min(100, Number(status?.progress_percent || 0))),
        sync_message: status?.message || null,
        last_sync_imported: Math.max(0, Number(status?.imported || instance.last_sync_imported || 0)),
        last_sync_updated: Math.max(0, Number(status?.updated || instance.last_sync_updated || 0)),
        last_sync_skipped: Math.max(0, Number(status?.skipped || instance.last_sync_skipped || 0)),
        last_sync_total: Math.max(0, Number(status?.total || instance.last_sync_total || 0)),
        last_sync_at: status?.finished_at || instance.last_sync_at || null,
      }
    }),
  }

  if (!status?.running && status?.message) {
    eventorySyncResults.value = {
      ...eventorySyncResults.value,
      [key]: {
        imported: Math.max(0, Number(status?.imported || 0)),
        updated: Math.max(0, Number(status?.updated || 0)),
        skipped: Math.max(0, Number(status?.skipped || 0)),
        total: Math.max(0, Number(status?.total || 0)),
        message: String(status?.message || '').trim(),
      },
    }
  }
}

async function refreshEventorySyncStatus(instanceId, options = {}) {
  const key = String(instanceId || '').trim()
  if (!key) return

  try {
    const status = await settingsStore.getEventorySyncStatus(key)
    applyEventorySyncStatus(key, status)

    if (!status.running) {
      stopEventorySyncPolling(key)
      eventorySyncLoading.value = {
        ...eventorySyncLoading.value,
        [key]: false,
      }
      if (options.notifyWhenDone) {
        $q.notify({ type: 'positive', message: status.message || t('settings.integrations.syncCompleted') })
      }
    }
  } catch (error) {
    stopEventorySyncPolling(key)
    eventorySyncLoading.value = {
      ...eventorySyncLoading.value,
      [key]: false,
    }
    if (options.notifyErrors !== false) {
      const message = error?.response?.data?.detail || error?.message || t('settings.integrations.failedFetchSyncStatus')
      $q.notify({ type: 'negative', message })
    }
  }
}

function startEventorySyncPolling(instanceId, options = {}) {
  const key = String(instanceId || '').trim()
  if (!key) return
  stopEventorySyncPolling(key)

  refreshEventorySyncStatus(key, { notifyWhenDone: false, notifyErrors: options.notifyErrors !== false })

  const timer = setInterval(() => {
    refreshEventorySyncStatus(key, {
      notifyWhenDone: Boolean(options.notifyWhenDone),
      notifyErrors: options.notifyErrors !== false,
    })
  }, 2000)

  eventorySyncPollTimers.value = {
    ...eventorySyncPollTimers.value,
    [key]: timer,
  }
}

async function saveEventory(options = {}) {
  return saveIntegrations(options)
}

async function saveProductionPlanner() {
  integrationsSaving.value = true
  try {
    const productionplanner = integrationsDraft.value.productionplanner ? {
      enabled: Boolean(integrationsDraft.value.productionplanner.enabled),
      api_key: String(integrationsDraft.value.productionplanner.api_key || ''),
      base_url: String(integrationsDraft.value.productionplanner.base_url || DEFAULT_INTEGRATIONS.productionplanner.base_url),
    } : { ...DEFAULT_INTEGRATIONS.productionplanner }

    const saved = await settingsStore.updateIntegrations({
      eventory_instances: (integrationsDraft.value.eventory_instances || []).map((instance, index) => {
        const { _draftKey, _keyManuallyEdited, ...persistedFields } = instance
        return {
          ...persistedFields,
          id: normalizeEventoryInstanceKey(instance.id) || prefillEventoryInstanceKey(instance.name, index),
          name: String(instance.name || '').trim() || `Eventory ${index + 1}`,
        }
      }),
      productionplanner,
      stockwire_instances: integrationsDraft.value.stockwire_instances || [],
    })
    integrationsDraft.value = {
      eventory_instances: withEventoryDraftMeta((saved.eventory_instances || DEFAULT_INTEGRATIONS.eventory_instances).map(instance => ({ ...instance }))),
      productionplanner: saved.productionplanner || { ...DEFAULT_INTEGRATIONS.productionplanner },
      stockwire_instances: saved.stockwire_instances || [],
    }
    $q.notify({ type: 'positive', message: t('settings.integrations.productionplanner.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.failedSave') })
  } finally {
    integrationsSaving.value = false
  }
}

async function saveIntegrations(options = {}) {
  const silent = Boolean(options?.silent)
  const normalizedInstances = (integrationsDraft.value.eventory_instances || []).map((instance, index) => {
    const { _draftKey, _keyManuallyEdited, ...persistedFields } = instance
    return {
      ...persistedFields,
      id: normalizeEventoryInstanceKey(instance.id) || prefillEventoryInstanceKey(instance.name, index),
      name: String(instance.name || '').trim() || `Eventory ${index + 1}`,
    }
  })

  const productionplanner = integrationsDraft.value.productionplanner ? {
    enabled: Boolean(integrationsDraft.value.productionplanner.enabled),
    api_key: String(integrationsDraft.value.productionplanner.api_key || ''),
    base_url: String(integrationsDraft.value.productionplanner.base_url || DEFAULT_INTEGRATIONS.productionplanner.base_url),
  } : { ...DEFAULT_INTEGRATIONS.productionplanner }

  integrationsSaving.value = true
  try {
    const saved = await settingsStore.updateIntegrations({
      eventory_instances: normalizedInstances.length ? normalizedInstances : [{ ...DEFAULT_INTEGRATIONS.eventory_instances[0] }],
      productionplanner,
      stockwire_instances: integrationsDraft.value.stockwire_instances || [],
    })
    integrationsDraft.value = {
      eventory_instances: withEventoryDraftMeta((saved.eventory_instances || DEFAULT_INTEGRATIONS.eventory_instances).map(instance => ({ ...instance }))),
      productionplanner: saved.productionplanner || { ...DEFAULT_INTEGRATIONS.productionplanner },
      stockwire_instances: saved.stockwire_instances || [],
    }
    if (!silent) {
      $q.notify({ type: 'positive', message: t('settings.integrations.updated') })
    }
    return true
  } catch (error) {
    if (!silent) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.failedSave') })
    }
    return false
  } finally {
    integrationsSaving.value = false
  }
}

function formatJson(value) {
  try {
    return JSON.stringify(value ?? {}, null, 2)
  } catch {
    return '{}'
  }
}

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
      if (!['admin', 'manager', 'viewer'].includes(role)) {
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

function applySmtpDraft(settings) {
  const prev = smtpDraft.value
  smtpDraft.value = {
    host: String(settings?.host || ''),
    port: Number(settings?.port || 587),
    username: String(settings?.username || ''),
    password: settings?.password ?? prev?.password ?? '',
    from_email: String(settings?.from_email || ''),
    from_name: String(settings?.from_name || ''),
    use_tls: Boolean(settings?.use_tls),
    resend_api_key: settings?.resend_api_key ?? prev?.resend_api_key ?? '',
  }
}

async function saveSmtpSettings() {
  smtpError.value = ''
  smtpSaving.value = true
  try {
    const saved = await settingsStore.updateSmtpSettings({
      host: String(smtpDraft.value.host || '').trim(),
      port: Number(smtpDraft.value.port || 587),
      username: String(smtpDraft.value.username || '').trim(),
      password: String(smtpDraft.value.password || '').trim(),
      from_email: String(smtpDraft.value.from_email || '').trim(),
      from_name: String(smtpDraft.value.from_name || '').trim(),
      use_tls: Boolean(smtpDraft.value.use_tls),
      resend_api_key: String(smtpDraft.value.resend_api_key || '').trim(),
    })
    applySmtpDraft(saved)
    $q.notify({ type: 'positive', message: t('settings.email.saved') })
  } catch (error) {
    smtpError.value = error?.response?.data?.detail || error?.message || t('settings.email.failedSave')
    $q.notify({ type: 'negative', message: smtpError.value })
  } finally {
    smtpSaving.value = false
  }
}

async function testSmtpSettings() {
  const to = String(smtpTestEmail.value || '').trim()
  if (!to || !to.includes('@')) return
  smtpTesting.value = true
  try {
    await settingsStore.sendTestEmail(to)
    $q.notify({ type: 'positive', message: t('settings.email.testSent') })
  } catch (error) {
    const msg = error?.response?.data?.detail || error?.message || t('settings.email.testFailed')
    console.error('Test email failed:', error)
    $q.notify({ type: 'negative', message: msg })
  } finally {
    smtpTesting.value = false
  }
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

function resolveAssetUrl(value) {
  const raw = String(value || '').trim()
  if (!raw) return ''
  if (/^(https?:|data:|blob:)/i.test(raw)) return raw
  if (raw.startsWith('/')) return `${apiBaseUrl}${raw}`
  return `${apiBaseUrl}/${raw}`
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
    $q.notify({ type: 'positive', message: t('settings.company.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.company.failedSave') })
  }
}

function findEventoryInstanceByKey(instanceId) {
  const raw = String(instanceId || '').trim()
  const normalized = normalizeEventoryInstanceKey(raw)
  return (integrationsDraft.value.eventory_instances || []).find((instance) => {
    const candidate = String(instance.id || '').trim()
    return candidate === raw || normalizeEventoryInstanceKey(candidate) === normalized
  }) || null
}

async function ensureEventoryInstancePersisted(instanceId) {
  const instance = findEventoryInstanceByKey(instanceId)
  if (!instance) return normalizeEventoryInstanceKey(instanceId)

  const normalizedKey = normalizeEventoryInstanceKey(instance.id)
  if (!normalizedKey) return ''

  if (String(instance.id || '').trim() !== normalizedKey) {
    instance.id = normalizedKey
  }

  const ok = await saveIntegrations({ silent: true })
  if (!ok) {
    throw new Error('Please save integration settings before previewing or syncing products')
  }

  return normalizedKey
}

async function testIntegration(plugin, config = null, target = 'default') {
  const pluginKey = String(plugin || '').trim().toLowerCase()
  if (!pluginKey) return

  let sourceConfig = config || integrationsDraft.value[pluginKey]
  if (!sourceConfig) return

  if (pluginKey === 'productionplanner' && !sourceConfig.api_url) {
    sourceConfig = {
      ...sourceConfig,
      api_url: sourceConfig.base_url || DEFAULT_INTEGRATIONS.productionplanner.base_url,
    }
  }

  if (pluginKey === 'eventory') {
    integrationTesting.value = {
      ...integrationTesting.value,
      eventoryInstances: {
        ...(integrationTesting.value.eventoryInstances || {}),
        [target]: true,
      },
    }
  } else {
    integrationTesting.value = {
      ...integrationTesting.value,
      [pluginKey]: true,
    }
  }

  try {
    const result = await settingsStore.testIntegrationConnection(pluginKey, sourceConfig)
    if (pluginKey === 'eventory') {
      integrationTestResults.value = {
        ...integrationTestResults.value,
        eventoryInstances: {
          ...(integrationTestResults.value.eventoryInstances || {}),
          [target]: result,
        },
      }
    } else {
      integrationTestResults.value = {
        ...integrationTestResults.value,
        [pluginKey]: result,
      }
    }
    $q.notify({
      type: result.ok ? 'positive' : 'warning',
      message: `${pluginKey}${pluginKey === 'eventory' ? ` (${target})` : ''} test: ${result.message}`,
    })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.connectionTestFailed')
    if (pluginKey === 'eventory') {
      integrationTestResults.value = {
        ...integrationTestResults.value,
        eventoryInstances: {
          ...(integrationTestResults.value.eventoryInstances || {}),
          [target]: { ok: false, message },
        },
      }
    } else {
      integrationTestResults.value = {
        ...integrationTestResults.value,
        [pluginKey]: { ok: false, message },
      }
    }
    $q.notify({ type: 'negative', message })
  } finally {
    if (pluginKey === 'eventory') {
      integrationTesting.value = {
        ...integrationTesting.value,
        eventoryInstances: {
          ...(integrationTesting.value.eventoryInstances || {}),
          [target]: false,
        },
      }
    } else {
      integrationTesting.value = {
        ...integrationTesting.value,
        [pluginKey]: false,
      }
    }
  }
}

async function loadTwentyConfig() {
  try {
    const data = await settingsStore.fetchTwentyConfig()
    if (data) {
      twentyDraft.value = {
        enabled: data.is_active ?? true,
        api_key: '',
        base_url: data.base_url || 'https://api.twenty.com',
        has_api_key: data.has_api_key ?? false,
        sync_interval_minutes: data.sync_interval_minutes ?? 0,
        webhook_secret: '',
        has_webhook_secret: data.has_webhook_secret ?? false,
        webhook_base_url: data.webhook_base_url || '',
        webhook_base_url_is_env: data.webhook_base_url_is_env ?? false,
        default_webhook_base_url: data.default_webhook_base_url || '',
        schema_provisioned: data.schema_provisioned ?? false,
      }
    }
  } catch {
    twentyDraft.value = { enabled: false, api_key: '', base_url: 'https://api.twenty.com', has_api_key: false, sync_interval_minutes: 0, webhook_secret: '', has_webhook_secret: false, webhook_base_url: '', webhook_base_url_is_env: false, default_webhook_base_url: '', schema_provisioned: false }
  }
}

async function loadTwentySyncStatus() {
  try {
    twentySyncStatus.value = await settingsStore.fetchTwentySyncStatus()
  } catch {
    twentySyncStatus.value = null
  }
}

function generateWebhookSecret() {
  const array = new Uint8Array(32)
  crypto.getRandomValues(array)
  const secret = Array.from(array, b => b.toString(16).padStart(2, '0')).join('')
  twentyDraft.value.webhook_secret = secret
}

async function saveTwentyConfig() {
  const payload = {
    base_url: twentyDraft.value.base_url,
    is_active: twentyDraft.value.enabled,
    sync_interval_minutes: twentyDraft.value.sync_interval_minutes ?? 0,
  }
  if (!twentyDraft.value.webhook_base_url_is_env) {
    payload.webhook_base_url = twentyDraft.value.webhook_base_url || null
  }
  if (twentyDraft.value.api_key) {
    payload.api_key = twentyDraft.value.api_key
  } else if (!twentyDraft.value.has_api_key) {
    payload.clear_api_key = true
  }
  if (twentyDraft.value.webhook_secret) {
    payload.webhook_secret = twentyDraft.value.webhook_secret
  } else if (!twentyDraft.value.has_webhook_secret) {
    payload.clear_webhook_secret = true
  }
  try {
    const data = await settingsStore.saveTwentyConfig(payload)
    twentyDraft.value.has_api_key = data?.has_api_key ?? true
    twentyDraft.value.api_key = ''
    twentyDraft.value.has_webhook_secret = data?.has_webhook_secret ?? true
    twentyDraft.value.webhook_secret = ''
    $q.notify({ type: 'positive', message: t('settings.integrations.twenty.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.twenty.saveFailed') })
  }
}

async function testTwentyConnection() {
  twentyTesting.value = true
  twentyTestResult.value = null
  try {
    const existing = await settingsStore.fetchTwentyConfig().catch(() => null)
    if (existing) {
      const updatePayload = { base_url: twentyDraft.value.base_url }
      if (twentyDraft.value.api_key) {
        updatePayload.api_key = twentyDraft.value.api_key
      }
      await settingsStore.saveTwentyConfig(updatePayload)
    } else {
      await settingsStore.saveTwentyConfig({
        api_key: twentyDraft.value.api_key || '',
        base_url: twentyDraft.value.base_url,
      })
    }
    const result = await settingsStore.testTwentyConnection()
    twentyTestResult.value = result
    if (result.success) {
      twentyDraft.value.has_api_key = true
      twentyDraft.value.api_key = ''
    }
    $q.notify({ type: result.success ? 'positive' : 'warning', message: result.message })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.twenty.testFailed')
    twentyTestResult.value = { success: false, message }
    $q.notify({ type: 'negative', message })
  } finally {
    twentyTesting.value = false
  }
}

function watchTwentyJob(jobRef, intervalRef, unsubscribeRef, jobType, { onUpdate, onComplete, onFailed }) {
  const jobId = jobRef.value?.job_id
  if (!jobId) return

  const topic = `twenty.job.${jobId}`
  let lastReceivedAt = Date.now()

  const unsubscribe = subscribeRealtime((event) => {
    if (event?.topic !== topic) return
    lastReceivedAt = Date.now()
    const payload = event?.payload || {}
    jobRef.value = { ...jobRef.value, ...payload }
    if (onUpdate) onUpdate(payload)
    if (payload.status === 'completed') {
      if (intervalRef.value) {
        clearInterval(intervalRef.value)
        intervalRef.value = null
      }
      if (onComplete) onComplete(payload)
    } else if (payload.status === 'failed') {
      if (intervalRef.value) {
        clearInterval(intervalRef.value)
        intervalRef.value = null
      }
      if (onFailed) onFailed(payload)
    }
  })
  unsubscribeRef.value = unsubscribe

  intervalRef.value = setInterval(async () => {
    if (!jobRef.value || !['pending', 'running'].includes(jobRef.value.status)) {
      if (intervalRef.value) {
        clearInterval(intervalRef.value)
        intervalRef.value = null
      }
      return
    }
    // Skip poll if we got a websocket update recently (within 5s)
    if (Date.now() - lastReceivedAt < 5000) return
    try {
      const job = await settingsStore.fetchTwentySyncJob(jobRef.value.job_id)
      jobRef.value = job
      if (job.status === 'completed') {
        clearInterval(intervalRef.value)
        intervalRef.value = null
        if (onComplete) onComplete(job)
      } else if (job.status === 'failed') {
        clearInterval(intervalRef.value)
        intervalRef.value = null
        if (onFailed) onFailed(job)
      }
    } catch (pollError) {
      console.warn('Failed to poll Twenty job', pollError)
    }
  }, 3000)
}

async function triggerTwentySync() {
  twentySyncing.value = true
  twentySyncJob.value = null
  if (twentySyncPollInterval.value) {
    clearInterval(twentySyncPollInterval.value)
    twentySyncPollInterval.value = null
  }
  if (twentySyncUnsubscribe.value) {
    twentySyncUnsubscribe.value()
    twentySyncUnsubscribe.value = null
  }
  try {
    await saveTwentyConfig()
    const startResult = await settingsStore.triggerTwentySync('both')
    twentySyncJob.value = { ...startResult, synced: 0, failed: 0, processed: 0, total: null, stage: null }
    $q.notify({ type: 'info', message: t('settings.integrations.twenty.syncQueued') })

    watchTwentyJob(twentySyncJob, twentySyncPollInterval, twentySyncUnsubscribe, 'sync', {
      onComplete: async (job) => {
        $q.notify({
          type: job.failed > 0 ? 'warning' : 'positive',
          message: t('settings.integrations.twenty.syncComplete', { synced: job.synced, failed: job.failed }),
        })
        await loadTwentySyncStatus()
      },
      onFailed: (job) => {
        $q.notify({ type: 'negative', message: job.error || t('settings.integrations.twenty.syncFailed') })
      },
    })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.twenty.syncFailed') })
  } finally {
    twentySyncing.value = false
  }
}

async function provisionTwentySchema() {
  twentySchemaProvisioning.value = true
  twentySchemaJob.value = null
  if (twentySchemaPollInterval.value) {
    clearInterval(twentySchemaPollInterval.value)
    twentySchemaPollInterval.value = null
  }
  if (twentySchemaUnsubscribe.value) {
    twentySchemaUnsubscribe.value()
    twentySchemaUnsubscribe.value = null
  }
  try {
    await saveTwentyConfig()
    const startResult = await api.post('/api/v1/integrations/twenty/provision-schema')
    twentySchemaJob.value = { ...startResult.data, type: 'provision-schema' }

    watchTwentyJob(twentySchemaJob, twentySchemaPollInterval, twentySchemaUnsubscribe, 'schema', {
      onComplete: (job) => {
        twentyDraft.value.schema_provisioned = true
        const result = job.result || {}
        const total = (result.custom_fields_created?.length || 0) + (result.custom_objects_created?.length || 0) + (result.webhooks_created?.length || 0)
        const errors = result.errors || []
        if (errors.length && total === 0) {
          twentyDraft.value.schema_provisioned = false
          $q.notify({ type: 'negative', message: t('settings.integrations.twenty.schemaProvisionFailed') + ': ' + errors[0] })
        } else {
          const msg = total > 0
            ? t('settings.integrations.twenty.schemaProvisionedSuccess', { count: total })
            : t('settings.integrations.twenty.schemaProvisionedNoop')
          $q.notify({ type: errors.length ? 'warning' : 'positive', message: msg + (errors.length ? ` (${errors.length} errors)` : '') })
        }
      },
      onFailed: (job) => {
        twentyDraft.value.schema_provisioned = false
        $q.notify({ type: 'negative', message: job.error || t('settings.integrations.twenty.schemaProvisionFailed') })
      },
    })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.twenty.schemaProvisionFailed') })
  } finally {
    twentySchemaProvisioning.value = false
  }
}

async function previewEventoryProducts(instanceId) {
  const key = await ensureEventoryInstancePersisted(instanceId)
  if (!key) return

  eventoryPreviewLoading.value = {
    ...eventoryPreviewLoading.value,
    [key]: true,
  }

  try {
    const result = await settingsStore.previewEventoryProducts(key)
    eventoryPreviewResults.value = {
      ...eventoryPreviewResults.value,
      [key]: result,
    }
    $q.notify({ type: 'positive', message: t('settings.integrations.previewLoaded', { count: result.count }) })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.failedPreviewProducts')
    $q.notify({ type: 'negative', message })
  } finally {
    eventoryPreviewLoading.value = {
      ...eventoryPreviewLoading.value,
      [key]: false,
    }
  }
}

async function syncEventoryProducts(instanceId) {
  const key = await ensureEventoryInstancePersisted(instanceId)
  if (!key) return

  eventorySyncLoading.value = {
    ...eventorySyncLoading.value,
    [key]: true,
  }

  try {
    const result = await settingsStore.syncEventoryProducts(key)

    if (!result.started) {
      eventorySyncLoading.value = {
        ...eventorySyncLoading.value,
        [key]: false,
      }
      await refreshEventorySyncStatus(key, { notifyWhenDone: false })
      $q.notify({ type: 'info', message: result.message || t('settings.integrations.syncAlreadyRunning') })
      return
    }

    startEventorySyncPolling(key, { notifyWhenDone: true, notifyErrors: true })
    $q.notify({ type: 'info', message: result.message || t('settings.integrations.syncStarted') })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.failedSyncProducts')
    $q.notify({ type: 'negative', message })
    eventorySyncLoading.value = {
      ...eventorySyncLoading.value,
      [key]: false,
    }
  } finally {
    // loading is cleared by polling when sync completes
  }
}

function formatOfflineDate(value) {
  if (!value) return '-'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return String(value)
  return parsed.toLocaleString()
}

async function loadOfflineQueue() {
  await pruneStaleBlockedQueuedMutations()
  const rows = await listQueuedMutations()
  const existingIds = new Set(rows.map(row => row.id))
  offlineQueueFailedIds.value = offlineQueueFailedIds.value.filter(id => existingIds.has(id))
  offlineQueueDeferredIds.value = offlineQueueDeferredIds.value.filter(id => existingIds.has(id))
  offlineQueueRows.value = rows.map(row => ({
    ...row,
    status: row.rejected || offlineQueueFailedIdSet.value.has(row.id)
      ? 'failed'
      : offlineQueueDeferredIdSet.value.has(row.id)
        ? 'blocked'
        : 'pending',
  }))
}

async function removeOfflineQueueRow(row) {
  if (!row?.id) return
  await removeQueuedMutation(row.id)
  offlineQueueFailedIds.value = offlineQueueFailedIds.value.filter(id => id !== row.id)
  offlineQueueDeferredIds.value = offlineQueueDeferredIds.value.filter(id => id !== row.id)
  await loadOfflineQueue()
  $q.notify({ type: 'positive', message: t('settings.offlineQueue.queuedOperationRemoved') })
}

async function clearOfflineQueueAll() {
  await clearQueuedMutations()
  offlineQueueFailedIds.value = []
  offlineQueueDeferredIds.value = []
  await loadOfflineQueue()
  $q.notify({ type: 'positive', message: t('settings.offlineQueue.cleared') })
}

async function clearBlockedOfflineQueue() {
  if (!offlineQueueDeferredIds.value.length) {
    $q.notify({ type: 'info', message: t('settings.offlineQueue.noBlockedToClear') })
    return
  }

  const blockedSet = new Set(offlineQueueDeferredIds.value)
  const rows = await listQueuedMutations()
  const blockedRows = rows.filter(row => blockedSet.has(row.id))
  for (const row of blockedRows) {
    if (!row?.id) continue
    await removeQueuedMutation(row.id)
  }
  offlineQueueDeferredIds.value = []
  offlineQueueFailedIds.value = offlineQueueFailedIds.value.filter(id => !blockedSet.has(id))
  await loadOfflineQueue()
  $q.notify({ type: 'positive', message: t('settings.offlineQueue.clearedBlocked', { count: blockedRows.length }) })
}

async function flushOfflineQueueNow() {
  offlineQueueFlushing.value = true
  try {
    const result = await flushQueuedMutations(async (mutation) => {
      await api.request({
        method: mutation.method,
        url: mutation.url,
        data: mutation.data,
        params: mutation.params,
      })
    })
    offlineQueueFailedIds.value = result.failedIds || []
    offlineQueueDeferredIds.value = result.deferredIds || []
    offlineQueueLastResult.value = result
    await loadOfflineQueue()
    $q.notify({
      type: (result.failed || result.deferred) ? 'warning' : 'positive',
      message: t('settings.offlineQueue.flushComplete', { flushed: result.flushed, failed: result.failed, blocked: result.deferred || 0, pruned: result.pruned || 0 }),
    })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.message || t('settings.offlineQueue.flushFailed') })
  } finally {
    offlineQueueFlushing.value = false
  }
}

async function retryFailedOfflineQueue() {
  if (!offlineQueueFailedIds.value.length) {
    $q.notify({ type: 'info', message: t('settings.offlineQueue.noFailedToRetry') })
    return
  }

  offlineQueueRetryingFailed.value = true
  try {
    const failedSet = new Set(offlineQueueFailedIds.value)
    const queueRows = await listQueuedMutations()
    const retryRows = queueRows.filter(row => failedSet.has(row.id))
    let flushed = 0
    let failed = 0
    const failedIds = []

    for (const mutation of retryRows) {
      try {
        await api.request({
          method: mutation.method,
          url: mutation.url,
          data: mutation.data,
          params: mutation.params,
        })
        await removeQueuedMutation(mutation.id)
        flushed += 1
      } catch {
        failed += 1
        failedIds.push(mutation.id)
      }
    }

    offlineQueueFailedIds.value = failedIds
    offlineQueueDeferredIds.value = offlineQueueDeferredIds.value.filter(id => failedIds.includes(id))
    offlineQueueLastResult.value = { flushed, failed }
    await loadOfflineQueue()
    $q.notify({ type: failed ? 'warning' : 'positive', message: t('settings.offlineQueue.retryComplete', { flushed, failed }) })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.message || t('settings.offlineQueue.retryFailedMessage') })
  } finally {
    offlineQueueRetryingFailed.value = false
  }
}

onMounted(async () => {
  authLoading.value = true
  try {
    await Promise.allSettled([
      authStore.fetchUsers(),
      authStore.fetchApiKeys(),
      loadDefinitions(),
      inventoryStore.fetchAll(),
      settingsStore.fetchLocationTypes(),
      settingsStore.fetchCategoryPrefillPaths(),
      settingsStore.fetchProductDefaults(),
      settingsStore.fetchIntegrations(),
      settingsStore.fetchAuthSsoSettings(),
      settingsStore.fetchSmtpSettings(),
      settingsStore.fetchCompanyProfile(),
      jobsStore.fetchAll(),
      companiesStore.fetchAll(),
      fetchVersionInfo(),
      settingsStore.fetchCalendarFeeds(),
    ])
    locationTypeDraft.value = [...settingsStore.locationTypes]
    brandOptionsDraft.value = [...settingsStore.brandOptions]
    manufacturerOptionsDraft.value = [...settingsStore.manufacturerOptions]
    defaultBrandDraft.value = settingsStore.defaultBrand
    defaultManufacturerDraft.value = settingsStore.defaultManufacturer
    brandManufacturerMapDraft.value = { ...(settingsStore.brandManufacturerMap || {}) }
    brandLinksDraft.value = { ...(settingsStore.brandLinks || {}) }
    manufacturerLinksDraft.value = { ...(settingsStore.manufacturerLinks || {}) }
    categoryPrefillDraftText.value = categoryPathsToText(settingsStore.categoryPrefillPaths)
    integrationsDraft.value = {
      eventory_instances: withEventoryDraftMeta((settingsStore.integrations?.eventory_instances || DEFAULT_INTEGRATIONS.eventory_instances).map(instance => ({ ...instance }))),
      productionplanner: settingsStore.integrations?.productionplanner ? { ...settingsStore.integrations.productionplanner } : { ...DEFAULT_INTEGRATIONS.productionplanner },
      stockwire_instances: (settingsStore.integrations?.stockwire_instances || []).map(instance => ({ ...instance })),
    }
    if (settingsStore.integrations?.llm) {
      llmDraft.value = { ...settingsStore.integrations.llm }
    }
    loadTwentyConfig()
    void checkAllPartnerLinks()
    for (const instance of integrationsDraft.value.stockwire_instances || []) {
      if (instance.catalog_sync_running) startPartnerSyncPolling(instance, false)
    }
    loadTwentySyncStatus()
    applyAuthSsoDraft(settingsStore.authSsoSettings)
    applySmtpDraft(settingsStore.smtpSettings)
    for (const instance of integrationsDraft.value.eventory_instances || []) {
      if (instance?.sync_running) {
        const key = String(instance?.id || '').trim()
        if (!key) continue
        eventorySyncLoading.value = {
          ...eventorySyncLoading.value,
          [key]: true,
        }
        startEventorySyncPolling(key, { notifyWhenDone: false, notifyErrors: false })
      }
    }
    applyCompanyProfileDraft(settingsStore.companyProfile)
    await loadOfflineQueue()
  } finally {
    authLoading.value = false
  }
})

onBeforeUnmount(() => {
  for (const timer of Object.values(eventorySyncPollTimers.value || {})) {
    if (timer) clearInterval(timer)
  }
  if (twentySyncPollInterval.value) {
    clearInterval(twentySyncPollInterval.value)
    twentySyncPollInterval.value = null
  }
  if (twentySchemaPollInterval.value) {
    clearInterval(twentySchemaPollInterval.value)
    twentySchemaPollInterval.value = null
  }
  if (twentySyncUnsubscribe.value) {
    twentySyncUnsubscribe.value()
    twentySyncUnsubscribe.value = null
  }
  if (twentySchemaUnsubscribe.value) {
    twentySchemaUnsubscribe.value()
    twentySchemaUnsubscribe.value = null
  }
})
</script>

<template>
  <q-page class="q-pa-md ec-page">
    <EcPageHeader :title="t('settings.title')">
      <q-btn v-if="authStore.isAdmin" flat no-caps color="primary" icon="checklist" :label="t('firstStart.title')" to="/first-start" />
    </EcPageHeader>

    <q-tabs v-model="tab" inline-label align="left" class="q-mb-md">
      <q-tab name="auth" icon="manage_accounts" :label="t('settings.tabs.auth')" />
      <q-tab name="company" icon="business" :label="t('settings.tabs.company')" />
      <q-tab name="modules" icon="toggle_on" :label="t('settings.tabs.modules')" />
      <q-tab name="custom-fields" icon="list_alt" :label="t('settings.tabs.customFields')" />
      <q-tab name="inventory" icon="account_tree" :label="t('settings.tabs.inventory')" />
      <q-tab name="cases" icon="inventory_2" :label="t('cases.title')" />
      <q-tab name="integrations" icon="hub" :label="t('settings.tabs.integrations')" />
      <q-tab name="email" icon="email" :label="t('settings.tabs.email')" />
      <q-tab name="notifications" icon="notifications" :label="t('settings.tabs.notifications')" />
      <q-tab name="offline-queue" icon="sync" :label="t('settings.tabs.offlineQueue')" />
      <q-tab name="calendar-feeds" icon="calendar_month" :label="t('settings.tabs.calendarFeeds')" />
      <q-tab v-if="modulesStore.isOn('leds')" name="warehouse-leds" icon="developer_board" :label="t('settings.tabs.warehouseLeds')" />

      <q-tab v-if="authStore.isAdmin" name="backup" icon="backup" :label="t('backup.title')" />
      <q-tab v-if="authStore.isAdmin" name="sites" icon="warehouse" :label="t('settings.tabs.sites')" />
      <q-tab v-if="authStore.isAdmin" name="sync-log" icon="history" :label="t('settings.tabs.syncLog')" />
      <q-tab name="llm" icon="smart_toy" :label="t('settings.tabs.llm')" />
      <q-tab name="fxRates" icon="currency_exchange" :label="t('settings.tabs.fxRates')" />
      <q-tab name="about" icon="info" :label="t('settings.tabs.about')" />
    </q-tabs>

    <!-- Tabs with unsaved drafts stay alive so switching tabs keeps the edits; the
         others remount and reload their data each time they are opened. -->
    <q-tab-panels v-model="tab" animated keep-alive :keep-alive-include="DRAFT_TABS">
      <q-tab-panel name="auth" class="q-pa-none">
        <SettingsAuthTab />
      </q-tab-panel>

      <q-tab-panel name="company" class="q-pa-none">
        <SettingsCompanyTab />
      </q-tab-panel>

      <q-tab-panel name="modules" class="q-pa-none">
        <SettingsModulesTab />
      </q-tab-panel>

      <q-tab-panel name="custom-fields" class="q-pa-none">
        <SettingsCustomFieldsTab />
      </q-tab-panel>

      <q-tab-panel name="inventory" class="q-pa-none">
        <SettingsInventoryTab />
      </q-tab-panel>

      <q-tab-panel name="cases" class="q-pa-none">
        <SettingsCasesTab />
      </q-tab-panel>

      <q-tab-panel name="integrations" class="q-pa-none">
        <SettingsIntegrationsTab />
      </q-tab-panel>

       <q-tab-panel name="email" class="q-pa-none">
        <SettingsEmailTab />
      </q-tab-panel>

      <q-tab-panel name="notifications" class="q-pa-none">
        <NotificationsSettings />
      </q-tab-panel>

      <q-tab-panel name="offline-queue" class="q-pa-none">
        <SettingsOfflineQueueTab />
      </q-tab-panel>

      <q-tab-panel name="warehouse-leds" class="q-pa-none">
        <WarehouseLedsSettings />
      </q-tab-panel>

      <q-tab-panel name="calendar-feeds" class="q-pa-none">
        <CalendarFeedsSettings />
      </q-tab-panel>

      <q-tab-panel name="llm" class="q-pa-none">
        <SettingsLlmTab />
      </q-tab-panel>

      <q-tab-panel name="about" class="q-pa-none">
        <SettingsAboutTab />
      </q-tab-panel>

      <q-tab-panel v-if="authStore.isAdmin" name="backup" class="q-pa-none">
        <SettingsBackupTab />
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







  </q-page>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuthStore } from '../stores/auth'
import { useModulesStore } from '../stores/modules'
import { useSettingsStore } from '../stores/settings'
import FxRatesManager from '../components/FxRatesManager.vue'
import WarehouseLedsSettings from '../components/WarehouseLedsSettings.vue'
import CalendarFeedsSettings from '../components/CalendarFeedsSettings.vue'
import IntegrationSyncLog from '../components/IntegrationSyncLog.vue'
import SitesSettings from '../components/SitesSettings.vue'
import NotificationsSettings from '../components/NotificationsSettings.vue'
import SettingsAuthTab from '../components/settings/SettingsAuthTab.vue'
import SettingsCompanyTab from '../components/settings/SettingsCompanyTab.vue'
import SettingsCustomFieldsTab from '../components/settings/SettingsCustomFieldsTab.vue'
import SettingsModulesTab from '../components/settings/SettingsModulesTab.vue'
import SettingsInventoryTab from '../components/settings/SettingsInventoryTab.vue'
import SettingsCasesTab from '../components/settings/SettingsCasesTab.vue'
import SettingsIntegrationsTab from '../components/settings/SettingsIntegrationsTab.vue'
import SettingsEmailTab from '../components/settings/SettingsEmailTab.vue'
import SettingsOfflineQueueTab from '../components/settings/SettingsOfflineQueueTab.vue'
import SettingsLlmTab from '../components/settings/SettingsLlmTab.vue'
import SettingsBackupTab from '../components/settings/SettingsBackupTab.vue'
import SettingsAboutTab from '../components/settings/SettingsAboutTab.vue'
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'

const route = useRoute()
const DRAFT_TABS = ['auth', 'backup', 'company', 'custom-fields', 'inventory', 'cases', 'integrations', 'email', 'llm']

const { t } = useI18n()

const authStore = useAuthStore()
const modulesStore = useModulesStore()

const ADMIN_TABS = ['backup', 'sites', 'sync-log']
const knownTabs = new Set([
  ...DRAFT_TABS, 'notifications', 'offline-queue', 'calendar-feeds', 'fxRates', 'about', 'modules',
  ...(modulesStore.isOn('leds') ? ['warehouse-leds'] : []),
  ...(authStore.isAdmin ? ADMIN_TABS : []),
])
const requestedTab = String(route.query.tab || '')
const tab = ref(knownTabs.has(requestedTab) ? requestedTab : 'auth')

const settingsStore = useSettingsStore()

// The calendar feeds tab reads the feeds from the store.
onMounted(() => settingsStore.fetchCalendarFeeds())
</script>

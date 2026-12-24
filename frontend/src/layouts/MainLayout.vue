<template>
  <q-layout view="hHh lpR fFf" class="ec-layout">
    <EcHeader
      :title="settingsStore.companyProfile?.company_name || t('app.name')"
      :logo="pickCompanyLogo(settingsStore.companyProfile, $q.dark.isActive)"
      :menu-label="t('app.menu')"
      @menu="handleMenuClick"
    >
      <AutoSaveStatus v-if="autoSaveStore.activeKey" :session-key="autoSaveStore.activeKey" />
      <EcThemeSwitch :model-value="themeMode" :label="t('app.theme.label')" :labels="themeLabels" @update:model-value="setTheme" />
      <q-btn
        flat
        dense
        round
        icon="smart_toy"
        :color="assistantStore.isOpen ? 'primary' : undefined"
        @click="assistantStore.toggle()"
        :aria-label="t('assistant.title')"
      />
      <template v-if="authStore.me">
        <q-btn flat dense no-caps :label="authStore.me.full_name" @click="goToProfile" />
        <q-btn flat dense round icon="logout" :aria-label="t('app.actions.logout')" @click="logout" />
      </template>
    </EcHeader>

    <q-drawer
      v-model="drawerOpen"
      side="left"
      bordered
      :width="drawerWidth"
      :mini="miniActive && !drawerExpanded"
      :mini-width="56"
      :overlay="isPhone"
      :behavior="isPhone ? 'mobile' : 'desktop'"
      class="ec-drawer"
    >
       <q-scroll-area class="fit">
        <q-list padding>
          <q-item-label v-if="!isFolded" header class="ec-drawer-header">{{ t('app.navigation') }}</q-item-label>

          <!-- Folded (mini) view: flat icons for every page so nested routes stay reachable -->
          <template v-if="isFolded">
            <q-item
              v-for="item in allNavItems"
              :key="item.to"
              clickable
              v-ripple
              :to="item.to"
              :active="isNavActive(item.to)"
              @click="onChildNavigate"
              dense
            >
              <q-item-section avatar>
                <q-icon :name="item.icon" class="text-primary" />
              </q-item-section>
              <q-tooltip anchor="center right" self="center left" :offset="[8, 0]">
                {{ t(item.labelKey) }}
              </q-tooltip>
            </q-item>
          </template>

          <!-- Expanded view: grouped navigation -->
          <template v-else>
            <!-- Home -->
            <q-item
              clickable
              v-ripple
              to="/"
              :active="isNavActive('/')"
              @click="onChildNavigate"
            >
              <q-item-section avatar>
                <q-icon name="home" class="text-primary" />
              </q-item-section>
              <q-item-section :class="$q.dark.isActive ? 'text-grey-3' : 'text-grey-8'">
                {{ t('app.nav.home') }}
              </q-item-section>
            </q-item>
            <q-separator />

            <!-- Grouped nav items -->
            <q-expansion-item
              v-for="group in visibleNavGroups"
              :key="group.key"
              :label="t(group.labelKey)"
              :icon="group.icon"
              v-model="expandedGroups[group.key]"
              :header-inset-level="0"
              content-inset-level="0.2"
              dense
            >
              <q-item
                v-for="child in group.children"
                :key="child.to"
                clickable
                v-ripple
                :to="child.to"
                :active="isNavActive(child.to)"
                @click="onChildNavigate"
              >
                <q-item-section avatar>
                  <q-icon :name="child.icon" class="text-primary" />
                </q-item-section>
                <q-item-section :class="$q.dark.isActive ? 'text-grey-3' : 'text-grey-8'">
                  {{ t(child.labelKey) }}
                </q-item-section>
              </q-item>
            </q-expansion-item>

            <!-- Standalone items -->
            <q-separator />
            <q-item
              clickable
              v-ripple
              to="/activity"
              :active="isNavActive('/activity')"
              @click="onChildNavigate"
            >
              <q-item-section avatar>
                <q-icon name="history" class="text-primary" />
              </q-item-section>
              <q-item-section :class="$q.dark.isActive ? 'text-grey-3' : 'text-grey-8'">
                {{ t('app.nav.activity') }}
              </q-item-section>
            </q-item>
            <q-item
              clickable
              v-ripple
              to="/reports"
              :active="isNavActive('/reports')"
              @click="onChildNavigate"
            >
              <q-item-section avatar>
                <q-icon name="summarize" class="text-primary" />
              </q-item-section>
              <q-item-section :class="$q.dark.isActive ? 'text-grey-3' : 'text-grey-8'">
                {{ t('app.nav.reports') }}
              </q-item-section>
            </q-item>
            <q-item
              clickable
              v-ripple
              to="/help"
              :active="isNavActive('/help')"
              @click="onChildNavigate"
            >
              <q-item-section avatar>
                <q-icon name="help" class="text-primary" />
              </q-item-section>
              <q-item-section :class="$q.dark.isActive ? 'text-grey-3' : 'text-grey-8'">
                {{ t('app.nav.help') }}
              </q-item-section>
            </q-item>
            <q-item
              v-if="authStore.canManageSettings"
              clickable
              v-ripple
              to="/settings"
              :active="isNavActive('/settings')"
              @click="onChildNavigate"
            >
              <q-item-section avatar>
                <q-icon name="tune" class="text-primary" />
              </q-item-section>
              <q-item-section :class="$q.dark.isActive ? 'text-grey-3' : 'text-grey-8'">
                {{ t('app.nav.settings') }}
              </q-item-section>
            </q-item>
          </template>
        </q-list>
      </q-scroll-area>
    </q-drawer>

    <q-drawer
      v-model="assistantStore.isOpen"
      side="right"
      bordered
      :width="380"
      :mini-width="0"
      :overlay="isPhone"
      :behavior="isPhone ? 'mobile' : 'desktop'"
      class="ec-assistant-drawer"
    >
      <AssistantDrawer />
    </q-drawer>

    <q-page-container>
      <HeldChangesBanner />
      <router-view />
    </q-page-container>

    <!-- Interactive click-through walkthrough overlay -->
    <HelpTour />

    <UndoConfirmDialog
      v-model="autoSaveStore.undoDialog.open"
      :entry="autoSaveStore.undoDialog.entry"
      :direction="autoSaveStore.undoDialog.direction"
      @cancel="autoSaveStore.undoDialog.open = false"
      @confirm="confirmGlobalUndo"
    />
  </q-layout>
</template>

<script setup>
import { ref, computed, reactive, onMounted, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import EcHeader from '@sj-tech-sweden/ui/vue/EcHeader.vue'
import EcThemeSwitch from '@sj-tech-sweden/ui/vue/EcThemeSwitch.vue'
import { useAuthStore } from '../stores/auth'
import { useSettingsStore } from '../stores/settings'
import { useAssistantStore } from '../stores/assistantStore'
import { getUserLocalePreference, resolveAppLocale, setLocale } from '../i18n'
import AssistantDrawer from '../components/AssistantDrawer.vue'
import HeldChangesBanner from '../components/HeldChangesBanner.vue'
import HelpTour from '../components/HelpTour.vue'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'
import { useAutoSaveStore } from '../stores/autoSave'
import { useSitesStore } from '../stores/sites'
import { useModulesStore } from '../stores/modules'
import { pickCompanyLogo } from '../utils/company-logo'
import { readThemeMode, saveThemeMode } from '../utils/theme'

const drawerOpen = ref(false)
const drawerExpanded = ref(false)
const forceMini = ref(false)
const authStore = useAuthStore()
const settingsStore = useSettingsStore()
const autoSaveStore = useAutoSaveStore()
const sitesStore = useSitesStore()
const modulesStore = useModulesStore()

async function confirmGlobalUndo() {
  const result = autoSaveStore.undoDialog.direction === 'redo'
    ? await autoSaveStore.confirmRedoDialog()
    : await autoSaveStore.confirmUndoDialog()
  if (!result?.ok && result?.error) {
    $q.notify({ type: 'negative', message: result.error })
  }
}
const assistantStore = useAssistantStore()
const router = useRouter()
const route = useRoute()
const $q = useQuasar()
const { t } = useI18n()

const themeMode = ref(readThemeMode())
const themeLabels = computed(() => ({ light: t('app.theme.light'), dark: t('app.theme.dark'), auto: t('app.theme.auto') }))

function setTheme(mode) {
  themeMode.value = mode
  saveThemeMode(mode)
}

onMounted(() => {
  if (authStore.me) {
    settingsStore.fetchCompanyProfile().catch(() => {})
  }

  const userId = authStore.me?.id || null
  const preferred = userId
    ? resolveAppLocale(userId)
    : localStorage.getItem('sw_locale') || resolveAppLocale(null)
  setLocale(preferred)
})

watch(
  () => authStore.me?.id,
  (userId) => {
    if (!userId) return
    // Sites show up in pickers only when there is more than one; failures are not fatal.
    sitesStore.fetchAll().catch(() => {})
    sitesStore.fetchMine().catch(() => {})
    modulesStore.fetch().catch(() => {})
    const perUserLocale = getUserLocalePreference(userId)
    if (!perUserLocale) return
    setLocale(perUserLocale)
  },
  { immediate: true },
)

// A module can be turned off while one of its pages is open.
watch(
  () => modulesStore.isPathOn(route.path),
  (on) => {
    if (!on) router.replace('/')
  },
)

async function logout() {
  authStore.logout()
  router.push('/login')
}

function goToProfile() {
  router.push('/profile')
}

// ── Grouped navigation ──────────────────────────────────────────────────────

const NAV_STORAGE_KEY = 'ec_nav_expanded'

function loadExpandedState() {
  try {
    const raw = localStorage.getItem(NAV_STORAGE_KEY)
    return raw ? JSON.parse(raw) : {}
  } catch {
    return {}
  }
}

function saveExpandedState(state) {
  try {
    localStorage.setItem(NAV_STORAGE_KEY, JSON.stringify(state))
  } catch {
    // ignore storage errors
  }
}

const navGroups = [
  {
    key: 'inventory',
    icon: 'inventory_2',
    labelKey: 'app.nav.group.inventory',
    children: [
      { icon: 'inventory_2', labelKey: 'app.nav.inventory', to: '/inventory' },
      { icon: 'storefront', labelKey: 'app.nav.vendorCatalog', to: '/vendor-catalog' },
      { icon: 'receipt_long', labelKey: 'app.nav.purchaseOrders', to: '/purchase-orders' },
      // Receiving changes stock, so viewers cannot do it (#953).
      { icon: 'local_shipping', labelKey: 'app.nav.receive', to: '/receive', requiresScan: true },
      // Moving gear between sites only matters when there is more than one.
      { icon: 'swap_horiz', labelKey: 'app.nav.transfers', to: '/transfers', requiresMultiSite: true },
      { icon: 'print', labelKey: 'app.nav.labels', to: '/labels' },
      { icon: 'qr_code_scanner', labelKey: 'app.nav.scan', to: '/scan' },
      { icon: 'fact_check', labelKey: 'app.nav.stocktake', to: '/stocktake' },
    ],
  },
  {
    key: 'maintenance',
    icon: 'build_circle',
    labelKey: 'app.nav.group.maintenance',
    children: [
      { icon: 'build_circle', labelKey: 'app.nav.maintenance', to: '/maintenance' },
    ],
  },
  {
    key: 'operations',
    icon: 'work',
    labelKey: 'app.nav.group.operations',
    children: [
      { icon: 'work', labelKey: 'app.nav.jobs', to: '/jobs' },
      { icon: 'assignment_late', labelKey: 'app.nav.returnFollowUps', to: '/returns/follow-ups' },
      { icon: 'folder', labelKey: 'app.nav.projects', to: '/projects' },
      { icon: 'payments', labelKey: 'app.nav.finance', to: '/finance', requiresFinance: true },
      { icon: 'alt_route', labelKey: 'app.nav.routePlanner', to: '/route-planner' },
      { icon: 'tv', labelKey: 'app.nav.displays', to: '/displays' },
    ],
  },
  {
    key: 'people',
    icon: 'groups',
    labelKey: 'app.nav.group.people',
    children: [
      { icon: 'business', labelKey: 'app.nav.companies', to: '/companies' },
      { icon: 'person', labelKey: 'app.nav.persons', to: '/persons' },
      { icon: 'groups', labelKey: 'app.nav.crew', to: '/crew' },
      { icon: 'place', labelKey: 'app.nav.venues', to: '/venues' },
    ],
  },
]

const expandedGroups = reactive(loadExpandedState())

watch(expandedGroups, (val) => {
  saveExpandedState({ ...val })
}, { deep: true })

function onChildNavigate() {
  if (isPhone.value) {
    drawerOpen.value = false
  }
}

// ── Responsive mode helpers ─────────────────────────────────────────────────

const isPhone = computed(() => $q.screen.width < 600)
const isMiniMode = computed(() => $q.screen.width >= 600 && $q.screen.width < 1024)
const isDesktop = computed(() => $q.screen.width >= 1024)

const miniActive = computed(() => isMiniMode.value || forceMini.value)

const isFolded = computed(() => miniActive.value && !drawerExpanded.value)

const drawerWidth = computed(() => 280)

// Hide entries the signed-in role cannot use, and modules that are turned off (the router guard enforces the same).
const visibleNavGroups = computed(() => navGroups.map(group => ({
  ...group,
  children: group.children.filter(child => (!child.requiresScan || authStore.canScan) && (!child.requiresFinance || authStore.canSeeFinances) && (!child.requiresMultiSite || sitesStore.multiSite) && modulesStore.isPathOn(child.to)),
})).filter(group => group.children.length))

// Every address starts with "/", so Home is only active on its own page. The other items
// stay active on the pages below them, such as a job under Jobs.
function isNavActive(to) {
  return route.path === to || (to !== '/' && route.path.startsWith(`${to}/`))
}

const allNavItems = computed(() => {
  const items = [
    { icon: 'home', labelKey: 'app.nav.home', to: '/' },
  ]
  visibleNavGroups.value.forEach((group) => {
    group.children.forEach((child) => {
      items.push({ icon: child.icon, labelKey: child.labelKey, to: child.to })
    })
  })
  items.push({ icon: 'history', labelKey: 'app.nav.activity', to: '/activity' })
  items.push({ icon: 'summarize', labelKey: 'app.nav.reports', to: '/reports' })
  items.push({ icon: 'help', labelKey: 'app.nav.help', to: '/help' })
  if (authStore.canManageSettings) {
    items.push({ icon: 'tune', labelKey: 'app.nav.settings', to: '/settings' })
  }
  return items
})

function setDrawerForScreen() {
  if (forceMini.value) {
    drawerOpen.value = true
    drawerExpanded.value = false
    return
  }
  if (isDesktop.value) {
    drawerOpen.value = true
    drawerExpanded.value = false
  } else if (isMiniMode.value) {
    drawerOpen.value = true
    drawerExpanded.value = false
  } else {
    drawerOpen.value = false
    drawerExpanded.value = false
  }
}

setDrawerForScreen()
watch(() => $q.screen.width, () => setDrawerForScreen())

function handleMenuClick() {
  if (isPhone.value) {
    drawerOpen.value = !drawerOpen.value
    return
  }
  forceMini.value = !forceMini.value
  drawerOpen.value = true
  drawerExpanded.value = false
}
</script>

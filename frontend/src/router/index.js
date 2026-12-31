import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '../stores/auth'
import { useModulesStore } from '../stores/modules'
import { isChunkLoadError, reloadForStaleChunk } from '../utils/chunk-reload'
import MainLayout from '../layouts/MainLayout.vue'
import AuthLayout from '../layouts/AuthLayout.vue'
import LoginPage from '../pages/LoginPage.vue'
import SetupPage from '../pages/SetupPage.vue'

const NAVIGATION_FLUSH_TIMEOUT_MS = 3000

const routes = [
  {
    path: '/auth',
    redirect: '/settings?tab=auth',
  },
  {
    path: '/display',
    component: () => import('../pages/DisplayPage.vue'),
    meta: { public: true }
  },
  {
    path: '/login',
    component: AuthLayout,
    meta: { public: true },
    children: [{ path: '', component: LoginPage }]
  },
  {
    path: '/setup',
    component: AuthLayout,
    meta: { public: true },
    children: [{ path: '', component: SetupPage }]
  },
  {
    path: '/forgot-password',
    name: 'forgot-password',
    component: AuthLayout,
    meta: { public: true },
    children: [{ path: '', component: () => import('../pages/ForgotPasswordPage.vue') }]
  },
  {
    path: '/reset-password/:token',
    name: 'reset-password',
    component: AuthLayout,
    meta: { public: true },
    children: [{ path: '', component: () => import('../pages/ResetPasswordPage.vue') }]
  },
  {
    path: '/invitation/:token',
    name: 'invitation',
    component: AuthLayout,
    meta: { public: true },
    children: [{ path: '', component: () => import('../pages/InvitationPage.vue') }]
  },
  {
    path: '/',
    component: MainLayout,
    children: [
      { path: '', component: () => import('../pages/HomePage.vue') },
      { path: 'auth', redirect: '/settings?tab=auth' },
      { path: 'inventory', component: () => import('../pages/InventoryPage.vue') },
      { path: 'vendor-catalog', component: () => import('../pages/VendorCatalogPage.vue') },
      { path: 'purchase-orders', component: () => import('../pages/PurchaseOrdersPage.vue') },
      { path: 'receive', component: () => import('../pages/ReceivePage.vue') },
      { path: 'transfers', component: () => import('../pages/TransfersPage.vue') },
      { path: 'transfers/:id', component: () => import('../pages/TransferDetailPage.vue') },
      { path: 'labels', component: () => import('../pages/LabelsPage.vue') },
      { path: 'scan', component: () => import('../pages/ScanPage.vue') },
      { path: 'packing/:jobId', component: () => import('../pages/PackingModePage.vue') },
      { path: 'check-in/:jobId', component: () => import('../pages/PackingModePage.vue') },
      { path: 'unpack', component: () => import('../pages/UnpackPage.vue') },
      { path: 'returns/follow-ups', component: () => import('../pages/ReturnFollowUpsPage.vue') },
      { path: 'stocktake', component: () => import('../pages/StocktakePage.vue') },
      { path: 'stocktake/:id', component: () => import('../pages/StocktakeCountPage.vue') },
      { path: 'displays', component: () => import('../pages/DisplaysPage.vue') },
      { path: 'maintenance', component: () => import('../pages/MaintenancePage.vue') },
      { path: 'defects', redirect: '/maintenance' },
      { path: 'activity', component: () => import('../pages/ActivityPage.vue') },
      { path: 'jobs', component: () => import('../pages/JobsPage.vue') },
      { path: 'jobs/new', component: () => import('../pages/JobDetailPage.vue') },
      { path: 'jobs/:jobId', component: () => import('../pages/JobDetailPage.vue') },
      { path: 'projects', component: () => import('../pages/ProjectsPage.vue') },
      { path: 'companies', component: () => import('../pages/CompaniesPage.vue') },
      { path: 'companies/new', component: () => import('../pages/CompanyDetailPage.vue') },
      { path: 'companies/:companyId', component: () => import('../pages/CompanyDetailPage.vue') },
      { path: 'persons', component: () => import('../pages/PersonsPage.vue') },
      { path: 'persons/new', component: () => import('../pages/PersonDetailPage.vue') },
      { path: 'persons/:personId', component: () => import('../pages/PersonDetailPage.vue') },
      { path: 'customers', redirect: '/companies' },
      { path: 'customers/new', redirect: '/companies/new' },
      { path: 'customers/:customerId', redirect: to => `/companies/${to.params.customerId}` },
      { path: 'suppliers', redirect: '/companies?tab=product_supplier' },
      { path: 'crew', component: () => import('../pages/CrewPage.vue') },
      { path: 'crew/new', component: () => import('../pages/CrewDetailPage.vue') },
      { path: 'crew/:crewMemberId', component: () => import('../pages/CrewDetailPage.vue') },
      { path: 'venues', component: () => import('../pages/VenuesPage.vue') },
      { path: 'reports', component: () => import('../pages/ReportsPage.vue') },
      { path: 'profile', component: () => import('../pages/ProfilePage.vue') },
      { path: 'settings', component: () => import('../pages/SettingsPage.vue') },
      { path: 'first-start', component: () => import('../pages/FirstStartPage.vue') },
      { path: 'finance', component: () => import('../pages/FinancePage.vue') },
      { path: 'route-planner', component: () => import('../pages/RoutePlannerPage.vue') },
      { path: 'help', component: () => import('../pages/HelpPage.vue') },
      { path: 'help/:articleId', component: () => import('../pages/HelpPage.vue') },
      { path: ':pathMatch(.*)*', component: () => import('../pages/NotFoundPage.vue') }
    ]
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async (to, from) => {
  if (to.meta.public) return true

  // Flush any pending auto-save edits before leaving the current view, so the
  // next page loads the saved values. Routes are mostly unnamed, so check
  // `matched` (empty only on the initial navigation) rather than `from.name`.
  // A slow save must not freeze navigation: wait at most a few seconds; the
  // save itself carries on in the background.
  if (from.matched.length && to.fullPath !== from.fullPath) {
    try {
      const { useAutoSaveStore } = await import('../stores/autoSave')
      await Promise.race([
        useAutoSaveStore().flushAll('navigation'),
        new Promise(resolve => setTimeout(resolve, NAVIGATION_FLUSH_TIMEOUT_MS)),
      ])
    } catch {
      // Never block navigation because the best-effort flush failed.
    }
  }

  const authStore = useAuthStore()
  if (!authStore.isAuthenticated) {
    try {
      const setupNeeded = await authStore.checkBootstrap()
      if (setupNeeded) return '/setup'
    } catch {
      // If backend unreachable, go to login anyway
    }
    sessionStorage.setItem('sw_login_redirect', to.fullPath)
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  if (to.path.startsWith('/settings') && !authStore.canManageSettings) {
    return '/jobs'
  }

  if (to.path.startsWith('/first-start') && !authStore.isAdmin) {
    return '/'
  }

  if (to.path.startsWith('/finance') && !authStore.canSeeFinances) {
    return '/jobs'
  }

  if (!await useModulesStore().checkPath(to.path)) return '/'

  // Receiving goods changes stock, so viewers cannot do it (#953).
  if (to.path.startsWith('/receive') && !authStore.canScan) {
    return '/purchase-orders'
  }

  return true
})

// A lazy page chunk from an older release can be gone after an update; reload
// into the requested page instead of leaving navigation dead.
router.onError((error, to) => {
  if (isChunkLoadError(error)) reloadForStaleChunk(to?.fullPath)
})

export default router

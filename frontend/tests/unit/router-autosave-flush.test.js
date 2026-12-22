import { beforeEach, describe, expect, it, vi } from 'vitest'

const m = vi.hoisted(() => ({ flushAll: vi.fn(), Stub: { render: () => null } }))
vi.mock('../../src/layouts/MainLayout.vue', () => ({ default: m.Stub }))
vi.mock('../../src/layouts/AuthLayout.vue', () => ({ default: m.Stub }))
vi.mock('../../src/pages/LoginPage.vue', () => ({ default: m.Stub }))
vi.mock('../../src/pages/SetupPage.vue', () => ({ default: m.Stub }))
vi.mock('../../src/pages/JobsPage.vue', () => ({ default: m.Stub }))
vi.mock('../../src/pages/InventoryPage.vue', () => ({ default: m.Stub }))
vi.mock('../../src/stores/auth', () => ({
  useAuthStore: () => ({ isAuthenticated: true, canEdit: true, canManageSettings: true }),
}))
vi.mock('../../src/stores/autoSave', () => ({
  useAutoSaveStore: () => ({ flushAll: m.flushAll }),
}))
vi.mock('../../src/pages/HomePage.vue', () => ({ default: m.Stub }))
vi.mock('../../src/stores/modules', () => ({
  useModulesStore: () => ({ checkPath: async path => path !== '/crew' }),
}))

import router from '../../src/router'

beforeEach(() => {
  m.flushAll.mockReset()
})

describe('auto-save flush on navigation', () => {
  it('flushes pending edits when leaving an unnamed route', async () => {
    m.flushAll.mockResolvedValue([])
    await router.push('/jobs')
    expect(m.flushAll).not.toHaveBeenCalled() // initial navigation

    await router.push('/inventory')
    expect(m.flushAll).toHaveBeenCalledWith('navigation')
    expect(router.currentRoute.value.path).toBe('/inventory')
  })

  it('does not freeze navigation while a save hangs', async () => {
    vi.useFakeTimers()
    try {
      m.flushAll.mockReturnValue(new Promise(() => {}))
      const navigation = router.push('/jobs')
      await vi.advanceTimersByTimeAsync(3000)
      await navigation
      expect(router.currentRoute.value.path).toBe('/jobs')
    } finally {
      vi.useRealTimers()
    }
  })

  it('sends pages of a module that is turned off to the home page', async () => {
    await router.push('/crew')
    expect(router.currentRoute.value.path).toBe('/')
  })
})

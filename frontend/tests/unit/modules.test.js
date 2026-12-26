import { readFileSync } from 'node:fs'

import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), put: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: vi.fn(() => true),
  queueMutation: vi.fn(),
  cacheSnapshot: vi.fn(),
  readSnapshot: vi.fn(),
}))

import { api } from '../../src/boot/axios'
import en from '../../src/i18n/locales/en'
import { isOnline, queueMutation, readSnapshot } from '../../src/services/offline/orbitSync'
import { useAuthStore } from '../../src/stores/auth'
import { useModulesStore } from '../../src/stores/modules'
import { MODULES, isModuleOn, moduleForPath } from '../../src/utils/modules'

const rules = changes => ({ disabled: [], roles: {}, users: {}, ...changes })

function signIn(id, role) {
  useAuthStore().me = { id, role }
}

async function adminStore() {
  signIn(1, 'admin')
  api.get.mockResolvedValue({ data: rules() })
  const store = useModulesStore()
  await store.fetchRules()
  return store
}

describe('modules', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.clearAllMocks()
    isOnline.mockReturnValue(true)
    setActivePinia(createPinia())
  })

  it('matches whole path segments', () => {
    expect(moduleForPath('/crew/12?tab=skills')).toBe('crew')
    expect(moduleForPath('/receive')).toBe('purchasing')
    expect(moduleForPath('/crewing')).toBe(null)
    expect(moduleForPath('/jobs/1')).toBe(null)
    expect(moduleForPath('/returns/follow-ups')).toBe('followUps')
  })

  it('lets the most specific setting count: user, role, everyone', () => {
    const rules = { disabled: ['crew'], roles: { warehouse: { crew: true, finance: false } }, users: { 7: { crew: false, finance: true } } }
    expect(isModuleOn(rules, 'crew')).toBe(false)
    expect(isModuleOn(rules, 'crew', { role: 'warehouse', userId: 8 })).toBe(true)
    expect(isModuleOn(rules, 'finance', { role: 'warehouse', userId: 8 })).toBe(false)
    expect(isModuleOn(rules, 'crew', { role: 'warehouse', userId: 7 })).toBe(false)
    expect(isModuleOn(rules, 'finance', { role: 'warehouse', userId: 7 })).toBe(true)
    expect(isModuleOn(rules, 'labels', { role: 'viewer', userId: 9 })).toBe(true)
  })

  it('hides a module that was turned off, also before the first answer from the server', async () => {
    const store = await adminStore()
    expect(store.isPathOn('/crew')).toBe(true)
    api.put.mockResolvedValue({ data: rules({ disabled: ['crew'] }) })
    await store.setModule('crew', false)
    expect(api.put).toHaveBeenCalledWith('/api/v1/settings/modules/crew', { enabled: false })

    setActivePinia(createPinia())
    signIn(1, 'admin')
    expect(useModulesStore().isPathOn('/crew/3')).toBe(false)
    expect(useModulesStore().isOn(null)).toBe(true)
  })

  it('saves a setting for a role or a user, and changes the own menu only when it applies', async () => {
    const store = await adminStore()
    api.put.mockImplementation(async () => ({ data: store.rules }))
    await store.setModule('crew', false, { role: 'warehouse' })
    expect(api.put).toHaveBeenLastCalledWith('/api/v1/settings/modules/roles/warehouse/crew', { enabled: false })
    expect(store.isOn('crew')).toBe(true)
    await store.setModule('crew', false, { role: 'admin' })
    expect(store.isOn('crew')).toBe(false)
    await store.setModule('crew', true, { userId: 1 })
    expect(api.put).toHaveBeenLastCalledWith('/api/v1/settings/modules/users/1/crew', { enabled: true })
    expect(store.isOn('crew')).toBe(true)
    await store.setModule('crew', null, { userId: 1 })
    expect(store.rules).toEqual({ disabled: [], roles: { warehouse: { crew: false }, admin: { crew: false } }, users: { 1: {} } })
    expect(store.isOn('crew')).toBe(false)
  })

  it('puts the switch back when saving fails, and queues it offline', async () => {
    const store = await adminStore()
    api.put.mockRejectedValue(new Error('no'))
    await expect(store.setModule('finance', false)).rejects.toThrow('no')
    expect(store.isOn('finance')).toBe(true)

    isOnline.mockReturnValue(false)
    await store.setModule('finance', false)
    expect(store.isOn('finance')).toBe(false)
    expect(queueMutation).toHaveBeenCalledWith({ method: 'put', url: '/api/v1/settings/modules/finance', data: { enabled: false } })
  })

  it('shows the settings that were loaded last when offline', async () => {
    isOnline.mockReturnValue(false)
    api.get.mockRejectedValue(new Error('offline'))
    readSnapshot.mockResolvedValue(rules({ disabled: ['crew'] }))
    const store = useModulesStore()
    await store.fetchRules()
    expect(store.rules.disabled).toEqual(['crew'])
  })

  it('follows the person who signs in on a shared device, also offline', async () => {
    signIn(1, 'admin')
    const store = useModulesStore()
    api.get.mockResolvedValue({ data: { disabled: ['crew'] } })
    await store.fetch()
    signIn(2, 'viewer')
    expect(store.isOn('crew')).toBe(true)
    api.get.mockResolvedValue({ data: { disabled: ['finance'] } })
    await store.fetch()

    isOnline.mockReturnValue(false)
    setActivePinia(createPinia())
    signIn(1, 'admin')
    expect(useModulesStore().disabled).toEqual(['crew'])
    signIn(2, 'viewer')
    expect(useModulesStore().disabled).toEqual(['finance'])
  })

  it('keeps an answer that comes late with the person who asked', async () => {
    signIn(1, 'admin')
    const store = useModulesStore()
    let answer
    api.get.mockReturnValue(new Promise(resolve => { answer = resolve }))
    const asked = store.fetch()
    signIn(2, 'viewer')
    answer({ data: { disabled: ['crew'] } })
    await asked
    expect(store.isOn('crew')).toBe(true)
  })

  it('asks the server before turning away a link, since the stored list may be old', async () => {
    // Written by a version where the list was the same for everyone.
    localStorage.setItem('sw_disabled_modules', '["purchasing","crew"]')
    api.get.mockResolvedValue({ data: { disabled: ['crew'] } })
    signIn(1, 'viewer')
    const store = useModulesStore()
    expect(await store.checkPath('/jobs')).toBe(true)
    expect(api.get).not.toHaveBeenCalled()
    expect(await store.checkPath('/receive')).toBe(true)
    expect(await store.checkPath('/crew')).toBe(false)
    expect(localStorage.getItem('sw_disabled_modules')).toBe(null)
  })

  it('asks before the first page of someone who is new on this device', async () => {
    api.get.mockResolvedValue({ data: { disabled: ['crew'] } })
    signIn(3, 'viewer')
    const store = useModulesStore()
    expect(await store.checkPath('/crew')).toBe(false)
    expect(await store.checkPath('/jobs')).toBe(true)
    expect(api.get).toHaveBeenCalledTimes(1)
  })

  it('has no page in the menu that stays when its module is off', () => {
    const layout = readFileSync('src/layouts/MainLayout.vue', 'utf8')
    for (const { paths } of MODULES) {
      for (const path of paths) {
        const at = layout.indexOf(`to: '${path}'`)
        expect(at, path).toBeGreaterThan(-1)
        const inGroup = at < layout.indexOf('const expandedGroups')
        expect(inGroup || layout.slice(at).match(/^[^\]]*\]\.filter\(item => modulesStore\.isPathOn/), path).toBeTruthy()
      }
    }
  })

  it('has a name and a hint for every module', () => {
    for (const { key } of MODULES) {
      expect(en.settings.modules[key]).toEqual({ name: expect.any(String), hint: expect.any(String) })
    }
  })
})

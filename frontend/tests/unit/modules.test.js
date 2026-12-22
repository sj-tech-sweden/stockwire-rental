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
import { isOnline, queueMutation } from '../../src/services/offline/orbitSync'
import { useModulesStore } from '../../src/stores/modules'
import { MODULES, moduleForPath } from '../../src/utils/modules'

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
  })

  it('hides a module that was turned off, also before the first answer from the server', async () => {
    api.put.mockResolvedValue({ data: { disabled: ['crew'] } })
    const store = useModulesStore()
    expect(store.isPathOn('/crew')).toBe(true)
    await store.setModule('crew', false)
    expect(api.put).toHaveBeenCalledWith('/api/v1/settings/modules/crew', { enabled: false })

    setActivePinia(createPinia())
    expect(useModulesStore().isPathOn('/crew/3')).toBe(false)
    expect(useModulesStore().isOn(null)).toBe(true)
  })

  it('puts the switch back when saving fails, and queues it offline', async () => {
    const store = useModulesStore()
    api.put.mockRejectedValue(new Error('no'))
    await expect(store.setModule('finance', false)).rejects.toThrow('no')
    expect(store.isOn('finance')).toBe(true)

    isOnline.mockReturnValue(false)
    await store.setModule('finance', false)
    expect(store.isOn('finance')).toBe(false)
    expect(queueMutation).toHaveBeenCalledWith({ method: 'put', url: '/api/v1/settings/modules/finance', data: { enabled: false } })
  })

  it('asks the server before turning away a link, since the stored list may be old', async () => {
    localStorage.setItem('sw_disabled_modules', '["purchasing","crew"]')
    api.get.mockResolvedValue({ data: { disabled: ['crew'] } })
    const store = useModulesStore()
    expect(await store.checkPath('/jobs')).toBe(true)
    expect(api.get).not.toHaveBeenCalled()
    expect(await store.checkPath('/receive')).toBe(true)
    expect(await store.checkPath('/crew')).toBe(false)
  })

  it('has a name and a hint for every module', () => {
    for (const { key } of MODULES) {
      expect(en.settings.modules[key]).toEqual({ name: expect.any(String), hint: expect.any(String) })
    }
  })
})

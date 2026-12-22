import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, expect, it, vi } from 'vitest'

const get = vi.fn()
vi.mock('../../src/boot/axios', () => ({ api: { get: (...args) => get(...args) } }))
const readSnapshot = vi.fn()
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => true,
  queueMutation: vi.fn(),
  cacheSnapshot: vi.fn(),
  readSnapshot: (...args) => readSnapshot(...args),
}))

import { useNotificationsStore } from '../../src/stores/notifications'

beforeEach(() => setActivePinia(createPinia()))

// The profile and settings pages show what these return.
it.each(['fetchPreferences', 'fetchTemplates', 'fetchMyPreferences'])('%s gives the rows to the page', async (fetch) => {
  get.mockResolvedValueOnce({ data: [{ id: 1 }] })
  expect(await useNotificationsStore()[fetch]()).toEqual([{ id: 1 }])
  get.mockRejectedValueOnce(new Error('offline'))
  readSnapshot.mockResolvedValueOnce({ preferences: [{ id: 2 }], templates: [{ id: 2 }], myPreferences: [{ id: 2 }] })
  expect(await useNotificationsStore()[fetch]()).toEqual([{ id: 2 }])
})

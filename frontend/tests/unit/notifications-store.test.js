import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, expect, it, vi } from 'vitest'

const get = vi.fn()
vi.mock('../../src/boot/axios', () => ({ api: { get: (...args) => get(...args) } }))
let online = true
const cacheSnapshot = vi.fn()
const readSnapshot = vi.fn()
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => online,
  queueMutation: vi.fn(),
  cacheSnapshot: (...args) => cacheSnapshot(...args),
  readSnapshot: (...args) => readSnapshot(...args),
}))

import { useNotificationsStore } from '../../src/stores/notifications'

beforeEach(() => {
  online = true
  setActivePinia(createPinia())
})

// The profile and settings pages show what these return.
it.each(['fetchPreferences', 'fetchTemplates', 'fetchMyPreferences'])('%s gives the rows to the page', async (fetch) => {
  get.mockResolvedValueOnce({ data: [{ id: 1 }] })
  expect(await useNotificationsStore()[fetch]()).toEqual([{ id: 1 }])
  get.mockRejectedValueOnce(new Error('offline'))
  readSnapshot.mockResolvedValueOnce({ preferences: [{ id: 2 }], templates: [{ id: 2 }], myPreferences: [{ id: 2 }] })
  expect(await useNotificationsStore()[fetch]()).toEqual([{ id: 2 }])
})

it('keeps an offline change in the list and in the snapshot', async () => {
  const store = useNotificationsStore()
  store.preferences = [{ id: 1, event_type: 'job.created', email_enabled: true, web_push_enabled: true }]
  store.myPreferences = [{ event_type: 'job.created', email_enabled: true, web_push_enabled: true, is_override: false }]
  online = false
  await store.updateMyPreference('job.created', { email_enabled: false, web_push_enabled: false })
  expect(store.myPreferences[0]).toMatchObject({ email_enabled: false, is_override: true })
  expect(cacheSnapshot.mock.lastCall[1].myPreferences[0].email_enabled).toBe(false)
  await store.updatePreference(1, { web_push_enabled: false })
  await store.resetMyPreference('job.created')
  expect(store.myPreferences[0]).toMatchObject({ email_enabled: true, web_push_enabled: false, is_override: false })
})

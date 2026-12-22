import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const api = vi.hoisted(() => ({
  get: vi.fn(),
  put: vi.fn(() => Promise.resolve({ data: { id: 1 } })),
  post: vi.fn(() => Promise.resolve({ data: {} })),
  delete: vi.fn(),
  defaults: { headers: { common: {} } },
}))
vi.mock('../../src/boot/axios', () => ({ api, publicApi: api }))

import { useAuthStore } from '../../src/stores/auth'

describe('auth store tells the server which session is ours', () => {
  let store
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('sw_refresh_token', 'first')
    setActivePinia(createPinia())
    store = useAuthStore()
    // boot/axios.js replaces the token in storage without going through the store.
    localStorage.setItem('sw_refresh_token', 'rotated')
  })

  const headers = { headers: { 'X-Refresh-Token': 'rotated' } }

  it('when changing a password', async () => {
    await store.updateMyProfile({ email: 'a@example.com', password: 'long-enough' })
    expect(api.put).toHaveBeenLastCalledWith('/api/v1/auth/me', expect.anything(), headers)
    await store.updateUser(1, { password: 'long-enough' })
    expect(api.put).toHaveBeenLastCalledWith('/api/v1/auth/users/1', expect.anything(), headers)
  })

  it('when logging out', () => {
    store.logout()
    expect(api.post).toHaveBeenCalledWith('/api/v1/auth/logout', null, headers)
    expect(localStorage.getItem('sw_refresh_token')).toBeNull()
  })
})

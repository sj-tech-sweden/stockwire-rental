import { reactive } from 'vue'
import { beforeEach, expect, it, vi } from 'vitest'

vi.mock('../../src/services/offline/orbitSync', () => ({ clearSnapshots: vi.fn(async () => {}) }))

import { clearSnapshots } from '../../src/services/offline/orbitSync'
import { watchSnapshotOwner } from '../../src/services/offline/snapshot-owner'

beforeEach(() => localStorage.clear())

it('drops the saved lists for another user or role, and keeps them for the same one', () => {
  const auth = reactive({ me: { id: 1, role: 'manager' } })
  watchSnapshotOwner(auth)
  expect(clearSnapshots).toHaveBeenCalledTimes(1)
  auth.me = null
  auth.me = { id: 1, role: 'manager' }
  expect(clearSnapshots).toHaveBeenCalledTimes(1)
  auth.me = { id: 2, role: 'warehouse' }
  auth.me = { id: 2, role: 'viewer' }
  expect(clearSnapshots).toHaveBeenCalledTimes(3)
})

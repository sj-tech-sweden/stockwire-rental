import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('../../src/boot/axios', () => {
  const api = { get: vi.fn(), put: vi.fn(), post: vi.fn(), delete: vi.fn(), defaults: { headers: { common: {} } } }
  return { api, publicApi: api }
})

import { useAuthStore } from '../../src/stores/auth'
import { columnsFor } from '../../src/utils/finance-access'

describe('roles', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it.each([
    ['admin', { canEdit: true, canScan: true, canSeeFinances: true }],
    ['manager', { canEdit: true, canScan: true, canSeeFinances: true }],
    ['warehouse', { canEdit: false, canScan: true, canSeeFinances: false }],
    ['viewer', { canEdit: false, canScan: false, canSeeFinances: false }],
  ])('%s', (role, expected) => {
    const store = useAuthStore()
    store.me = { id: 1, role }
    expect(store).toMatchObject(expected)
  })

  it('leaves out columns with amounts', () => {
    const columns = [{ name: 'name' }, { name: 'daily_rate' }, { name: 'actions' }]
    expect(columnsFor(columns, true)).toEqual(columns)
    expect(columnsFor(columns, false).map(column => column.name)).toEqual(['name', 'actions'])
  })
})

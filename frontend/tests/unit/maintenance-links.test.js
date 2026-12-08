import { describe, expect, it } from 'vitest'
import { maintenanceLocation, parseMaintenanceQuery } from '../../src/utils/maintenance-links'

describe('maintenance deep links', () => {
  it('round-trips create, edit and complete', () => {
    const create = maintenanceLocation('create', { mode: 'task', deviceId: 7 })
    expect(create.path).toBe('/maintenance')
    expect(parseMaintenanceQuery(create.query)).toEqual({ action: 'create', mode: 'task', deviceId: 7 })
    expect(parseMaintenanceQuery(maintenanceLocation('create', { deviceId: 7 }).query).mode).toBe('schedule')
    expect(parseMaintenanceQuery(maintenanceLocation('edit', { id: 3 }).query)).toEqual({ action: 'edit', id: 3 })
    expect(parseMaintenanceQuery(maintenanceLocation('complete', { id: 4 }).query)).toEqual({ action: 'complete', id: 4 })
  })

  it('ignores empty or invalid queries', () => {
    expect(parseMaintenanceQuery({})).toBeNull()
    expect(parseMaintenanceQuery({ edit: 'abc' })).toBeNull()
    expect(maintenanceLocation('edit', {}).query).toEqual({})
  })
})

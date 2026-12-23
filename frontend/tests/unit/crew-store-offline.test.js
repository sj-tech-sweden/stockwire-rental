import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const getMock = vi.fn()
const snapshots = new Map()
const online = { value: true }
const queueMutation = vi.fn().mockResolvedValue({})

vi.mock('../../src/boot/axios', () => ({
  api: {
    get: (...args) => getMock(...args),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn().mockResolvedValue({}),
  },
}))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(async (key, value) => { snapshots.set(key, JSON.parse(JSON.stringify(value))) }),
  readSnapshot: vi.fn(async key => snapshots.get(key) ?? null),
  isOnline: () => online.value,
  queueMutation: (...args) => queueMutation(...args),
}))
vi.mock('../../src/utils/runtime-config', () => ({ getApiBaseUrl: () => 'http://test' }))

import { useCrewStore } from '../../src/stores/crew'

const JOB = 7
const requirements = [
  { id: 1, job_id: JOB, crew_role_id: 3, crew_role_name: 'Rigger', quantity: 2, quantity_assigned: 1, skills: [] },
  { id: 2, job_id: JOB, custom_role_name: 'Runner', quantity: 1, quantity_assigned: 0, skills: [] },
]
const assignments = [
  { id: 10, job_crew_requirement_id: 1, crew_member_id: 5, status: 'assigned', crew_member_name: 'Ada' },
]

async function loadedStore() {
  const store = useCrewStore()
  getMock.mockImplementation(url => Promise.resolve({
    data: url.endsWith('crew-requirements') ? requirements : assignments,
  }))
  await store.fetchJobCrewRequirements(JOB)
  await store.fetchJobCrewAssignments(JOB)
  online.value = false
  getMock.mockRejectedValue(new Error('Network Error'))
  return store
}

describe('crew store offline job crew (#945)', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    snapshots.clear()
    online.value = true
    getMock.mockReset()
    queueMutation.mockClear()
  })

  it('serves cached job crew when the fetch fails, including after a reload', async () => {
    await loadedStore()
    setActivePinia(createPinia()) // simulate a reload: memory is gone, IndexedDB snapshot remains
    const fresh = useCrewStore()

    expect((await fresh.fetchJobCrewRequirements(JOB)).map(r => r.id)).toEqual([1, 2])
    expect((await fresh.fetchJobCrewAssignments(JOB)).map(a => a.id)).toEqual([10])
  })

  it('still throws when there is nothing cached', async () => {
    getMock.mockRejectedValue(new Error('Network Error'))
    await expect(useCrewStore().fetchJobCrewRequirements(99)).rejects.toThrow('Network Error')
  })

  it('removes an offline-deleted requirement and its assignments, and queues the delete', async () => {
    const store = await loadedStore()
    const revision = store.crewRevision

    await store.deleteJobCrewRequirement(JOB, 1)

    expect(queueMutation).toHaveBeenCalledWith(expect.objectContaining({ method: 'delete', url: `/api/v1/crew/jobs/${JOB}/crew-requirements/1` }))
    expect((await store.fetchJobCrewRequirements(JOB)).map(r => r.id)).toEqual([2])
    expect(await store.fetchJobCrewAssignments(JOB)).toEqual([])
    expect(store.crewRevision).toBe(revision + 1)
    expect(snapshots.get(`crew.job.${JOB}`).requirements.map(r => r.id)).toEqual([2])
  })

  it('reflects offline create and update of a requirement', async () => {
    const store = await loadedStore()
    store.roles = [{ id: 4, name: 'Sound' }]

    const created = await store.createJobCrewRequirement(JOB, { job_id: JOB, crew_role_id: 4, quantity: 3, skill_ids: [] })
    await store.updateJobCrewRequirement(JOB, 2, { quantity: 5 })

    const rows = await store.fetchJobCrewRequirements(JOB)
    expect(created.id).toBeLessThan(0)
    expect(rows.find(r => r.id === created.id)).toMatchObject({ crew_role_name: 'Sound', quantity: 3, quantity_assigned: 0, _offline_queued: true })
    expect(rows.find(r => r.id === 2).quantity).toBe(5)
  })

  it('reflects offline assign and unassign, keeping the assigned count in step', async () => {
    const store = await loadedStore()
    store.members = [{ id: 6, name: 'Grace' }]

    const assigned = await store.createCrewAssignment({ job_crew_requirement_id: 2, crew_member_id: 6 })
    await store.deleteCrewAssignment(10)

    const rows = await store.fetchJobCrewRequirements(JOB)
    expect(assigned).toMatchObject({ crew_member_name: 'Grace', crew_role_name: 'Runner', status: 'assigned' })
    expect((await store.fetchJobCrewAssignments(JOB)).map(a => a.id)).toEqual([assigned.id])
    expect(rows.find(r => r.id === 1).quantity_assigned).toBe(0)
    expect(rows.find(r => r.id === 2).quantity_assigned).toBe(1)
  })

  it('reflects an offline status update on an assignment', async () => {
    const store = await loadedStore()

    await store.updateCrewAssignment(10, { status: 'confirmed' })

    expect((await store.fetchJobCrewAssignments(JOB))[0]).toMatchObject({ id: 10, status: 'confirmed' })
  })
})

describe('offline-created crew rows in the UI (#945)', () => {
  it('hides actions on rows that only exist locally and keeps them out of the assign picker', async () => {
    const { readFileSync } = await import('node:fs')
    const { resolve } = await import('node:path')
    const page = readFileSync(resolve(process.cwd(), 'src/pages/JobDetailPage.vue'), 'utf8')
    const dialog = readFileSync(resolve(process.cwd(), 'src/components/CrewAssignmentDialog.vue'), 'utf8')

    expect(page).toContain('<q-icon v-if="row.id < 0" name="cloud_upload"')
    expect(page).toContain('<q-icon v-if="a.id < 0" name="cloud_upload"')
    expect(dialog).toContain('requirements.value = (reqs || []).filter(r => r.id > 0)')
  })
})

describe('crew store offline lists', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    snapshots.clear()
    getMock.mockReset()
    online.value = true
  })

  it('brings back each list that was loaded, after a reload without a connection', async () => {
    getMock.mockImplementation(url => Promise.resolve({ data: [{ id: 1, name: url }] }))
    const store = useCrewStore()
    await store.fetchRoles()
    await store.fetchMembers()
    // A search must not replace the whole list that is kept.
    getMock.mockResolvedValue({ data: [] })
    await store.fetchMembers({ search: 'zzz' })
    expect(store.members).toEqual([])

    setActivePinia(createPinia())
    getMock.mockRejectedValue(new Error('Network Error'))
    const fresh = useCrewStore()
    await fresh.fetchRoles()
    await fresh.fetchMembers()
    expect(fresh.roles).toEqual([{ id: 1, name: '/api/v1/crew/roles' }])
    expect(fresh.members).toEqual([{ id: 1, name: '/api/v1/crew/members' }])
    // Never loaded, so there is nothing to show in its place.
    await expect(fresh.fetchSkills()).rejects.toThrow('Network Error')
  })

  it('does not keep a filtered list when a change is saved offline', async () => {
    getMock.mockResolvedValue({ data: [{ id: 1 }, { id: 2 }] })
    const store = useCrewStore()
    await store.fetchMembers()
    getMock.mockResolvedValue({ data: [{ id: 1 }] })
    await store.fetchMembers({ active_only: true })
    online.value = false
    await store.updateMember(1, { notes: 'x' })
    online.value = true
    expect(snapshots.get('crew.members')).toEqual([{ id: 1 }, { id: 2 }])
  })
})

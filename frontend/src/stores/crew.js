import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../boot/axios'
import { isOnline, queueMutation, cacheSnapshot, readSnapshot } from '../services/offline/orbitSync'
import { withAutoSaveMeta } from '../services/autosave/meta'

export const useCrewStore = defineStore('crew', () => {
  const roles = ref([])
  const members = ref([])
  const loadingRoles = ref(false)
  const loadingMembers = ref(false)
  const skills = ref([])
  const certifications = ref([])
  // Bumped whenever job crew requirements change so views showing them
  // (e.g. the quote builder and the job's "crew requirements" panel) can
  // refresh without a full page reload.
  const crewRevision = ref(0)
  // Per-job crew requirements/assignments, cached so job pages keep showing
  // them offline and offline writes can be reflected optimistically (#945).
  // Shape: { [jobId]: { requirements: [] | null, assignments: [] | null } }
  const jobCrew = ref({})

  // Each list is kept in IndexedDB when it is loaded, on its own because the pages load them one
  // by one, and comes back when a live fetch fails (e.g. offline on reload).
  const collections = { roles, members, skills, certifications }
  const filteredLists = new Set()

  async function persistCollection(name) {
    await cacheSnapshot(`crew.${name}`, collections[name].value)
  }

  async function persistFetchAllSnapshot() {
    for (const name of Object.keys(collections)) {
      if (collections[name].value.length && !filteredLists.has(name)) await persistCollection(name)
    }
  }

  // A filtered list is neither kept nor replaced by the whole one.
  async function fetchCollection(name, params = {}) {
    const filtered = Object.keys(params).length > 0
    try {
      const { data } = await api.get(`/api/v1/crew/${name}`, { params })
      collections[name].value = data
      if (filtered) {
        filteredLists.add(name)
        return data
      }
      filteredLists.delete(name)
      // A browser that cannot store anything still gets its list.
      await persistCollection(name).catch(error => console.warn(`Failed to keep crew ${name}:`, error))
    } catch (error) {
      const cached = filtered ? null : await readSnapshot(`crew.${name}`)
      if (!Array.isArray(cached)) {
        console.error(`Failed to fetch crew ${name}:`, error)
        throw error
      }
      filteredLists.delete(name)
      collections[name].value = cached
    }
    return collections[name].value
  }

  async function fetchRoles() {
    loadingRoles.value = true
    try {
      await fetchCollection('roles')
    } finally {
      loadingRoles.value = false
    }
  }

  async function createRole(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/crew/roles', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/crew/roles', payload)
    roles.value = [data, ...roles.value.filter(r => r.id !== data.id)]
    return data
  }

  async function updateRole(id, payload, opts = {}) {
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/crew/roles/${id}`, data: payload, headers: config.headers })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/crew/roles/${id}`, payload, config)
    const idx = roles.value.findIndex(r => r.id === id)
    if (idx >= 0) roles.value[idx] = data
    return data
  }

  async function deleteRole(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/crew/roles/${id}` })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/crew/roles/${id}`)
    roles.value = roles.value.filter(r => r.id !== id)
  }

  async function fetchMembers(params = {}) {
    loadingMembers.value = true
    try {
      await fetchCollection('members', params)
    } finally {
      loadingMembers.value = false
    }
  }

  async function getMember(id) {
    const { data } = await api.get(`/api/v1/crew/members/${id}`)
    return data
  }

  async function createMember(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/crew/members', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/crew/members', payload)
    members.value = [data, ...members.value.filter(m => m.id !== data.id)]
    return data
  }

  async function updateMember(id, payload, opts = {}) {
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/crew/members/${id}`, data: payload, headers: config.headers })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/crew/members/${id}`, payload, config)
    const idx = members.value.findIndex(m => m.id === id)
    if (idx >= 0) members.value[idx] = data
    return data
  }

  async function deleteMember(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/crew/members/${id}` })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/crew/members/${id}`)
    members.value = members.value.filter(m => m.id !== id)
  }

  async function fetchSkills(params = {}) {
    return fetchCollection('skills', params)
  }

  async function createSkill(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/crew/skills', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/crew/skills', payload)
    skills.value = [data, ...skills.value.filter(s => s.id !== data.id)]
    return data
  }

  async function deleteSkill(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/crew/skills/${id}` })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/crew/skills/${id}`)
    skills.value = skills.value.filter(s => s.id !== id)
  }

  async function fetchCertifications(params = {}) {
    return fetchCollection('certifications', params)
  }

  async function createCertification(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/crew/certifications', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/crew/certifications', payload)
    certifications.value = [data, ...certifications.value.filter(c => c.id !== data.id)]
    return data
  }

  async function deleteCertification(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/crew/certifications/${id}` })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/crew/certifications/${id}`)
    certifications.value = certifications.value.filter(c => c.id !== id)
  }

  function jobCrewSnapshotKey(jobId) {
    return `crew.job.${jobId}`
  }

  function jobCrewEntry(jobId) {
    if (!jobCrew.value[jobId]) jobCrew.value[jobId] = { requirements: null, assignments: null }
    return jobCrew.value[jobId]
  }

  async function persistJobCrew(jobId) {
    await cacheSnapshot(jobCrewSnapshotKey(jobId), jobCrewEntry(jobId))
  }

  async function loadCachedJobCrew(jobId) {
    const entry = jobCrewEntry(jobId)
    if (entry.requirements || entry.assignments) return entry
    const cached = await readSnapshot(jobCrewSnapshotKey(jobId))
    if (cached && typeof cached === 'object') {
      entry.requirements = Array.isArray(cached.requirements) ? cached.requirements : null
      entry.assignments = Array.isArray(cached.assignments) ? cached.assignments : null
    }
    return entry
  }

  function findRequirementJobId(requirementId) {
    for (const [jobId, entry] of Object.entries(jobCrew.value)) {
      if ((entry.requirements || []).some(r => r.id === requirementId)) return Number(jobId)
    }
    return null
  }

  function findAssignmentJobId(assignmentId) {
    for (const [jobId, entry] of Object.entries(jobCrew.value)) {
      if ((entry.assignments || []).some(a => a.id === assignmentId)) return Number(jobId)
    }
    return null
  }

  function adjustAssignedCount(jobId, requirementId, delta) {
    const entry = jobCrewEntry(jobId)
    entry.requirements = (entry.requirements || []).map(r => (
      r.id === requirementId ? { ...r, quantity_assigned: Math.max(0, Number(r.quantity_assigned || 0) + delta) } : r
    ))
  }

  // Build a row shaped like JobCrewRequirementRead from a create/update payload.
  function optimisticRequirement(jobId, payload, base = {}) {
    const { skill_ids: skillIds, ...fields } = payload
    const row = { ...base, ...fields, job_id: jobId, _offline_queued: true }
    if (Array.isArray(skillIds)) {
      row.skills = skillIds.map(id => skills.value.find(skill => skill.id === id) || { id })
    }
    if ('crew_role_id' in fields) {
      row.crew_role_name = roles.value.find(role => role.id === fields.crew_role_id)?.name ?? null
    }
    return row
  }

  async function fetchJobCrewRequirements(jobId) {
    try {
      const { data } = await api.get(`/api/v1/crew/jobs/${jobId}/crew-requirements`)
      jobCrewEntry(jobId).requirements = data
      await persistJobCrew(jobId)
      return data
    } catch (error) {
      const cached = await loadCachedJobCrew(jobId)
      if (cached.requirements) return cached.requirements
      throw error
    }
  }

  async function createJobCrewRequirement(jobId, payload) {
    if (!isOnline()) {
      const tempId = -Date.now()
      await queueMutation({ method: 'post', url: `/api/v1/crew/jobs/${jobId}/crew-requirements`, data: payload, clientTempId: tempId })
      await loadCachedJobCrew(jobId)
      const entry = jobCrewEntry(jobId)
      const optimistic = optimisticRequirement(jobId, payload, {
        id: tempId,
        quantity: 1,
        quantity_assigned: 0,
        skills: [],
        rate_basis: 'hourly',
        created_at: new Date().toISOString(),
      })
      entry.requirements = [...(entry.requirements || []), optimistic]
      await persistJobCrew(jobId)
      crewRevision.value++
      return optimistic
    }
    const { data } = await api.post(`/api/v1/crew/jobs/${jobId}/crew-requirements`, payload)
    crewRevision.value++
    return data
  }

  async function updateJobCrewRequirement(jobId, reqId, payload, opts = {}) {
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/crew/jobs/${jobId}/crew-requirements/${reqId}`, data: payload, headers: config.headers })
      await loadCachedJobCrew(jobId)
      const entry = jobCrewEntry(jobId)
      let updated = null
      entry.requirements = (entry.requirements || []).map(r => {
        if (r.id !== reqId) return r
        updated = optimisticRequirement(jobId, payload, r)
        return updated
      })
      await persistJobCrew(jobId)
      crewRevision.value++
      return updated
    }
    const { data } = await api.put(`/api/v1/crew/jobs/${jobId}/crew-requirements/${reqId}`, payload, config)
    crewRevision.value++
    return data
  }

  async function deleteJobCrewRequirement(jobId, reqId) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/crew/jobs/${jobId}/crew-requirements/${reqId}` })
      await loadCachedJobCrew(jobId)
      const entry = jobCrewEntry(jobId)
      entry.requirements = (entry.requirements || []).filter(r => r.id !== reqId)
      entry.assignments = (entry.assignments || []).filter(a => a.job_crew_requirement_id !== reqId)
      await persistJobCrew(jobId)
      crewRevision.value++
      return
    }
    await api.delete(`/api/v1/crew/jobs/${jobId}/crew-requirements/${reqId}`)
    crewRevision.value++
  }

  async function bulkUpsertJobCrewRequirements(jobId, items) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/crew/jobs/${jobId}/crew-requirements/bulk`, data: { items } })
      await loadCachedJobCrew(jobId)
      const entry = jobCrewEntry(jobId)
      const existing = new Map((entry.requirements || []).map(r => [r.id, r]))
      const now = Date.now()
      entry.requirements = items.map(({ id, ...fields }, idx) => (
        id != null && existing.has(id)
          ? optimisticRequirement(jobId, fields, existing.get(id))
          : optimisticRequirement(jobId, fields, {
            id: -(now + idx),
            quantity: 1,
            quantity_assigned: 0,
            skills: [],
            rate_basis: 'hourly',
            created_at: new Date().toISOString(),
          })
      ))
      const keptIds = new Set(entry.requirements.map(r => r.id))
      entry.assignments = (entry.assignments || []).filter(a => keptIds.has(a.job_crew_requirement_id))
      await persistJobCrew(jobId)
      crewRevision.value++
      return entry.requirements
    }
    const { data } = await api.put(`/api/v1/crew/jobs/${jobId}/crew-requirements/bulk`, { items })
    crewRevision.value++
    return data
  }

  async function fetchJobCrewAssignments(jobId) {
    try {
      const { data } = await api.get(`/api/v1/crew/jobs/${jobId}/crew-assignments`)
      jobCrewEntry(jobId).assignments = data
      await persistJobCrew(jobId)
      return data
    } catch (error) {
      const cached = await loadCachedJobCrew(jobId)
      if (cached.assignments) return cached.assignments
      throw error
    }
  }

  async function createCrewAssignment(payload) {
    if (!isOnline()) {
      const tempId = -Date.now()
      await queueMutation({ method: 'post', url: '/api/v1/crew/assignments', data: payload, clientTempId: tempId })
      const jobId = findRequirementJobId(payload.job_crew_requirement_id)
      if (jobId == null) return
      const entry = jobCrewEntry(jobId)
      const requirement = (entry.requirements || []).find(r => r.id === payload.job_crew_requirement_id)
      const optimistic = {
        id: tempId,
        status: 'assigned',
        hourly_rate_override: null,
        notes: null,
        ...payload,
        created_at: new Date().toISOString(),
        crew_member_name: members.value.find(m => m.id === payload.crew_member_id)?.name ?? null,
        crew_role_name: requirement?.crew_role_name || requirement?.custom_role_name || null,
        _offline_queued: true,
      }
      entry.assignments = [...(entry.assignments || []), optimistic]
      adjustAssignedCount(jobId, payload.job_crew_requirement_id, 1)
      await persistJobCrew(jobId)
      crewRevision.value++
      return optimistic
    }
    const { data } = await api.post('/api/v1/crew/assignments', payload)
    return data
  }

  async function updateCrewAssignment(id, payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/crew/assignments/${id}`, data: payload })
      const jobId = findAssignmentJobId(id)
      if (jobId == null) return
      const entry = jobCrewEntry(jobId)
      let updated = null
      entry.assignments = entry.assignments.map(a => {
        if (a.id !== id) return a
        updated = { ...a, ...payload, _offline_queued: true }
        return updated
      })
      await persistJobCrew(jobId)
      crewRevision.value++
      return updated
    }
    const { data } = await api.put(`/api/v1/crew/assignments/${id}`, payload)
    return data
  }

  async function deleteCrewAssignment(id) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/crew/assignments/${id}` })
      const jobId = findAssignmentJobId(id)
      if (jobId == null) return
      const entry = jobCrewEntry(jobId)
      const removed = entry.assignments.find(a => a.id === id)
      entry.assignments = entry.assignments.filter(a => a.id !== id)
      if (removed) adjustAssignedCount(jobId, removed.job_crew_requirement_id, -1)
      await persistJobCrew(jobId)
      crewRevision.value++
      return
    }
    await api.delete(`/api/v1/crew/assignments/${id}`)
  }

  async function fetchCrewSuggestions(jobId, requirementId = null) {
    const params = {}
    if (requirementId) params.requirement_id = requirementId
    const { data } = await api.get(`/api/v1/crew/jobs/${jobId}/crew-suggestions`, { params })
    return data
  }

  // ── Self-Service ────────────────────────────────────────────────────────

  async function fetchMySkills() {
    const { data } = await api.get('/api/v1/crew/users/me/skills')
    return data
  }

  async function addMySkill(skillId) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/crew/users/me/skills', data: { skill_id: skillId } })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/crew/users/me/skills', { skill_id: skillId })
    return data
  }

  async function removeMySkill(skillId) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/crew/users/me/skills/${skillId}` })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.delete(`/api/v1/crew/users/me/skills/${skillId}`)
    return data
  }

  async function fetchMyCertifications() {
    const { data } = await api.get('/api/v1/crew/users/me/certifications')
    return data
  }

  async function addMyCertification(payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'post', url: '/api/v1/crew/users/me/certifications', data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.post('/api/v1/crew/users/me/certifications', payload)
    return data
  }

  async function updateMyCertification(certId, payload) {
    if (!isOnline()) {
      await queueMutation({ method: 'patch', url: `/api/v1/crew/users/me/certifications/${certId}`, data: payload })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.patch(`/api/v1/crew/users/me/certifications/${certId}`, payload)
    return data
  }

  async function removeMyCertification(certId) {
    if (!isOnline()) {
      await queueMutation({ method: 'delete', url: `/api/v1/crew/users/me/certifications/${certId}` })
      await persistFetchAllSnapshot()
      return
    }
    await api.delete(`/api/v1/crew/users/me/certifications/${certId}`)
  }

  // ── Compliance ──────────────────────────────────────────────────────────

  async function fetchJobCompliance(jobId) {
    const { data } = await api.get(`/api/v1/crew/jobs/${jobId}/compliance`)
    return data
  }

  // ── Required Certifications ─────────────────────────────────────────────

  async function fetchEquipmentRequiredCerts(productId) {
    const { data } = await api.get(`/api/v1/crew/equipment/${productId}/required-certifications`)
    return data
  }

  async function setEquipmentRequiredCerts(productId, certIds) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/crew/equipment/${productId}/required-certifications`, data: { cert_ids: certIds } })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/crew/equipment/${productId}/required-certifications`, { cert_ids: certIds })
    return data
  }

  async function fetchRoleRequiredCerts(roleId) {
    const { data } = await api.get(`/api/v1/crew/roles/${roleId}/required-certifications`)
    return data
  }

  async function setRoleRequiredCerts(roleId, certIds) {
    if (!isOnline()) {
      await queueMutation({ method: 'put', url: `/api/v1/crew/roles/${roleId}/required-certifications`, data: { cert_ids: certIds } })
      await persistFetchAllSnapshot()
      return
    }
    const { data } = await api.put(`/api/v1/crew/roles/${roleId}/required-certifications`, { cert_ids: certIds })
    return data
  }

  return {
    roles,
    members,
    skills,
    certifications,
    loadingRoles,
    loadingMembers,
    fetchRoles,
    createRole,
    updateRole,
    deleteRole,
    fetchMembers,
    getMember,
    createMember,
    updateMember,
    deleteMember,
    fetchSkills,
    createSkill,
    deleteSkill,
    fetchCertifications,
    createCertification,
    deleteCertification,
    fetchJobCrewRequirements,
    createJobCrewRequirement,
    updateJobCrewRequirement,
    deleteJobCrewRequirement,
    bulkUpsertJobCrewRequirements,
    crewRevision,
    jobCrew,
    persistFetchAllSnapshot,
    fetchJobCrewAssignments,
    createCrewAssignment,
    updateCrewAssignment,
    deleteCrewAssignment,
    fetchCrewSuggestions,
    fetchMySkills,
    addMySkill,
    removeMySkill,
    fetchMyCertifications,
    addMyCertification,
    updateMyCertification,
    removeMyCertification,
    fetchJobCompliance,
    fetchEquipmentRequiredCerts,
    setEquipmentRequiredCerts,
    fetchRoleRequiredCerts,
    setRoleRequiredCerts,
  }
})

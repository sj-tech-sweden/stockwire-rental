import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot } from '../services/offline/orbitSync'
import { withAutoSaveMeta } from '../services/autosave/meta'
import { fetchAllPages } from '../utils/fetch-all-pages'

export const useProjectsStore = defineStore('projects', () => {
  const projects = ref([])
  const loading = ref(false)

  async function fetchAll() {
    loading.value = true
    try {
      projects.value = await fetchAllPages('/api/v1/projects')
      await cacheSnapshot('projects.fetchAll', projects.value)
    } catch (error) {
      if (!isOnline()) {
        const cached = await readSnapshot('projects.fetchAll')
        if (Array.isArray(cached)) {
          projects.value = cached
          return
        }
      }
      throw error
    } finally {
      loading.value = false
    }
  }

  async function createProject(payload, opts = {}) {
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), ...payload, _offline_queued: true }
      projects.value = [...projects.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/projects', data: payload, headers: config.headers, clientTempId: optimistic.id })
      await cacheSnapshot('projects.fetchAll', projects.value)
      return optimistic
    }
    try {
      const { data } = await api.post('/api/v1/projects', payload, config)
      projects.value = [...projects.value, data]
      await cacheSnapshot('projects.fetchAll', projects.value)
      return data
    } catch (error) {
      console.error('Failed to create project:', error)
      throw error
    }
  }

  async function updateProject(id, payload, opts = {}) {
    const config = withAutoSaveMeta(opts)
    if (!isOnline()) {
      projects.value = projects.value.map(p => p.id === id ? { ...p, ...payload, _offline_queued: true } : p)
      await queueMutation({ method: 'put', url: `/api/v1/projects/${id}`, data: payload, headers: config.headers })
      await cacheSnapshot('projects.fetchAll', projects.value)
      return projects.value.find(p => p.id === id) || { id, ...payload, _offline_queued: true }
    }
    try {
      const { data } = await api.put(`/api/v1/projects/${id}`, payload, config)
      projects.value = projects.value.map(p => p.id === id ? data : p)
      await cacheSnapshot('projects.fetchAll', projects.value)
      return data
    } catch (error) {
      console.error('Failed to update project:', error)
      throw error
    }
  }

  async function deleteProject(id) {
    if (!isOnline()) {
      projects.value = projects.value.filter(p => p.id !== id)
      await queueMutation({ method: 'delete', url: `/api/v1/projects/${id}` })
      await cacheSnapshot('projects.fetchAll', projects.value)
      return
    }
    try {
      await api.delete(`/api/v1/projects/${id}`)
      projects.value = projects.value.filter(p => p.id !== id)
      await cacheSnapshot('projects.fetchAll', projects.value)
    } catch (error) {
      console.error('Failed to delete project:', error)
      throw error
    }
  }

  async function syncProjectToProductionPlanner(projectId) {
    loading.value = true
    try {
      const { data } = await api.post(`/api/v1/projects/${projectId}/sync-productionplanner`)
      const project = projects.value.find(p => p.id === projectId)
      if (project && data.success && data.productionplanner_project_id) {
        project.productionplanner_project_id = data.productionplanner_project_id
        await cacheSnapshot('projects.fetchAll', projects.value)
      }
      return data
    } catch (error) {
      console.error('Failed to sync project to ProductionPlanner:', error)
      throw error
    } finally {
      loading.value = false
    }
  }

  async function getProjectProductionPlannerInfo(projectId) {
    try {
      const { data } = await api.get(`/api/v1/projects/${projectId}/productionplanner`)
      return data
    } catch (error) {
      console.error('Failed to get ProductionPlanner info:', error)
      throw error
    }
  }

  function getProductionPlannerUrl(productionPlannerProjectId) {
    return `https://app.productionplanner.io/projects/${productionPlannerProjectId}`
  }

  return { projects, loading, fetchAll, createProject, updateProject, deleteProject, syncProjectToProductionPlanner, getProjectProductionPlannerInfo, getProductionPlannerUrl }
})

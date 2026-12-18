import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, readSnapshot } from '../services/offline/orbitSync'

// Warehouse reports (utilisation, payback, idle stock, shrinkage, maintenance) and
// the dashboard widgets' summary. Read-only: nothing here queues writes. The last
// answer for each report and period is kept so the page still shows it offline.
const BASE = '/api/v1/reports/warehouse'
export const WAREHOUSE_REPORTS = ['utilisation', 'payback', 'idle', 'shrinkage', 'maintenance']

function snapshotKey(report, params) {
  return `warehouseReports.${report}.${JSON.stringify(params || {})}`
}

export const useWarehouseReportsStore = defineStore('warehouseReports', () => {
  const reports = ref({})
  const params = ref({})
  const summary = ref(null)
  const loading = ref(false)
  // Whether a report shown now came from the offline snapshot.
  const stale = ref(false)

  async function load(url, key, query) {
    try {
      const { data } = await api.get(url, { params: query })
      await cacheSnapshot(key, data)
      return { data, stale: false }
    } catch (error) {
      const cached = await readSnapshot(key)
      if (cached && (!isOnline() || !error?.response)) return { data: cached, stale: true }
      throw error
    }
  }

  async function fetchReport(report, query = {}) {
    loading.value = true
    try {
      const { data, stale: fromCache } = await load(`${BASE}/${report}`, snapshotKey(report, query), query)
      reports.value = { ...reports.value, [report]: data }
      params.value = { ...params.value, [report]: query }
      stale.value = fromCache
      return data
    } finally {
      loading.value = false
    }
  }

  async function fetchSummary(query = {}) {
    const { data } = await load(`${BASE}/summary`, snapshotKey('summary', query), query)
    summary.value = data
    return data
  }

  // Called on stock and job events: reload what has been opened on this client.
  async function refreshLoaded() {
    const tasks = Object.keys(reports.value).map(report => fetchReport(report, params.value[report] || {}))
    if (summary.value) tasks.push(fetchSummary())
    await Promise.allSettled(tasks)
  }

  return { reports, params, summary, loading, stale, fetchReport, fetchSummary, refreshLoaded }
})

import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const h = vi.hoisted(() => ({
  get: vi.fn(),
  online: { value: true },
  snapshots: new Map(),
}))

vi.mock('../../src/boot/axios', () => ({ api: { get: h.get } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: () => h.online.value,
  cacheSnapshot: vi.fn(async (key, value) => { h.snapshots.set(key, value) }),
  readSnapshot: vi.fn(async key => h.snapshots.get(key) ?? null),
}))

import { useWarehouseReportsStore } from '../../src/stores/warehouseReports'
import { defaultPeriod, formatPercent } from '../../src/utils/warehouse-reports'
import { DEFAULT_LAYOUT, REPORT_WIDGET_IDS, WIDGET_IDS } from '../../src/utils/warehouse-dashboard'

describe('warehouse reports (#1010)', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    h.get.mockReset()
    h.snapshots.clear()
    h.online.value = true
  })

  it('formats ratios as percentages', () => {
    expect(formatPercent(0.1234)).toBe('12.3 %')
    expect(formatPercent(null)).toBe('–')
  })

  it('defaults to the last 365 days', () => {
    expect(defaultPeriod(new Date(2026, 11, 31))).toEqual({ date_from: '2026-01-01', date_to: '2026-12-31' })
  })

  it('keeps the last answer and shows it offline', async () => {
    const store = useWarehouseReportsStore()
    h.get.mockResolvedValueOnce({ data: { utilisation: 0.5, products: [] } })
    await store.fetchReport('utilisation', { date_from: '2026-01-01' })
    expect(store.reports.utilisation.utilisation).toBe(0.5)
    expect(store.stale.utilisation).toBe(false)

    h.online.value = false
    h.get.mockRejectedValueOnce(new Error('Network Error'))
    store.reports = {}
    await store.fetchReport('utilisation', { date_from: '2026-01-01' })
    expect(store.reports.utilisation.utilisation).toBe(0.5)
    expect(store.stale.utilisation).toBe(true)
  })

  it('keeps the answer for the period asked for last', async () => {
    const store = useWarehouseReportsStore()
    let answerOld
    h.get.mockImplementationOnce(() => new Promise((resolve) => { answerOld = resolve }))
    h.get.mockResolvedValueOnce({ data: { date_from: '2024-01-01' } })
    const old = store.fetchReport('utilisation', { date_from: '2025-01-01' })
    await store.fetchReport('utilisation', { date_from: '2024-01-01' })
    answerOld({ data: { date_from: '2025-01-01' } })
    await old
    expect(store.reports.utilisation.date_from).toBe('2024-01-01')
    expect(store.params.utilisation).toEqual({ date_from: '2024-01-01' })
    expect(store.loading.utilisation).toBe(false)
  })

  it('reloads only the reports opened on this client', async () => {
    const store = useWarehouseReportsStore()
    h.get.mockResolvedValue({ data: {} })
    await store.refreshLoaded()
    expect(h.get).not.toHaveBeenCalled()
    await store.fetchReport('idle', { months: 3 })
    h.get.mockClear()
    await store.refreshLoaded()
    expect(h.get).toHaveBeenCalledWith('/api/v1/reports/warehouse/idle', { params: { months: 3 } })
  })

  it('adds the report widgets to the dashboard, hidden', () => {
    for (const id of REPORT_WIDGET_IDS) {
      expect(WIDGET_IDS).toContain(id)
      expect(DEFAULT_LAYOUT.find(item => item.id === id).visible).toBe(false)
    }
  })
})

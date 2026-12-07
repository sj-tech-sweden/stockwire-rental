import { describe, expect, it } from 'vitest'

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'
import {
  DEFAULT_LAYOUT,
  layoutFromPreset,
  presetFromLayout,
  PRESET_WIDGET_IDS,
  moveLayoutItem,
  progressRatio,
  toYmd,
  visibleLayout,
  WIDGET_IDS,
} from '../../src/utils/warehouse-dashboard'

function keyPaths(value, prefix = '') {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return [prefix]
  return Object.entries(value).flatMap(([key, child]) => keyPaths(child, prefix ? `${prefix}.${key}` : key))
}

describe('warehouse dashboard utilities', () => {
  it('default layout covers every widget exactly once', () => {
    expect(DEFAULT_LAYOUT.map(item => item.id).sort()).toEqual([...WIDGET_IDS].sort())
  })

  it('moveLayoutItem swaps neighbours and ignores out-of-range moves', () => {
    const layout = [
      { id: 'a', visible: true, span: 'compact' },
      { id: 'b', visible: true, span: 'compact' },
    ]
    expect(moveLayoutItem(layout, 0, 1).map(item => item.id)).toEqual(['b', 'a'])
    expect(moveLayoutItem(layout, 0, -1)).toBe(layout)
    expect(moveLayoutItem(layout, 1, 1)).toBe(layout)
  })

  it('visibleLayout drops hidden widgets and keeps order', () => {
    const layout = [
      { id: 'a', visible: false, span: 'compact' },
      { id: 'b', visible: true, span: 'wide' },
      { id: 'c', visible: true, span: 'full' },
    ]
    expect(visibleLayout(layout).map(item => item.id)).toEqual(['b', 'c'])
  })

  it('progressRatio is bounded and safe for empty totals', () => {
    expect(progressRatio(1, 4)).toBe(0.25)
    expect(progressRatio(9, 4)).toBe(1)
    expect(progressRatio(0, 0)).toBe(0)
  })

  it('toYmd uses the local calendar date', () => {
    expect(toYmd(new Date(2026, 11, 7))).toBe('2026-12-07')
  })
})

describe('presets and dashboard layouts', () => {
  it('applying a preset shows its widgets in its order and hides the rest', () => {
    const layout = layoutFromPreset(
      [{ id: 'shortages', visible: true, span: 'wide' }, { id: 'packing_today', visible: true, span: 'full' }],
      PRESET_WIDGET_IDS,
    )
    expect(layout.slice(0, 2)).toEqual([
      { id: 'shortages', visible: true, span: 'wide' },
      { id: 'packing_today', visible: true, span: 'full' },
    ])
    expect(layout.slice(2).every(item => item.visible === false)).toBe(true)
    expect(layout.map(item => item.id).sort()).toEqual([...PRESET_WIDGET_IDS].sort())
  })

  it('saving a layout as a preset keeps only the visible widgets', () => {
    const preset = presetFromLayout([
      { id: 'a', visible: true, span: 'compact' },
      { id: 'b', visible: false, span: 'full' },
    ])
    expect(preset).toEqual([{ id: 'a', visible: true, span: 'compact' }])
  })
})

describe('warehouse i18n parity', () => {
  it('en and sv expose the same warehouse keys', () => {
    expect(keyPaths(sv.warehouse).sort()).toEqual(keyPaths(en.warehouse).sort())
  })

  it('en and sv expose the same warehouse help article', () => {
    expect(keyPaths(sv.help.articles.warehouseDashboard).sort())
      .toEqual(keyPaths(en.help.articles.warehouseDashboard).sort())
    expect(en.help.articles.warehouseDashboard.group).toBe(sv.help.articles.warehouseDashboard.group)
  })

  it('every widget title used by the layout dialog exists in both locales', () => {
    for (const id of WIDGET_IDS) {
      const key = id.replace(/_([a-z])/g, (_, letter) => letter.toUpperCase())
      expect(en.warehouse.widgets[key].title).toBeTruthy()
      expect(sv.warehouse.widgets[key].title).toBeTruthy()
    }
  })
})

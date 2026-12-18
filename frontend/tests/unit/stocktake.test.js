import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it, vi } from 'vitest'

vi.mock('../../src/boot/axios', () => ({ api: {} }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(),
  isOnline: () => true,
  queueMutation: vi.fn(),
  readSnapshot: vi.fn(),
}))

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'
import { SCAN_MESSAGE_KEYS } from '../../src/utils/scan-messages'
import { applyLocalCount, matchCode } from '../../src/stores/stocktake'

function keyPaths(value, prefix = '') {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return [prefix]
  return Object.entries(value).flatMap(([key, child]) => keyPaths(child, prefix ? `${prefix}.${key}` : key))
}

function lookup(messages, path) {
  return path.split('.').reduce((node, key) => (node == null ? undefined : node[key]), messages)
}

const read = file => readFileSync(resolve(__dirname, '../..', file), 'utf8')

const view = {
  id: 1,
  zones: [{ id: 10, name: 'Shelf A', code: 'A-1', barcode: null, qr_code: 'QR-A' }],
  expected_devices: [
    { device_id: 5, asset_tag: 'MIC-1', label: 'MIC-1', codes: ['SER-1'], product_id: 2, product_name: 'Mic', zone_id: 10 },
    { device_id: 6, asset_tag: 'MIC-2', label: 'MIC-2', codes: ['DUP'], product_id: 2, product_name: 'Mic', zone_id: 10 },
    { device_id: 7, asset_tag: 'MIC-3', label: 'MIC-3', codes: ['DUP'], product_id: 2, product_name: 'Mic', zone_id: 10 },
  ],
  counted_devices: [],
  expected_stock: [{ product_id: 3, zone_id: 10, on_hand: 12 }],
  bulk_products: [{ product_id: 3, product_name: 'Tape', sku: 'TAPE', barcode: '735' }],
  lines: [],
}

describe('stocktake offline matching', () => {
  it('matches devices, bulk products and zones from the cached view', () => {
    expect(matchCode(view, ' MIC-1 ')).toMatchObject({ kind: 'device', device: { device_id: 5 } })
    expect(matchCode(view, 'SER-1')).toMatchObject({ kind: 'device', device: { device_id: 5 } })
    expect(matchCode(view, 'DUP')).toEqual({ kind: 'ambiguous' })
    expect(matchCode(view, '735')).toMatchObject({ kind: 'bulk', product: { product_id: 3 } })
    expect(matchCode(view, 'TAPE')).toMatchObject({ kind: 'bulk' })
    expect(matchCode(view, 'QR-A')).toMatchObject({ kind: 'zone', zone: { id: 10 } })
    expect(matchCode(view, 'nope')).toBeNull()
  })

  it('ticks off counts locally the way the server will', () => {
    let next = applyLocalCount(view, { kind: 'device', device: view.expected_devices[0], zoneId: 10 })
    expect(next.lines).toHaveLength(1)
    expect(next.lines[0]).toMatchObject({ kind: 'device', device_id: 5, zone_id: 10, _queued: true })
    // Counting the same device again updates its line.
    next = applyLocalCount(next, { kind: 'device', device: view.expected_devices[0], zoneId: 10 })
    expect(next.lines).toHaveLength(1)
    next = applyLocalCount(next, { kind: 'bulk', productId: 3, zoneId: 10, counted: 9 })
    expect(next.lines[1]).toMatchObject({ kind: 'bulk', counted_quantity: 9, expected_quantity: 12, product_name: 'Tape' })
    next = applyLocalCount(next, { kind: 'bulk', productId: 3, zoneId: 10, counted: 10 })
    expect(next.lines.filter(line => line.kind === 'bulk')).toHaveLength(1)
    next = applyLocalCount(next, { kind: 'uncount', deviceId: 5 })
    expect(next.lines.some(line => line.device_id === 5)).toBe(false)
  })
})

describe('stocktake i18n and wiring', () => {
  it('has the same keys in English and Swedish', () => {
    expect(keyPaths(sv.stocktake).sort()).toEqual(keyPaths(en.stocktake).sort())
    expect(keyPaths(sv.help.articles.stocktake).sort()).toEqual(keyPaths(en.help.articles.stocktake).sort())
    expect(sv.app.nav.stocktake).toBeTruthy()
  })

  it('maps every stocktake message code to a key in both languages', () => {
    const codes = Object.entries(SCAN_MESSAGE_KEYS).filter(([, key]) => key.startsWith('stocktake.'))
    expect(codes.length).toBeGreaterThan(8)
    for (const [, key] of codes) {
      expect(lookup(en, key), key).toBeTypeOf('string')
      expect(lookup(sv, key), key).toBeTypeOf('string')
    }
  })

  it('routes, links and refreshes on realtime events', () => {
    expect(read('src/router/index.js')).toMatch(/path: 'stocktake\/:id', component: \(\) => import\('..\/pages\/StocktakeCountPage.vue'\)/)
    expect(read('src/layouts/MainLayout.vue')).toMatch(/labelKey: 'app.nav.stocktake', to: '\/stocktake'/)
    expect(read('src/boot/realtime-sync.js')).toMatch(/topic\.startsWith\('stocktakes\.'\)/)
  })

  it('queues counts when offline', () => {
    const store = read('src/stores/stocktake.js')
    for (const fn of ['countDevice', 'uncountDevice', 'countQuantity', 'scanCode']) {
      expect(store).toMatch(new RegExp(`async function ${fn}\\([\\s\\S]{0,400}if \\(!isOnline\\(\\)\\)`))
    }
  })
})

describe('stocktake offline replay', () => {
  it('sets aside a stocktake scan of a counted product that came back without a quantity', async () => {
    const { throwIfBulkQuantityMissing } = await import('../../src/boot/orbit-sync')
    const mutation = { method: 'post', url: '/api/v1/stocktakes/4/scan' }
    expect(() => throwIfBulkQuantityMissing(mutation, { data: { kind: 'bulk_quantity_required', product_name: 'Tape' } }))
      .toThrow(/quantity/)
    expect(() => throwIfBulkQuantityMissing(mutation, { data: { kind: 'device' } })).not.toThrow()
  })
})

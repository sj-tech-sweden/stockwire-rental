import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/components/WarehouseMap.vue', () => ({ default: { name: 'WarehouseMap', render: () => h('div', { 'data-test': 'map-2d' }) } }))

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; localStorage.clear() })
beforeEach(() => localStorage.clear())

async function flush() {
  for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() }
}
async function mount() {
  const { default: Switch } = await import('../../src/components/WarehouseMapSwitch.vue')
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(Switch, { zones: [], devices: [], products: [] }) })
  app.use(QuasarClient.Quasar, { plugins: {} })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return el
}

describe('WarehouseMapSwitch', () => {
  it('shows the 2D map by default', async () => {
    const el = await mount()
    expect(el.querySelector('[data-test="map-2d"]')).not.toBeNull()
    expect(el.querySelector('[data-test="warehouse-3d-canvas"]')).toBeNull()
  })

  it('goes back to 2D with a notice where WebGL is missing, and remembers the choice', async () => {
    // jsdom has no WebGL, like an old browser.
    localStorage.setItem('warehouseViewMode', '3d')
    const el = await mount()
    expect(el.querySelector('[data-test="map-2d"]')).not.toBeNull()
    expect(el.querySelector('[data-test="view-fallback"]')).not.toBeNull()
    expect(localStorage.getItem('warehouseViewMode')).toBe('3d')
  })

  it('has the same keys in English and Swedish', () => {
    expect(Object.keys(sv.inventory.warehouse3d).sort()).toEqual(Object.keys(en.inventory.warehouse3d).sort())
  })
})

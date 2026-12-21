import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({ cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), isOnline: () => true, queueMutation: vi.fn() }))

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; localStorage.clear() })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

async function mountEditor(device, role = 'admin') {
  localStorage.setItem('sw_user', JSON.stringify({ id: 1, role }))
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const store = useInventoryStore()
  const update = vi.fn(async () => ({}))
  store.updateDevice = update
  const { default: Editor } = await import('../../src/components/DevicePositionEditor.vue')
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(Editor, { device }) })
  app.use(pinia)
  app.use(QuasarClient.Quasar, { plugins: { Notify: QuasarClient.Notify } })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return { el, update }
}

describe('DevicePositionEditor', () => {
  it('nudges a centred device and saves the offset', async () => {
    const { el, update } = await mountEditor({ id: 7, asset_tag: 'CASE-1', location_zone_id: 1 })
    expect(el.textContent).toContain('In the middle of the location')
    el.querySelector('[data-test="nudge-right"]').click()
    await flush()
    expect(update).toHaveBeenCalledWith(7, { map_x: 10, map_y: 0 })
  })

  it('centres a placed device by clearing both offsets', async () => {
    const { el, update } = await mountEditor({ id: 7, asset_tag: 'CASE-1', location_zone_id: 1, map_x: 40, map_y: -20 })
    el.querySelector('[data-test="centre"]').click()
    await flush()
    expect(update).toHaveBeenCalledWith(7, { map_x: null, map_y: null })
  })

  it('leaves a device in a case to its case and a viewer without controls', async () => {
    const packed = await mountEditor({ id: 8, asset_tag: 'X', location_zone_id: 1, case_device_id: 7 })
    expect(packed.el.querySelector('[data-test="position-in-case"]')).not.toBeNull()
    expect(packed.el.querySelector('[data-test="position-x"]')).toBeNull()
    app.unmount()
    document.body.innerHTML = ''
    const viewer = await mountEditor({ id: 7, asset_tag: 'C', location_zone_id: 1 }, 'viewer')
    viewer.el.querySelector('[data-test="nudge-left"]').click()
    await flush()
    expect(viewer.update).not.toHaveBeenCalled()
  })
})

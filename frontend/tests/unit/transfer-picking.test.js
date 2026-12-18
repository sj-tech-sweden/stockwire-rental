import { createApp, h, nextTick, reactive } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'
import { deviceForCode, matchesQuery, packableDevices, siteOfDevice } from '../../src/utils/transfers'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
const get = vi.fn()
const post = vi.fn()
vi.mock('../../src/boot/axios', () => ({ api: { get: (...a) => get(...a), post: (...a) => post(...a), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  cacheSnapshot: vi.fn(),
  readSnapshot: vi.fn(async () => null),
  isOnline: () => true,
  queueMutation: vi.fn(),
}))

const quasarComponents = Object.fromEntries(
  Object.entries(QuasarClient).filter(([name, value]) => /^Q[A-Z]/.test(name) && value?.name),
)
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }

const ZONES = [
  { id: 100, code: 'A1', name: 'Shelf A', effective_site_id: 1 },
  { id: 200, code: 'B1', name: 'Shelf B', effective_site_id: 2 },
  { id: 300, code: 'N1', name: 'No site', effective_site_id: null },
]
const DEVICES = [
  { id: 1, product_id: 11, asset_tag: 'MX-1', serial_number: 'SN-1', status: 'available', location_zone_id: 100 },
  { id: 2, product_id: 11, asset_tag: 'MX-2', status: 'in_use', location_zone_id: 100 },
  { id: 3, product_id: 11, asset_tag: 'MX-3', status: 'available', location_zone_id: 200 },
  { id: 4, product_id: 11, asset_tag: 'MX-4', status: 'available', location_zone_id: 100, current_job_id: 9 },
  { id: 5, product_id: 11, asset_tag: 'MX-5', status: 'reserved', location_zone_id: 300 },
  { id: 6, product_id: 11, asset_tag: 'MX-6', status: 'available', location_zone_id: null },
]
const PRODUCTS = [
  { id: 10, sku: 'C-1', name: 'Cable', tracking_mode: 'bulk', on_hand_quantity: 8 },
  { id: 11, sku: 'M-1', name: 'Mixer', tracking_mode: 'serialized', barcode: '123' },
  { id: 12, sku: 'R-1', name: 'Rented desk', product_type: 'rental' },
]

describe('transfer picking helpers', () => {
  it('lists the devices that can be packed at a site', () => {
    // MX-1 only: in_use, on a job, at another site and without a location are out; a zone with no site is the default site's.
    expect(packableDevices(DEVICES, ZONES, 1, 1).map(d => d.asset_tag)).toEqual(['MX-1', 'MX-5'])
    expect(packableDevices(DEVICES, ZONES, 2, 1).map(d => d.asset_tag)).toEqual(['MX-3'])
  })

  it('finds the site of a device, a device with no location being at the default site', () => {
    expect(siteOfDevice(DEVICES[2], ZONES, 1)).toBe(2)
    expect(siteOfDevice(DEVICES[5], ZONES, 1)).toBe(1)
  })

  it('matches every word of a search and finds a device by an exact code', () => {
    expect(matchesQuery('MX-1 SN-1 Mixer', 'mixer sn-1')).toBe(true)
    expect(matchesQuery('MX-1 Mixer', 'mixer cable')).toBe(false)
    expect(deviceForCode(DEVICES, ' sn-1 ').id).toBe(1)
    expect(deviceForCode(DEVICES, 'nope')).toBeNull()
  })
})

let app
afterEach(() => {
  app?.unmount()
  app = null
  document.body.innerHTML = ''
})

async function flush() {
  for (let i = 0; i < 10; i += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

async function mountWith(render, { sites, router } = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useAuthStore } = await import('../../src/stores/auth')
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const { useSitesStore } = await import('../../src/stores/sites')
  useAuthStore().me = { id: 1, role: 'admin' }
  const inventory = useInventoryStore()
  inventory.products = PRODUCTS
  inventory.devices = DEVICES
  inventory.zones = ZONES
  useSitesStore().sites = sites || [{ id: 1, name: 'Main', is_default: true, is_active: true }, { id: 2, name: 'North', is_active: true }]
  get.mockResolvedValue({ data: [] })
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render })
  app.use(pinia).use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
    .use(QuasarClient.Quasar, { components: quasarComponents, directives: { Ripple: QuasarClient.Ripple }, plugins: { Notify: QuasarClient.Notify } })
  if (router) app.use(router)
  app.mount(el)
  await flush()
  return el
}

beforeEach(() => {
  get.mockReset()
  post.mockReset()
})

describe('transfer dialog started from a device or a product', () => {
  const open = async (preset) => {
    const { default: TransferDialog } = await import('../../src/components/TransferDialog.vue')
    const state = reactive({ open: false })
    const saved = vi.fn()
    await mountWith(() => h(TransferDialog, { modelValue: state.open, preset, onSaved: saved }))
    state.open = true
    await flush()
    return saved
  }

  it('starts from the site the device is at, with its product on a line', async () => {
    await open({ device_id: 3 })
    const text = document.body.textContent
    expect(text).toContain('M-1 · Mixer')
    // The device is at North, so Main is the other site.
    expect(document.querySelector('[data-test="transfer-from"]')).toBeTruthy()
    expect(document.querySelector('.q-field__native')?.textContent || text).toContain('North')
    expect(document.querySelector('[data-test="transfer-line-row"]').textContent).toContain('1 picked')
  })

  it('creates the transfer and packs the picked device with it', async () => {
    post.mockImplementation(async (url) => {
      if (url === '/api/v1/transfers') return { data: { id: 7, code: 'TO-7', status: 'draft', from_site_id: 1, to_site_id: 2, lines: [], items: [] } }
      return { data: { id: 7, status: 'packing', from_site_id: 1, to_site_id: 2, lines: [], items: [{ id: 1, device_id: 1 }] } }
    })
    const saved = await open({ device_id: 1 })
    document.querySelector('[data-test="transfer-save"]').click()
    await flush()
    expect(post).toHaveBeenNthCalledWith(1, '/api/v1/transfers', expect.objectContaining({ from_site_id: 1, to_site_id: 2, lines: [expect.objectContaining({ product_id: 11, quantity: 1 })] }))
    expect(post).toHaveBeenNthCalledWith(2, '/api/v1/transfers/7/pack', { device_id: 1 })
    expect(saved).toHaveBeenCalledTimes(1)
  })

  it('starts a product transfer from the site that holds most of it', async () => {
    await open({ product_id: 11 })
    expect(document.querySelector('[data-test="transfer-line-row"]').textContent).toContain('M-1 · Mixer')
    expect(document.querySelector('[data-test="transfer-line-row"]').textContent).not.toContain('picked')
  })

  it('lists only the devices at the sending site to pick from', async () => {
    await open({ product_id: 11 })
    const rows = [...document.querySelectorAll('[data-test="transfer-pick-device"]')].map(row => row.textContent)
    expect(rows.some(text => text.includes('MX-1'))).toBe(true)
    expect(rows.some(text => text.includes('MX-3'))).toBe(false) // at the other site
    expect(rows.some(text => text.includes('MX-2'))).toBe(false) // in use
  })

  it('shows stock at the sending site in the product picker', async () => {
    await open({ product_id: 11 })
    document.querySelector('[data-test="transfer-add-products"]').click()
    await flush()
    expect(document.body.textContent).toContain('2 in stock at Main')
    expect(document.body.textContent).not.toContain('Rented desk')
  })
})

describe('move to another warehouse button', () => {
  const mountButton = async (props, sites) => {
    const { default: MoveToSiteButton } = await import('../../src/components/MoveToSiteButton.vue')
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { render: () => null } }, { path: '/transfers', component: { render: () => null } }] })
    await router.push('/')
    const el = await mountWith(() => h(MoveToSiteButton, props), { sites, router })
    return { el, router }
  }

  it('is hidden until there is a second site', async () => {
    const { el } = await mountButton({ productId: 11 }, [{ id: 1, name: 'Main', is_default: true, is_active: true }])
    expect(el.querySelector('[data-test="move-to-site"]')).toBeNull()
  })

  it('opens the new transfer for the product or device', async () => {
    let { el, router } = await mountButton({ productId: 11 })
    el.querySelector('[data-test="move-to-site"]').click()
    await new Promise(resolve => setTimeout(resolve, 30))
    expect(router.currentRoute.value.fullPath).toBe('/transfers?product=11')
    app.unmount()
    document.body.innerHTML = '';
    ({ el, router } = await mountButton({ deviceId: 4 }))
    el.querySelector('[data-test="move-to-site"]').click()
    await new Promise(resolve => setTimeout(resolve, 30))
    expect(router.currentRoute.value.fullPath).toBe('/transfers?device=4')
  })
})

describe('device picker on the transfer screen', () => {
  const transfer = {
    id: 5, status: 'packing', from_site_id: 1, to_site_id: 2,
    lines: [{ product_id: 11, product_name: 'Mixer', sku: 'M-1', quantity: 2, packed_quantity: 0, received_quantity: 0 }],
    items: [],
  }

  it('lists devices to pack and emits the one that is tapped', async () => {
    const { default: TransferDevicePicker } = await import('../../src/components/TransferDevicePicker.vue')
    const picked = vi.fn()
    const el = await mountWith(() => h(TransferDevicePicker, { transfer, onPick: picked }))
    const rows = [...el.querySelectorAll('[data-test="transfer-device-row"]')]
    expect(rows.map(row => row.textContent)).toEqual([expect.stringContaining('MX-1'), expect.stringContaining('MX-5')])
    rows[0].click()
    await flush()
    expect(picked).toHaveBeenCalledWith(expect.objectContaining({ id: 1, code: 'MX-1' }))
  })

  it('lists the devices still to receive once the transfer is on its way', async () => {
    const { default: TransferDevicePicker } = await import('../../src/components/TransferDevicePicker.vue')
    const sent = {
      ...transfer,
      status: 'in_transit',
      items: [
        { id: 1, product_id: 11, device_id: 1, asset_tag: 'MX-1', quantity: 1, received_quantity: 0 },
        { id: 2, product_id: 11, device_id: 5, asset_tag: 'MX-5', quantity: 1, received_quantity: 1 },
      ],
    }
    const el = await mountWith(() => h(TransferDevicePicker, { transfer: sent, receiving: true }))
    const rows = [...el.querySelectorAll('[data-test="transfer-device-row"]')]
    expect(rows).toHaveLength(1)
    expect(rows[0].textContent).toContain('MX-1')
  })
})

import { createApp, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/offline/orbitSync', () => ({ cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null), isOnline: () => true, queueMutation: vi.fn() }))

globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }

// jsdom has no Web Animations, which the expansion panels use.
Element.prototype.animate ||= function animate() { return { onfinish: null, oncancel: null, cancel() {} } }

const quasarComponents = Object.fromEntries(Object.entries(QuasarClient).filter(([n, v]) => /^Q[A-Z]/.test(n) && v?.name))
let app
let tabRef
afterEach(() => { app?.unmount(); app = null; document.body.innerHTML = ''; localStorage.clear() })
async function flush() { for (let i = 0; i < 10; i += 1) { await Promise.resolve(); await nextTick() } }

const zone = (id, over = {}) => ({ id, name: `Zone ${id}`, zone_type: 'rack', parent_id: null, pos_x: 0, pos_y: 0, pos_z: 0, map_width: 100, map_depth: 50, map_height: 230, rotation: 0, ...over })

async function mountTab(handlers = {}, { role = null, extra = () => {} } = {}) {
  if (role) localStorage.setItem('sw_user', JSON.stringify({ id: 1, role }))
  const pinia = createPinia()
  setActivePinia(pinia)
  const { useInventoryStore } = await import('../../src/stores/inventory')
  const store = useInventoryStore()
  store.zones = [zone(1, { map_height: null }), zone(2, { pos_x: 300, rotation: 45 })]
  store.products = [{ id: 1, name: 'Mic' }, { id: 2, name: 'Cable' }]
  store.devices = [
    { id: 1, product_id: 1, location_zone_id: 1, status: 'available', asset_tag: 'M-1' },
    { id: 2, product_id: 2, location_zone_id: null, status: 'available' },
  ]
  extra(store)
  const { default: Tab } = await import('../../src/components/Warehouse3DTab.vue')
  const el = document.createElement('div')
  document.body.appendChild(el)
  tabRef = ref(null)
  app = createApp({ render: () => h(Tab, { ...handlers, ref: tabRef }) })
  app.use(pinia)
  app.use(QuasarClient.Quasar, { plugins: { Notify: QuasarClient.Notify } })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
  for (const [name, c] of Object.entries(quasarComponents)) app.component(name, c)
  app.mount(el)
  await flush()
  return el
}

describe('Warehouse3DTab layout editing', () => {
  const extra = (store) => {
    store.zones = [
      zone(1, { name: 'Room', zone_type: 'warehouse', map_width: 1000, map_depth: 800 }),
      zone(2, { name: 'Rack', parent_id: 1, pos_x: 100, pos_y: 100, map_width: 120, map_depth: 60 }),
      zone(3, { name: 'Shelf', parent_id: 2, zone_type: 'shelf', pos_x: 100, pos_y: 100, pos_z: 40, map_width: 120, map_depth: 60, map_height: 3 }),
    ]
    store.devices = []
    store.bulkUpdateZoneLayout = vi.fn(async () => [])
  }
  const open = async (role = 'admin') => {
    const el = await mountTab({}, { role, extra })
    const state = tabRef.value.$.setupState
    state.toggleEdit()
    state.selectZone(2)
    await flush()
    return { el, state }
  }

  it('edits as a draft, moves what is inside, and shows the numbers and save count', async () => {
    const { el, state } = await open()
    expect(el.querySelector('[data-test="layout-panel"]')).not.toBeNull()
    state.onPatch({ pos_x: 150 })
    await flush()
    expect(state.draft.get(2)).toEqual({ pos_x: 150 })
    expect(state.draft.get(3)).toEqual({ pos_x: 150 }) // the shelf in the rack comes along
    expect(el.querySelector('[data-test="save-layout"]').textContent).toContain('Save 2 changes')
    const { useInventoryStore } = await import('../../src/stores/inventory')
    expect(useInventoryStore().zones.find(z => z.id === 2).pos_x).toBe(100) // nothing saved yet
  })

  it('undoes, redoes and saves only the changes', async () => {
    const { state } = await open()
    state.onPatch({ map_height: 250 })
    state.onPatch({ pos_y: 120 })
    state.undo()
    await flush()
    expect(state.draft.get(2)).toEqual({ map_height: 250 })
    state.redo()
    await flush()
    expect(state.draft.get(2)).toEqual({ map_height: 250, pos_y: 120 })
    await state.saveLayout()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    expect(useInventoryStore().bulkUpdateZoneLayout).toHaveBeenCalledWith([{ id: 2, map_height: 250, pos_y: 120 }, { id: 3, pos_y: 120 }])
    expect(state.draft.size).toBe(0)
  })

  it('applies a drag from where it began and makes it one undo step', async () => {
    const { state } = await open()
    state.onEditDrag({ phase: 'start', id: 'body', point: { x: 160, y: 130, z: 0 } })
    state.onEditDrag({ phase: 'move', id: 'body', point: { x: 190, y: 130, z: 0 } })
    state.onEditDrag({ phase: 'move', id: 'body', point: { x: 220, y: 150, z: 0 } })
    state.onEditDrag({ phase: 'end', id: 'body', point: { x: 220, y: 150, z: 0 } })
    await flush()
    expect(state.draft.get(2)).toEqual({ pos_x: 160, pos_y: 120 })
    state.undo()
    await flush()
    expect(state.draft.size).toBe(0)
  })

  it('asks before leaving with unsaved changes and discards on request', async () => {
    const { el, state } = await open()
    state.onPatch({ pos_x: 150 })
    state.toggleEdit()
    await flush()
    expect(document.body.querySelector('[data-test="leave-dialog"]')).not.toBeNull()
    await state.leaveWith(false)
    await flush()
    expect(state.editing).toBe(false)
    expect(state.draft.size).toBe(0)
    expect(el.querySelector('[data-test="layout-panel"]')).toBeNull()
  })

  describe('drawing new locations', () => {
    const batch = async () => {
      const { useInventoryStore } = await import('../../src/stores/inventory')
      const store = useInventoryStore()
      store.saveZoneLayoutBatch = vi.fn(async ({ create }) => ({ created: create.map((c, i) => ({ temp_id: c.temp_id, id: 100 + i })), zones: [] }))
      return store
    }
    it('draws a rectangle on the floor as one undo step and selects it', async () => {
      const { state, el } = await open()
      state.startDraw('rack')
      await flush()
      state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      state.onEditDrag({ phase: 'move', id: 'draw', point: { x: 560, y: 430, z: 0 } })
      state.onEditDrag({ phase: 'move', id: 'draw', point: { x: 620, y: 470, z: 0 } })
      state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 620, y: 470, z: 0 } })
      await flush()
      const [[id, made]] = [...state.draft].filter(([key]) => key < 0)
      expect(made).toMatchObject({ zone_type: 'rack', parent_id: 1, pos_x: 500, pos_y: 400, map_width: 120, map_depth: 70 })
      expect(state.selectedZoneId).toBe(id)
      expect(state.drawing).toBe(false)
      expect(el.querySelector('[data-test="new-fields"]')).not.toBeNull()
      expect(el.querySelector('[data-test="save-layout"]').textContent).toContain('Save 1 change')
      state.undo()
      await flush()
      expect(state.draft.size).toBe(0)
    })

    it('makes one of the usual size from a click', async () => {
      const { state } = await open()
      state.startDraw('pallet')
      state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 400, y: 300, z: 0 } })
      state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 400, y: 300, z: 0 } })
      const [[, made]] = [...state.draft]
      expect(made).toMatchObject({ zone_type: 'pallet', map_width: 120, map_depth: 80, pos_x: 340, pos_y: 260 })
    })

    it('saves new locations with the changes in one batch and selects the saved one', async () => {
      const { state } = await open()
      const store = await batch()
      state.onPatch({ pos_y: 120 })
      state.startDraw('rack')
      state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      expect(await state.saveLayout()).toBe(true)
      const call = store.saveZoneLayoutBatch.mock.calls[0][0]
      expect(call.create).toHaveLength(1)
      expect(call.create[0]).toMatchObject({ temp_id: -1, parent_ref: 1, zone_type: 'rack', code: 'RACK-1' })
      expect(call.update.map(item => item.id).sort()).toEqual([2, 3])
      expect(state.draft.size).toBe(0)
      expect(state.selectedZoneId).toBe(100)
    })

    it('does not save while a code is missing or used twice, and says which', async () => {
      const { state } = await open()
      const store = await batch()
      state.startDraw('rack')
      state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      state.onUpdateNew({ code: '  ' })
      await flush()
      expect(state.editCodeProblem).toBe('empty')
      expect(await state.saveLayout()).toBe(false)
      expect(store.saveZoneLayoutBatch).not.toHaveBeenCalled()
    })

    it('adds shelves, duplicates and removes a new location', async () => {
      const { state } = await open()
      state.startDraw('rack')
      state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      state.onAddLevels(3)
      expect([...state.draft.keys()].filter(k => k < 0)).toHaveLength(4)
      state.onDuplicate({ count: 1, dx: 200, dy: 0 })
      expect([...state.draft.keys()].filter(k => k < 0)).toHaveLength(8)
      state.selectZone([...state.draft.keys()].find(k => k < 0))
      state.onRemoveNew()
      expect(state.draft.size).toBeLessThan(8)
      expect(state.selectedZoneId).toBeNull()
    })

    it('ignores drawing when not in draw mode', async () => {
      const { state } = await open()
      state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 500, y: 400, z: 0 } })
      expect(state.draft.size).toBe(0)
    })
  })

  describe('rooms of any shape', () => {
    const L = { outline: [[0, 0], [600, 0], [600, 300], [300, 300], [300, 700], [0, 700]], holes: [] }
    const click = (state, x, y) => { state.onEditDrag({ phase: 'end', id: 'sketch', point: { x, y, z: 0 } }) }

    it('draws a room by clicking its corners and closes it on the first corner', async () => {
      const { state } = await open()
      state.startDraw(null, 'poly')
      for (const [x, y] of [[2000, 1000], [2600, 1000], [2600, 1300], [2300, 1300], [2300, 1700], [2000, 1700]]) click(state, x, y)
      expect(state.sketch.points).toHaveLength(6)
      click(state, 2010, 1010) // on the first corner
      await flush()
      const [[id, room]] = [...state.draft].filter(([key]) => key < 0)
      expect(room).toMatchObject({ zone_type: 'warehouse', parent_id: null, pos_x: 2000, pos_y: 1000, map_width: 600, map_depth: 700 })
      expect(room.map_shape.outline).toHaveLength(6)
      expect(state.selectedZoneId).toBe(id)
      expect(state.drawing).toBe(false)
    })

    it('does not make a room whose outline crosses itself', async () => {
      const { state } = await open()
      state.startDraw(null, 'poly')
      for (const [x, y] of [[2000, 1000], [2200, 1200], [2200, 1000], [2000, 1200]]) click(state, x, y)
      state.finishSketch()
      expect([...state.draft].filter(([key]) => key < 0)).toHaveLength(0)
    })

    it('edits the outline of a room: corners, holes, and back to a rectangle', async () => {
      const { state } = await open()
      state.selectZone(1)
      await flush()
      expect(state.editCanShape).toBe(true)
      state.onShape('start')
      expect(state.draft.get(1).map_shape.outline).toEqual([[0, 0], [1000, 0], [1000, 800], [0, 800]])
      state.onEditDrag({ phase: 'start', id: 'v:o:2', point: { x: 1000, y: 800, z: 0 } })
      state.onEditDrag({ phase: 'move', id: 'v:o:2', point: { x: 1200, y: 800, z: 0 } })
      state.onEditDrag({ phase: 'end', id: 'v:o:2', point: { x: 1200, y: 800, z: 0 } })
      await flush()
      expect(state.draft.get(1)).toMatchObject({ map_width: 1200 })
      expect(state.draft.get(1).map_shape.outline[2]).toEqual([1200, 800])
      state.onShape('hole')
      expect(state.draft.get(1).map_shape.holes).toHaveLength(1)
      state.onShape('hole:h0')
      expect(state.draft.get(1).map_shape.holes).toHaveLength(0)
      state.onShape('corner') // nothing grabbed yet… the corner dragged above is
      await flush()
      state.onShape('clear')
      expect(state.draft.get(1).map_shape).toBeNull()
    })

    it('stretches the outline when the room is resized by its numbers and sends the outline on save', async () => {
      const { state } = await open()
      const { useInventoryStore } = await import('../../src/stores/inventory')
      const store = useInventoryStore()
      store.zones = store.zones.map(z => (z.id === 1 ? { ...z, pos_x: 0, pos_y: 0, map_width: 600, map_depth: 700, map_shape: L } : z))
      state.takeBaseline() // the data was changed by the test, not by someone else
      state.selectZone(1)
      state.onPatch({ map_width: 1200 })
      expect(state.draft.get(1).map_shape.outline[1]).toEqual([1200, 0])
      await state.saveLayout()
      expect(store.bulkUpdateZoneLayout.mock.calls[0][0][0]).toMatchObject({ id: 1, map_width: 1200 })
      expect(store.bulkUpdateZoneLayout.mock.calls[0][0][0].map_shape.outline[1]).toEqual([1200, 0])
    })

    it('shows the distances from the selected location to the wall and to its neighbours', async () => {
      const { state } = await open()
      await flush()
      const dirs = Object.fromEntries(state.measures.map(m => [m.dir, m]))
      expect(dirs.left.gap).toBe(100)
      expect(dirs.left.wall).toBe(true)
      expect(dirs.left.label).toBe('100 cm')
      state.showMeasures = false
      await flush()
      expect(state.measures).toEqual([])
    })
  })

  it('lets a top-level location with no position or size be placed round what is in it', async () => {
    const { el, state } = await open()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const store = useInventoryStore()
    store.zones = [
      { id: 20, name: 'Stock', code: 'STOCK', zone_type: 'warehouse', parent_id: null, pos_x: null, pos_y: null, map_width: null, map_depth: null, map_height: null, rotation: 0 },
      zone(21, { parent_id: 20, pos_x: 300, pos_y: 300, map_width: 100, map_depth: 50 }),
    ]
    state.selectZone(20)
    await flush()
    expect(state.editHandles).toEqual([])
    expect(el.querySelector('[data-test="place"]')).not.toBeNull()
    state.onPlace()
    await flush()
    expect(state.draft.get(20)).toMatchObject({ pos_x: 200, pos_y: 200, map_width: 300, map_depth: 250 })
    expect(state.editHandles.length).toBeGreaterThan(0)
    expect(el.querySelector('[data-test="place"]')).toBeNull()
  })

  describe('placing devices', () => {
    const withDevices = async () => {
      const ctx = await open()
      const { useInventoryStore } = await import('../../src/stores/inventory')
      const store = useInventoryStore()
      store.products = [{ id: 1, name: 'Amp', width_cm: 60, depth_cm: 40, height_cm: 30 }]
      store.devices = [
        { id: 11, product_id: 1, location_zone_id: 2, status: 'available', asset_tag: 'A-11', map_x: 0, map_y: 0 },
        { id: 12, product_id: 1, location_zone_id: 2, status: 'available', asset_tag: 'A-12', map_x: 200, map_y: 0 },
      ]
      store.updateDevice = vi.fn(async () => ({}))
      ctx.state.selectZone(2)
      ctx.state.onPick({ zoneId: 2, deviceIds: [12] })
      await flush()
      return { ...ctx, store }
    }
    const drag = (state, id, from, to) => {
      state.onEditDrag({ phase: 'start', id, point: { z: 0, ...from } })
      state.onEditDrag({ phase: 'move', id, point: { z: 0, ...to } })
      state.onEditDrag({ phase: 'end', id, point: { z: 0, ...to } })
    }

    it('edits a selected device by its own handles instead of its location', async () => {
      const { state } = await withDevices()
      expect(state.editDeviceItem.deviceIds[0]).toBe(12)
      expect(state.editHandles.map(h => h.id).sort()).toEqual(['rot', 'top'])
      expect(state.editBaseZ).toBe(state.editDeviceItem.z)
    })

    it('drags it along the floor as one undo step, and saves with the other changes', async () => {
      const { state, store } = await withDevices()
      const item = state.editDeviceItem
      const from = { x: item.x + item.w / 2, y: item.y + item.d / 2 }
      drag(state, 'body', from, { x: from.x - 100, y: from.y + 40 })
      await flush()
      expect(state.draft.get('device:12')).toMatchObject({ map_x: -70, map_y: 40 }) // from where it was drawn (30), not from the 200 it was saved with: it was kept inside the rack
      expect(state.changeCount).toBe(1)
      state.undo()
      await flush()
      expect(state.draft.size).toBe(0)
      drag(state, 'body', from, { x: from.x - 100, y: from.y + 40 })
      await state.saveLayout()
      expect(store.updateDevice).toHaveBeenCalledWith(12, { map_x: -70, map_y: 40 })
      expect(state.draft.size).toBe(0)
    })

    it('turns it by the turn handle and lifts it by the top handle', async () => {
      const { state } = await withDevices()
      const item = state.editDeviceItem
      const c = { x: item.x + item.w / 2, y: item.y + item.d / 2 }
      drag(state, 'rot', { x: c.x, y: c.y - 60 }, { x: c.x + 100, y: c.y })
      expect(state.draft.get('device:12').map_rotation).toBe(90)
      drag(state, 'top', { x: c.x, y: c.y, z: 30 }, { x: c.x, y: c.y, z: 80 })
      await flush()
      expect(state.draft.get('device:12').map_z).toBe(50) // the top follows the pointer: 80 - 30
    })

    it('stacks on the device it is dropped on, centred, and lets go when dragged off', async () => {
      const { state } = await withDevices()
      const item = state.editDeviceItem
      const base = state.scene.items.find(i => i.deviceIds[0] === 11)
      const from = { x: item.x + item.w / 2, y: item.y + item.d / 2 }
      drag(state, 'body', from, { x: base.x + base.w / 2, y: base.y + base.d / 2 })
      await flush()
      expect(state.draft.get('device:12')).toMatchObject({ map_on_device_id: 11, map_z: 0 })
      const stacked = state.scene.items.find(i => i.deviceIds[0] === 12)
      expect(stacked.z).toBe(base.z + base.h)
      state.onPick({ zoneId: 2, deviceIds: [12] })
      await flush()
      const now = state.editDeviceItem
      drag(state, 'body', { x: now.x + now.w / 2, y: now.y + now.d / 2 }, { x: now.x + now.w / 2 + 300, y: now.y + now.d / 2 })
      await flush()
      expect(state.draft.get('device:12').map_on_device_id ?? null).toBeNull()
      expect(state.scene.items.find(i => i.deviceIds[0] === 12).z).toBe(base.z)
    })

    it('takes device edits from the position editor into the draft and lists what it can stand on', async () => {
      const { state, el } = await withDevices()
      expect(state.stackOptions.map(o => o.value)).toEqual([11])
      expect(el.querySelector('[data-test="position-support"]')).not.toBeNull()
      state.onDeviceChange([{ id: 12, payload: { map_x: 150, map_y: 0, map_rotation: 0 } }])
      await flush()
      expect(state.draft.get('device:12')).toEqual({ map_x: 150, map_rotation: 0 })
    })
  })

  describe('someone else editing the same room', () => {
    const theyMove = async (id, patch) => {
      const { useInventoryStore } = await import('../../src/stores/inventory')
      const store = useInventoryStore()
      store.zones = store.zones.map(z => (z.id === id ? { ...z, ...patch } : z))
      await flush()
      return store
    }

    it('warns when another change reaches a room being edited, not other rooms', async () => {
      const { el, state } = await open()
      expect(el.querySelector('[data-test="conflict-banner"]')).toBeNull()
      await theyMove(3, { pos_x: 500 })
      expect(state.foreign.map(c => c.id)).toEqual([3])
      expect(el.querySelector('[data-test="conflict-banner"]')).not.toBeNull()
    })

    it('does not save over it unasked: the dialog lists it and Save anyway saves, last save wins', async () => {
      const { state } = await open()
      const store = await theyMove(3, { pos_x: 500 })
      state.onPatch({ pos_y: 120 })
      expect(await state.saveLayout()).toBe(false)
      expect(state.conflictOpen).toBe(true)
      expect(store.bulkUpdateZoneLayout).not.toHaveBeenCalled()
      await state.saveAnyway()
      expect(store.bulkUpdateZoneLayout).toHaveBeenCalled()
      expect(state.draft.size).toBe(0)
      expect(state.foreign).toEqual([]) // saved: the new state is the new baseline
    })

    it('can keep editing without being asked again, until something else changes', async () => {
      const { state } = await open()
      await theyMove(3, { pos_x: 500 })
      state.acknowledgeConflict()
      await flush()
      expect(state.unackedForeign).toBe(false)
      await theyMove(3, { pos_x: 600 })
      expect(state.unackedForeign).toBe(true)
    })

    it('can drop my changes when someone else got there first', async () => {
      const { state } = await open()
      await theyMove(3, { pos_x: 500 })
      state.onPatch({ pos_y: 120 })
      state.discardForConflict()
      await flush()
      expect(state.draft.size).toBe(0)
      expect(state.foreign).toEqual([])
    })
  })

  it('shows what is wrong with the draft, live', async () => {
    const { state } = await open()
    state.onPatch({ pos_x: 5000 }) // far outside the room
    await flush()
    expect(state.editFindings.some(f => f.code === 'zone_outside_parent')).toBe(true)
  })

  it('has no edit button for a viewer', async () => {
    const el = await mountTab({}, { role: 'viewer', extra })
    expect(el.querySelector('[data-test="edit-toggle"]')).toBeNull()
  })
})

describe('Warehouse3DTab device list', () => {
  const extra = (store) => {
    store.zones = [zone(1, { name: 'Rack', map_height: 200 }), zone(2, { name: 'Shelf 1', parent_id: 1 }), zone(3, { name: 'Shelf 2', parent_id: 1 })]
    store.devices = [
      { id: 1, product_id: 1, location_zone_id: 2, status: 'available', asset_tag: 'A' },
      { id: 2, product_id: 1, location_zone_id: 3, status: 'available', asset_tag: 'B' },
      { id: 3, product_id: 2, location_zone_id: 1, status: 'available', asset_tag: 'C' },
      { id: 4, product_id: 2, location_zone_id: null, case_device_id: 3, status: 'available', asset_tag: 'D' },
    ]
    store.bulkUpdateDevices = vi.fn(async () => ({}))
  }

  it('groups a whole rack by sub-location and moves the ticked devices', async () => {
    const el = await mountTab({}, { role: 'admin', extra })
    tabRef.value.$.setupState.selectZone(1)
    await flush()
    expect(el.querySelector('[data-test="group-1"]').textContent).toContain('This location')
    expect(el.querySelector('[data-test="group-2"]').textContent).toContain('Shelf 1')
    expect(el.querySelector('[data-test="group-3"]').textContent).toContain('Shelf 2')
    expect(el.querySelector('[data-test="check-4"]')).toBeNull() // packed in a case: moves with it
    el.querySelector('[data-test="check-1"]').click()
    el.querySelector('[data-test="check-2"]').click()
    await flush()
    expect(el.querySelector('[data-test="bulk-bar"]').textContent).toContain('2 selected')
    el.querySelector('[data-test="bulk-move"]').click()
    await flush()
    const state = tabRef.value.$.setupState
    state.moveTarget = 3
    await flush()
    state.confirmMove()
    await flush()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    expect(useInventoryStore().bulkUpdateDevices).toHaveBeenCalledWith([1, 2], { location_zone_id: 3 })
  })

  it('ticks and moves a device whose case is out without it', async () => {
    const el = await mountTab({}, { role: 'admin', extra: (store) => {
      extra(store)
      store.devices.push(
        { id: 5, product_id: 2, location_zone_id: 1, status: 'in_use', asset_tag: 'OUT' },
        { id: 6, product_id: 1, location_zone_id: 2, case_device_id: 5, status: 'available', asset_tag: 'E' },
      )
    } })
    const state = tabRef.value.$.setupState
    state.selectZone(1)
    await flush()
    el.querySelector('[data-test="check-6"]').click()
    await flush()
    el.querySelector('[data-test="bulk-move"]').click()
    state.moveTarget = 3
    await flush()
    state.confirmMove()
    await flush()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    expect(useInventoryStore().bulkUpdateDevices).toHaveBeenCalledWith([6], { location_zone_id: 3 })
  })

  it('has one selection: a clicked row and ticked rows are the same set, and the editor acts on all of it', async () => {
    const el = await mountTab({}, { role: 'admin', extra })
    tabRef.value.$.setupState.selectZone(1)
    await flush()
    el.querySelector('[data-test="device-1"]').click()
    await flush()
    expect(el.querySelector('[data-test="position-editor"]').textContent).toContain('Position of A')
    el.querySelector('[data-test="check-2"]').click()
    await flush()
    expect(el.querySelector('[data-test="bulk-bar"]').textContent).toContain('2 selected')
    expect(el.querySelector('[data-test="position-editor"]').textContent).toContain('Position of 2 devices')
    el.querySelector('[data-test="device-2"]').click() // a plain click replaces the selection
    await flush()
    expect(el.querySelector('[data-test="bulk-bar"]').textContent).toContain('1 selected')
  })

  it('selects a range with shift-click and toggles with ctrl-click', async () => {
    const el = await mountTab({}, { role: 'admin', extra })
    tabRef.value.$.setupState.selectZone(1)
    await flush()
    const click = (id, init = {}) => el.querySelector(`[data-test="device-${id}"]`).dispatchEvent(new MouseEvent('click', { bubbles: true, ...init }))
    // shown in this order: A (Shelf 1), B (Shelf 2) after the rack's own C
    click(3)
    await flush()
    click(2, { shiftKey: true })
    await flush()
    const ids = () => [...tabRef.value.$.setupState.selectedDeviceIds].sort()
    expect(ids()).toEqual([1, 2, 3])
    click(1, { ctrlKey: true })
    await flush()
    expect(ids()).toEqual([2, 3])
    click(1) // a plain click starts over
    await flush()
    expect(ids()).toEqual([1])
  })

  it('has no tick boxes for a viewer', async () => {
    const el = await mountTab({}, { role: 'viewer', extra })
    tabRef.value.$.setupState.selectZone(1)
    await flush()
    expect(el.querySelector('[data-test="check-1"]')).toBeNull()
  })
})

describe('Warehouse3DTab', () => {
  it('says 3D is unavailable without WebGL but keeps the lists working', async () => {
    const el = await mountTab()
    expect(el.querySelector('[data-test="unsupported"]')).not.toBeNull()
    expect(el.querySelector('[data-test="pick-hint"]')).not.toBeNull()
  })

  it('shows the data check with a warning count and opens the location or product to fix', async () => {
    const onZone = vi.fn()
    const onProduct = vi.fn()
    const el = await mountTab({ onOpenZone: onZone, onOpenProduct: onProduct })
    el.querySelector('[data-test="tab-check"]').click()
    await flush()
    expect(el.querySelector('[data-test="coverage"]').textContent).toContain('0 of 2 products')
    const noLocation = el.querySelector('[data-test="check-devices_no_location"]')
    expect(noLocation).not.toBeNull()
    noLocation.querySelector('.q-expansion-item__container .q-item')?.click()
    await flush()
    el.querySelector('[data-test="row-p2"]')?.click()
    await flush()
    expect(onProduct).toHaveBeenCalledWith(2)
    el.querySelector('[data-test="check-zone_rotation_not_right_angle"] .q-item')?.click()
    await flush()
    el.querySelector('[data-test="check-zone_rotation_not_right_angle"] [data-test^="row-z2"]')?.click()
    await flush()
    expect(onZone).toHaveBeenCalledWith(2)
  })

  it('has the same check keys in English and Swedish', () => {
    expect(Object.keys(sv.inventory.warehouse3d.check).sort()).toEqual(Object.keys(en.inventory.warehouse3d.check).sort())
    expect(Object.keys(sv.inventory.warehouse3d).sort()).toEqual(Object.keys(en.inventory.warehouse3d).sort())
    expect(sv.inventory.tabs.map3d).toBeTruthy()
  })
})

describe('Warehouse3DTab reference image', () => {
  const extra = (store) => {
    store.zones = [zone(1, { name: 'Room', zone_type: 'warehouse', map_width: 1000, map_depth: 800, pos_x: 200, pos_y: 100 })]
    store.devices = []
  }
  const saved = { file_id: 9, x: 0, y: 0, width: 2000, rotation: 0, opacity: 0.6, locked: false }
  async function open(floorPlan = null, role = 'admin') {
    globalThis.Image = class { set src(value) { this.naturalWidth = 2; this.naturalHeight = 1; setTimeout(() => this.onload?.(), 0) } }
    URL.createObjectURL = vi.fn(() => 'blob:plan')
    URL.revokeObjectURL = vi.fn()
    const { api } = await import('../../src/boot/axios')
    api.get.mockReset(); api.put.mockReset(); api.post.mockReset()
    api.get.mockResolvedValue({ data: new Blob(['x']) })
    api.put.mockImplementation(async (url, body) => ({ data: { id: 1, floor_plan: typeof body === 'string' ? JSON.parse(body) : body } }))
    api.post.mockResolvedValue({ data: { id: 55 } })
    const el = await mountTab({}, { role, extra })
    const { useSitesStore } = await import('../../src/stores/sites')
    useSitesStore().sites = [{ id: 1, code: 'A', name: 'A', is_default: true, is_active: true, floor_plan: floorPlan }]
    const state = tabRef.value.$.setupState
    state.toggleEdit()
    await flush()
    await new Promise(resolve => setTimeout(resolve, 10))
    await flush()
    return { el, state, api }
  }

  it('shows the panel to editors and loads the saved picture', async () => {
    const { el, api, state } = await open(saved)
    expect(el.querySelector('[data-test="floor-plan-panel"]')).not.toBeNull()
    expect(api.get).toHaveBeenCalledWith('/api/v1/storage/files/9/download', { responseType: 'blob' })
    expect(state.referenceView).toMatchObject({ url: 'blob:plan', width: 2000, opacity: 0.6 })
    expect(el.querySelector('[data-test="plan-remove"]')).not.toBeNull()
  })

  it('hides the picture from the view when it is switched off', async () => {
    const { state } = await open(saved)
    state.planVisible = false
    await flush()
    expect(state.referenceView).toBeNull()
  })

  it('uploads a first picture for the site and places it around the rooms', async () => {
    const { state, api } = await open(null)
    await state.onPlanFile(new File(['x'], 'plan.png', { type: 'image/png' }))
    const form = api.post.mock.calls[0][1]
    expect(api.post.mock.calls[0][0]).toBe('/api/v1/storage/files')
    expect(form.get('entity_type')).toBe('site')
    expect(form.get('entity_id')).toBe('1')
    expect(form.get('category')).toBe('floor_plan')
    const [url, body] = api.put.mock.calls[0]
    expect(url).toBe('/api/v1/sites/1/floor-plan')
    // 3000 cm wide, half as deep (2:1), centred on the room (700, 500).
    expect(body).toMatchObject({ file_id: 55, width: 3000, x: -800, y: -250, rotation: 0, locked: false })
  })

  it('refuses a file that is not an image', async () => {
    const { state, api } = await open(null)
    await state.onPlanFile(new File(['x'], 'plan.pdf', { type: 'application/pdf' }))
    expect(api.post).not.toHaveBeenCalled()
  })

  it('saves a changed value as it is committed, and removes the picture', async () => {
    const { state, api } = await open(saved)
    state.onPlanChange({ rotation: 90 })
    await flush()
    expect(api.put.mock.calls[0][1]).toMatchObject({ file_id: 9, rotation: 90, width: 2000 })
    await state.onPlanRemove()
    expect(api.put.mock.calls[1][1]).toBe('null')
  })

  it('sets the scale from two clicked points and a real distance', async () => {
    const { state, api } = await open(saved)
    state.startScale()
    expect(state.calibrating).toBe(true)
    state.onEditDrag({ phase: 'end', id: 'sketch', point: { x: 0, y: 0 } })
    expect(state.scaleOpen).toBe(false)
    state.onEditDrag({ phase: 'end', id: 'sketch', point: { x: 1000, y: 0 } })
    expect(state.scaleOpen).toBe(true)
    state.scaleReal = 500
    state.applyScale()
    await flush()
    expect(api.put.mock.calls[0][1]).toMatchObject({ width: 1000, x: 0, y: 0 }) // half the size, about the first point
    expect(state.calibrating).toBe(false)
  })

  it('moves the picture by dragging it along the floor, and saves it when let go', async () => {
    const { state, api } = await open(saved)
    state.startMovePlan()
    expect(state.movingPlan).toBe(true)
    state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 100, y: 100 } })
    state.onEditDrag({ phase: 'move', id: 'draw', point: { x: 350, y: 60 } })
    expect(state.planShown).toMatchObject({ x: 250, y: -40 }) // shown moving before it is saved
    expect(api.put).not.toHaveBeenCalled()
    state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 350, y: 60 } })
    await flush()
    expect(api.put.mock.calls[0][1]).toMatchObject({ x: 250, y: -40, width: 2000 })
    state.stopDraw()
    await flush()
    expect(state.movingPlan).toBe(false)
  })

  it('will not move a locked picture', async () => {
    const { state } = await open({ ...saved, locked: true })
    state.startMovePlan()
    expect(state.movingPlan).toBe(false)
  })

  it('does not offer the image to someone who cannot edit', async () => {
    const { el } = await open(saved, 'viewer')
    expect(el.querySelector('[data-test="floor-plan-panel"]')).toBeNull()
  })

  it('has the same plan keys in English and Swedish', () => {
    expect(Object.keys(sv.inventory.warehouse3d.plan).sort()).toEqual(Object.keys(en.inventory.warehouse3d.plan).sort())
  })
})

describe('Warehouse3DTab doors and openings', () => {
  const extra = (store) => {
    store.zones = [
      zone(1, { name: 'Room', zone_type: 'warehouse', map_width: 1000, map_depth: 800 }),
      zone(2, { name: 'Rack', parent_id: 1, pos_x: 100, pos_y: 100, map_width: 120, map_depth: 60 }),
    ]
    store.devices = []
  }
  async function open(id = 1) {
    const el = await mountTab({}, { role: 'admin', extra })
    const state = tabRef.value.$.setupState
    state.toggleEdit()
    state.selectZone(id)
    await flush()
    return { el, state }
  }

  it('offers the tools on a room and not on a rack', async () => {
    const room = await open(1)
    expect(room.el.querySelector('[data-test="opening-tools"]')).not.toBeNull()
    app.unmount(); document.body.innerHTML = ''
    const rack = await open(2)
    expect(rack.el.querySelector('[data-test="opening-tools"]')).toBeNull()
  })

  it('places a door where a wall is clicked, then lists it and edits it', async () => {
    const { el, state } = await open(1)
    el.querySelector('[data-test="opening-add-door"]').click()
    await flush()
    expect(state.placingKind).toBe('door')
    state.onEditDrag({ phase: 'end', id: 'sketch', point: { x: 500, y: 100 } }) // too far from any wall
    expect(state.draft.has(1)).toBe(false)
    expect(state.placingKind).toBe('door')
    state.onEditDrag({ phase: 'end', id: 'sketch', point: { x: 500, y: 3 } })
    await flush()
    expect(state.draft.get(1).map_shape.openings).toEqual([{ kind: 'door', x: 500, y: 0, width: 90, height: 210, sill: 0 }])
    expect(state.placingKind).toBeNull()
    expect(el.querySelector('[data-test="opening-0"]')).not.toBeNull()
    state.onOpening({ action: 'update', index: 0, change: { width: 120 } })
    expect(state.draft.get(1).map_shape.openings[0].width).toBe(120)
    el.querySelector('[data-test="opening-remove-0"]').click()
    await flush()
    expect(state.draft.get(1).map_shape.openings).toEqual([])
  })

  it('has the same opening keys in English and Swedish', () => {
    expect(Object.keys(sv.inventory.warehouse3d.editor).sort()).toEqual(Object.keys(en.inventory.warehouse3d.editor).sort())
  })
})

describe('Warehouse3DTab DXF import', () => {
  const extra = (store) => {
    store.zones = [zone(1, { name: 'Room', zone_type: 'warehouse', map_width: 1000, map_depth: 800 })]
    store.devices = []
  }
  const square = (x, y, s) => [{ x, y }, { x: x + s, y }, { x: x + s, y: y + s }, { x, y: y + s }]
  async function open() {
    const el = await mountTab({}, { role: 'admin', extra })
    const state = tabRef.value.$.setupState
    state.toggleEdit()
    await flush()
    return { el, state }
  }

  it('adds each imported outline as a new room with its shape, in one undo step', async () => {
    const { state } = await open()
    state.onDxfImport([{ points: square(2000, 0, 500) }, { points: [{ x: 3000, y: 0 }, { x: 3600, y: 0 }, { x: 3600, y: 600 }, { x: 3300, y: 600 }, { x: 3300, y: 300 }, { x: 3000, y: 300 }] }])
    await flush()
    const created = [...state.draft].filter(([id]) => id < 0)
    expect(created).toHaveLength(2)
    expect(created[0][1]).toMatchObject({ zone_type: 'warehouse', parent_id: null, pos_x: 2000, map_width: 500 })
    expect(created[1][1].map_shape.outline).toHaveLength(6)
    state.undo()
    await flush()
    expect([...state.draft].filter(([id]) => id < 0)).toHaveLength(0)
  })

  it('skips an outline that crosses itself', async () => {
    const { state } = await open()
    state.onDxfImport([{ points: [{ x: 0, y: 0 }, { x: 500, y: 500 }, { x: 500, y: 0 }, { x: 0, y: 500 }] }])
    await flush()
    expect([...state.draft].filter(([id]) => id < 0)).toHaveLength(0)
  })

  it('reads a chosen file in the dialog and offers its rooms', async () => {
    const { el } = await open()
    el.querySelector('[data-test="dxf-open"]').click()
    await flush()
    const dxf = ['0', 'SECTION', '2', 'ENTITIES', '0', 'LWPOLYLINE', '8', 'WALLS', '70', '1', '10', '0', '20', '0', '10', '20000', '20', '0', '10', '20000', '20', '10000', '10', '0', '20', '10000', '0', 'ENDSEC', ''].join('\n')
    const input = document.querySelector('[data-test="dxf-file"]')
    expect(input).not.toBeNull()
    Object.defineProperty(input, 'files', { value: [new File([dxf], 'plan.dxf')], configurable: true })
    input.dispatchEvent(new Event('change'))
    await new Promise(resolve => setTimeout(resolve, 20))
    await flush()
    expect(document.querySelector('[data-test="dxf-size"]').textContent).toContain('20.0 × 10.0 m') // read as millimetres by default
    expect(document.querySelector('[data-test="dxf-room-0"]').textContent).toContain('200.0 m²')
    document.querySelector('[data-test="dxf-import"]').click()
    await flush()
    const state = tabRef.value.$.setupState
    expect([...state.draft].filter(([id]) => id < 0)).toHaveLength(1)
  })

  it('has the same dxf keys in English and Swedish', () => {
    expect(Object.keys(sv.inventory.warehouse3d.dxf).sort()).toEqual(Object.keys(en.inventory.warehouse3d.dxf).sort())
  })
})

describe('Warehouse3DTab arrows follow the camera', () => {
  it('moves a location along the axis nearest to the way the layout arrow points on screen', async () => {
    const el = await mountTab({}, { role: 'admin', extra: (store) => { store.zones = [zone(1, { zone_type: 'warehouse', map_width: 1000, map_depth: 800 }), zone(2, { parent_id: 1, pos_x: 100, pos_y: 100 })]; store.devices = [] } })
    const state = tabRef.value.$.setupState
    state.toggleEdit()
    state.selectZone(2)
    await flush()
    el.querySelector('[data-test="move-up"]').click() // seen from the front: up is towards smaller y
    await flush()
    expect(state.draft.get(2)).toEqual({ pos_y: 90 })
    state.viewAxes = { x: [0, -1], y: [1, 0] } // orbited a quarter turn: plan X now runs up the screen
    await flush()
    el.querySelector('[data-test="move-up"]').click()
    await flush()
    expect(state.draft.get(2)).toMatchObject({ pos_x: 110, pos_y: 90 })
    el.querySelector('[data-test="move-right"]').click() // right on screen is now plan +y
    await flush()
    expect(state.draft.get(2)).toMatchObject({ pos_x: 110, pos_y: 100 })
  })


  it('hands the view axes to the position editor, so the arrows go the way they point', async () => {
    const el = await mountTab({}, { role: 'admin', extra: (store) => { store.zones = [zone(1)]; store.devices = [{ id: 1, product_id: 1, location_zone_id: 1, status: 'available', map_x: 0, map_y: 0 }] } })
    const state = tabRef.value.$.setupState
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const update = vi.fn(async () => ({}))
    useInventoryStore().updateDevice = update
    state.selectedDeviceIds = [1]
    state.viewAxes = { x: [0, -1], y: [1, 0] } // what the view reports after a quarter-turn orbit
    await flush()
    el.querySelector('[data-test="nudge-up"]').click()
    await new Promise(resolve => setTimeout(resolve, 60))
    await flush()
    expect(update).toHaveBeenLastCalledWith(1, expect.objectContaining({ map_x: 10, map_y: 0 }))
  })
})

describe('Warehouse3DTab review fixes', () => {
  const extra = (store) => {
    store.zones = [zone(1, { name: 'Room', zone_type: 'warehouse', map_width: 1000, map_depth: 800 }), zone(2, { name: 'Rack', parent_id: 1, pos_x: 100, pos_y: 100 })]
    store.devices = [{ id: 1, product_id: 1, location_zone_id: 2, status: 'available', asset_tag: 'A' }]
    store.bulkUpdateZoneLayout = vi.fn(async () => [])
    store.saveZoneLayoutBatch = vi.fn(async () => ({ created: [{ temp_id: -1, id: 50 }] }))
  }
  async function open() {
    const el = await mountTab({}, { role: 'admin', extra })
    const state = tabRef.value.$.setupState
    state.toggleEdit()
    state.selectZone(2)
    await flush()
    return { el, state }
  }

  it('does not create the same rooms twice when a device fails after the rooms were saved', async () => {
    const { state } = await open()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const store = useInventoryStore()
    state.onPatch({ pos_x: 150 })
    state.onDeviceChange([{ id: 1, payload: { map_x: 20 } }])
    store.updateDevice = vi.fn(async () => { throw new Error('boom') })
    expect(await state.saveLayout()).toBe(false)
    expect(store.bulkUpdateZoneLayout).toHaveBeenCalledTimes(1)
    // The retry only has the device left to send.
    store.updateDevice = vi.fn(async () => ({}))
    expect(await state.saveLayout()).toBe(true)
    expect(store.bulkUpdateZoneLayout).toHaveBeenCalledTimes(1)
    expect(store.updateDevice).toHaveBeenCalledTimes(1)
  })

  it('ignores edits made while a save is running', async () => {
    const { state } = await open()
    state.onPatch({ pos_x: 150 })
    const before = JSON.stringify([...state.draft])
    state.saving = true
    state.onPatch({ pos_x: 999 })
    state.undo()
    expect(JSON.stringify([...state.draft])).toBe(before)
    state.saving = false
  })

  it('keeps the site while there are unsaved layout changes', async () => {
    const { state } = await open()
    const { useSitesStore } = await import('../../src/stores/sites')
    useSitesStore().sites = [{ id: 1, is_default: true, is_active: true }, { id: 2, is_active: true }]
    state.siteId = 1
    await flush()
    state.selectZone(2) // choosing a site clears the selection
    state.onPatch({ pos_x: 150 })
    state.siteId = 2
    await flush()
    expect(state.siteId).toBe(1)
    expect(state.draft.size).toBeGreaterThan(0)
  })
})

describe('Warehouse3DTab modes and offline locations', () => {
  const saved = { file_id: 9, x: 0, y: 0, width: 2000, rotation: 0, opacity: 0.6, locked: false }
  async function open(floorPlan = saved) {
    globalThis.Image = class { set src(value) { this.naturalWidth = 2; this.naturalHeight = 1; setTimeout(() => this.onload?.(), 0) } }
    URL.createObjectURL = vi.fn(() => 'blob:plan')
    URL.revokeObjectURL = vi.fn()
    const { api } = await import('../../src/boot/axios')
    api.get.mockReset(); api.put.mockReset()
    api.get.mockResolvedValue({ data: new Blob(['x']) })
    api.put.mockImplementation(async (url, body) => ({ data: { id: 1, floor_plan: typeof body === 'string' ? JSON.parse(body) : body } }))
    const el = await mountTab({}, { role: 'admin', extra: (store) => {
      store.zones = [zone(1, { name: 'Room', zone_type: 'warehouse', map_width: 1000, map_depth: 800 }), zone(-1000000001, { name: 'Offline', zone_type: 'warehouse', pos_x: 2000, map_width: 500, map_depth: 500, _offline_queued: true })]
      store.devices = []
    } })
    const { useSitesStore } = await import('../../src/stores/sites')
    useSitesStore().sites = [{ id: 1, code: 'A', name: 'A', is_default: true, is_active: true, floor_plan: floorPlan }]
    const state = tabRef.value.$.setupState
    state.toggleEdit()
    state.selectZone(1)
    await flush()
    await new Promise(resolve => setTimeout(resolve, 10))
    await flush()
    return { el, state, api }
  }

  it('starting one mode ends the others', async () => {
    const { state } = await open()
    state.startOpening('door')
    expect(state.placingKind).toBe('door')
    state.startScale()
    await flush()
    expect(state.placingKind).toBeNull()
    expect(state.calibrating).toBe(true)
    state.startMovePlan()
    await flush()
    expect(state.calibrating).toBe(false)
    expect(state.movingPlan).toBe(true)
    state.startOpening('window')
    await flush()
    expect(state.movingPlan).toBe(false)
    expect(state.placingKind).toBe('window')
  })

  it('ends the modes when the Layout tab is left, and lets go of a picked corner', async () => {
    const { state } = await open()
    state.startDraw('rack', 'poly')
    state.vertexPicked = { key: 'o', index: 0 }
    state.side = 'devices'
    await flush()
    expect(state.drawing).toBe(false)
    expect(state.vertexPicked).toBeNull()
  })

  it('saves the picture where it was last shown when let go off the floor', async () => {
    const { state, api } = await open()
    state.startMovePlan()
    state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 0, y: 0 } })
    state.onEditDrag({ phase: 'move', id: 'draw', point: { x: 120, y: 40 } })
    state.onEditDrag({ phase: 'end', id: 'draw', point: null })
    await flush()
    expect(api.put.mock.calls[0][1]).toMatchObject({ x: 120, y: 40 })
  })

  it('does not move a picture that was locked during the drag', async () => {
    const { state, api } = await open()
    state.startMovePlan()
    state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 0, y: 0 } })
    const { useSitesStore } = await import('../../src/stores/sites')
    useSitesStore().sites = [{ id: 1, is_default: true, is_active: true, floor_plan: { ...saved, locked: true } }]
    await flush()
    state.onEditDrag({ phase: 'move', id: 'draw', point: { x: 50, y: 50 } })
    state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 50, y: 50 } })
    await flush()
    expect(api.put).not.toHaveBeenCalled()
  })

  it('does not change a location that was saved offline and has not synced', async () => {
    const { state } = await open()
    state.selectZone(-1000000001)
    await flush()
    state.onPatch({ pos_x: 2500 })
    expect(state.draft.size).toBe(0)
    expect(state.editHandles).toEqual([])
  })
})

describe('Warehouse3DTab with several warehouses at one site', () => {
  // Two warehouses on the same spot, each with a rack, as the location dialog used to make them.
  const extra = (store) => {
    const room = { zone_type: 'warehouse', map_width: 1000, map_depth: 800 }
    store.zones = [
      zone(1, { name: 'North', ...room }), zone(2, { name: 'South', ...room }),
      zone(3, { name: 'Rack N', parent_id: 1, pos_x: 100 }), zone(4, { name: 'Rack S', parent_id: 2, pos_x: 500 }),
    ]
    store.devices = [{ id: 1, product_id: 1, location_zone_id: 3, status: 'available' }, { id: 2, product_id: 2, location_zone_id: 4, status: 'available' }]
    store.saveZoneLayoutBatch = vi.fn()
  }
  const open = async () => {
    const el = await mountTab({}, { role: 'admin', extra })
    return { el, state: tabRef.value.$.setupState }
  }
  const shown = state => state.scene.boxes.map(box => box.zoneId).sort((a, b) => a - b)

  it('shows them all until one is chosen, and then only that one', async () => {
    const { el, state } = await open()
    expect(el.querySelector('[data-test="root-select"]')).not.toBeNull()
    expect(shown(state)).toEqual([1, 2, 3, 4])
    state.showMap(`one ${2}`)
    await flush()
    expect(shown(state)).toEqual([2, 4])
    expect(state.scene.items.flatMap(item => item.deviceIds)).toEqual([2])
    state.showMap('map 1')
    expect(shown(state)).toEqual([1, 2, 3, 4])
  })

  it('has no choice with one top-level location', async () => {
    const el = await mountTab({}, { extra: (store) => { store.zones = [zone(1), zone(2, { parent_id: 1 })] } })
    expect(el.querySelector('[data-test="root-select"]')).toBeNull()
  })

  it('still checks the whole site', async () => {
    const { state } = await open()
    state.showMap(`one ${2}`)
    expect(state.findings.some(f => f.code === 'zone_overlap' && f.zoneId === 1 && f.otherZoneId === 2)).toBe(true)
  })

  it('lets go of a selection that is no longer shown, and goes to a location found elsewhere', async () => {
    const { state } = await open()
    state.selectZone(3)
    state.showMap(`one ${1}`)
    expect(state.selectedZoneId).toBe(3)
    state.showMap(`one ${2}`)
    expect(state.selectedZoneId).toBeNull()
    state.selectZone(3)
    expect(state.activeRootId).toBe(1)
  })

  it('draws a new location in the warehouse that is shown, not in the hidden one on the same spot', async () => {
    const { state } = await open()
    state.toggleEdit()
    for (const root of [2, 1]) {
      state.showMap(`one ${root}`)
      state.startDraw('rack')
      state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 700, y: 400, z: 0 } })
      state.onEditDrag({ phase: 'move', id: 'draw', point: { x: 800, y: 500, z: 0 } })
      state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 800, y: 500, z: 0 } })
      await flush()
      expect(state.draft.get(state.selectedZoneId).parent_id).toBe(root)
      expect(state.activeRootId).toBe(root)
    }
  })

  it('keeps a new top-level location that is not saved yet in view', async () => {
    const { state } = await open()
    state.toggleEdit()
    state.showMap(`one ${2}`)
    state.startDraw('warehouse')
    state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 3000, y: 0, z: 0 } })
    state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 3000, y: 0, z: 0 } })
    await flush()
    expect(state.activeRootId).toBe(2)
    expect(shown(state)).toEqual([state.selectedZoneId, 2, 4])
  })
})

describe('Warehouse3DTab with several addresses at one site', () => {
  const at = (address_line1, over) => ({ zone_type: 'warehouse', map_width: 1000, map_depth: 800, address_line1, city: 'Stockholm', ...over })
  // All on the same spot: North and Annex at one address, South at another, Shed without one.
  const extra = (store) => {
    store.zones = [
      zone(1, at('Storgatan 1', { name: 'North' })), zone(2, at('Hamnvägen 5', { name: 'South' })),
      zone(3, at('storgatan  1', { name: 'Annex', pos_x: 2000 })), zone(4, at(null, { name: 'Shed', city: null })),
      zone(5, { name: 'Rack S', parent_id: 2, pos_x: 500 }),
    ]
    store.devices = []
    store.setZoneFloorPlan = vi.fn(async () => ({}))
    store.saveZoneLayoutBatch = vi.fn(async ({ create }) => ({ created: create.map((c, i) => ({ temp_id: c.temp_id, id: 100 + i })), zones: [] }))
  }
  const open = async () => {
    await mountTab({}, { role: 'admin', extra })
    const { useSitesStore } = await import('../../src/stores/sites')
    useSitesStore().sites = [{ id: 1, name: 'Main', is_default: true, floor_plan: null }]
    useSitesStore().setFloorPlan = vi.fn(async () => ({}))
    return { state: tabRef.value.$.setupState, sites: useSitesStore() }
  }
  const shown = state => state.scene.boxes.map(box => box.zoneId).sort((a, b) => a - b)

  it('opens on the first address and lists the others', async () => {
    const { state } = await open()
    expect(shown(state)).toEqual([1, 3])
    expect(state.mapOptions.map(o => [o.value, o.label, o.caption])).toEqual([
      ['map 1', 'Storgatan 1, Stockholm', 'North, Annex'], ['one 1', 'North', undefined], ['one 3', 'Annex', undefined],
      ['map 2', 'South', 'Hamnvägen 5, Stockholm'], ['map 4', 'Shed', 'No address'],
    ])
    state.showMap('map 2')
    expect(shown(state)).toEqual([2, 5])
    state.showMap('one 3')
    expect(shown(state)).toEqual([3])
  })

  it('does not call locations at different addresses overlapping, and lists the one without an address', async () => {
    const { state } = await open()
    expect(state.findings.map(f => f.code)).not.toContain('zone_overlap')
    expect(state.findings.filter(f => f.code === 'zone_no_address').map(f => f.zoneId)).toEqual([4])
  })

  it('goes to the address of a location that is found', async () => {
    const { state } = await open()
    state.selectZone(5)
    expect(shown(state)).toEqual([2, 5])
    expect(state.mapChoice).toBe('map 2')
  })

  it('gives a room that is drawn the address of the map', async () => {
    const { state } = await open()
    state.toggleEdit()
    state.showMap('map 2')
    state.startDraw('warehouse')
    state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 5000, y: 0, z: 0 } })
    state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 5000, y: 0, z: 0 } })
    await flush()
    expect(shown(state)).toEqual([state.selectedZoneId, 2, 5])
    await state.saveLayout()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    expect(useInventoryStore().saveZoneLayoutBatch.mock.calls[0][0].create[0]).toMatchObject({ address_line1: 'Hamnvägen 5', city: 'Stockholm' })
  })

  it('keeps the reference image of the first map on the site and of the others on a location', async () => {
    const { state, sites } = await open()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    await state.savePlan({ file_id: 7 })
    expect(sites.setFloorPlan).toHaveBeenCalledWith(1, { file_id: 7 })
    state.showMap('map 2')
    expect(state.planSaved).toBeNull()
    await state.savePlan({ file_id: 8 })
    expect(useInventoryStore().setZoneFloorPlan).toHaveBeenCalledWith(2, { file_id: 8 })
  })

  it('saves an uploaded image on the map it was chosen for, also when another is opened meanwhile', async () => {
    globalThis.Image = class { set src(value) { this.naturalWidth = 2; this.naturalHeight = 1; setTimeout(() => this.onload?.(), 0) } }
    URL.createObjectURL = vi.fn(() => 'blob:plan')
    URL.revokeObjectURL = vi.fn()
    const { state, sites } = await open()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    let sent
    sites.uploadFloorPlanImage = vi.fn(() => new Promise((resolve) => { sent = resolve }))
    const upload = state.onPlanFile(new File(['x'], 'plan.png', { type: 'image/png' }))
    state.showMap('map 2')
    sent({ id: 55 })
    await upload
    expect(sites.setFloorPlan).toHaveBeenCalledWith(1, expect.objectContaining({ file_id: 55 }))
    expect(useInventoryStore().setZoneFloorPlan).not.toHaveBeenCalled()
  })

  it('does not show or change the image of another address on a map with nothing saved on it', async () => {
    const { state, sites } = await open()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const store = useInventoryStore()
    sites.sites = [{ ...sites.sites[0], floor_plan: { file_id: 7 } }]
    store.zones = [...store.zones, zone(-5, at('Nygatan 3', { name: 'Offline' }))]
    await flush()
    expect(state.planSaved).toEqual({ file_id: 7 })
    state.selectZone(-5)
    await flush()
    expect(state.area.roots.map(z => z.id)).toEqual([-5])
    expect(state.planSaved).toBeNull()
    await state.savePlan(null)
    expect(sites.setFloorPlan).not.toHaveBeenCalled()
  })

  it('keeps a new location on the map when it is taken out of its parent', async () => {
    const { state } = await open()
    state.showMap('map 2')
    state.toggleEdit()
    state.startDraw('rack')
    state.onEditDrag({ phase: 'start', id: 'draw', point: { x: 500, y: 400, z: 0 } })
    state.onEditDrag({ phase: 'end', id: 'draw', point: { x: 500, y: 400, z: 0 } })
    await flush()
    const id = state.selectedZoneId
    expect(state.draft.get(id).parent_id).toBe(2)
    state.onUpdateNew({ parent_id: null })
    await flush()
    expect(state.draft.get(id)).toMatchObject({ parent_id: null, address_line1: 'Hamnvägen 5' })
    expect(shown(state)).toContain(id)
  })
})

describe('Warehouse3DTab with several floors', () => {
  const extra = (store) => {
    store.zones = [
      zone(1, { name: 'Hall', zone_type: 'warehouse', map_width: 2000, map_depth: 1000, map_height: 700 }),
      zone(2, { name: 'Upper', zone_type: 'floor', parent_id: 1, pos_z: 300, map_width: 1000, map_depth: 1000, map_height: 280 }),
      zone(3, { name: 'Ground rack', parent_id: 1, pos_x: 100, pos_y: 100 }),
      zone(4, { name: 'Upper rack', parent_id: 2, pos_x: 100, pos_y: 100, pos_z: 300 }),
    ]
    store.devices = []
    store.saveZoneLayoutBatch = vi.fn(async () => ({ created: [] }))
    store.setZoneFloorPlan = vi.fn(async () => ({}))
  }
  const open = async () => {
    const el = await mountTab({}, { role: 'admin', extra })
    const { useSitesStore } = await import('../../src/stores/sites')
    useSitesStore().sites = [{ id: 1, name: 'Main', is_default: true, floor_plan: { file_id: 3 } }]
    useSitesStore().setFloorPlan = vi.fn(async () => ({}))
    return { el, state: tabRef.value.$.setupState }
  }
  const click = (state, type, x, y) => {
    state.startDraw(type)
    state.onEditDrag({ phase: 'start', id: 'draw', point: { x, y, z: 0 } })
    state.onEditDrag({ phase: 'end', id: 'draw', point: { x, y, z: 0 } })
  }

  it('offers the floors, and goes to the floor of what is picked', async () => {
    const { el, state } = await open()
    expect(el.querySelector('[data-test="floor-select"]')).not.toBeNull()
    expect(state.level).toBeNull()
    state.showLevel('ground')
    state.selectZone(4)
    expect(state.level.key).toBe('2')
    state.selectZone(1)
    expect(state.level.key).toBe('2') // the building is on every floor
    state.selectZone(4)
    state.showLevel('ground')
    expect(state.selectedZoneId).toBeNull()
  })

  it('draws on the floor that is shown, and not where it is open', async () => {
    const { state } = await open()
    state.toggleEdit()
    state.showLevel('2')
    expect(state.drawZ).toBe(300)
    click(state, 'rack', 800, 800)
    expect(state.draft.get(state.selectedZoneId)).toMatchObject({ parent_id: 2, pos_z: 300 })
    const before = state.changeCount
    click(state, 'rack', 1700, 800)
    expect(state.changeCount).toBe(before)
    state.stopDraw()
    state.showLevel(null)
    click(state, 'rack', 800, 200) // all floors: on the ground
    expect(state.draft.get(state.selectedZoneId)).toMatchObject({ parent_id: 1, pos_z: 0 })
  })

  it('adds a floor over the building with one click and shows it', async () => {
    const { state } = await open()
    state.toggleEdit()
    state.showLevel('ground')
    click(state, 'floor', 1500, 500)
    expect(state.draft.get(state.selectedZoneId)).toMatchObject({ zone_type: 'floor', parent_id: 1, pos_z: 600, map_width: 2000 })
    expect(state.level.floors[0].id).toBe(state.selectedZoneId)
    state.onRemoveNew()
    expect(state.level).toBeNull()
  })

  it('draws an outline of a floor in the building', async () => {
    const { state } = await open()
    state.toggleEdit()
    state.showLevel('2')
    state.startDraw('floor', 'poly')
    for (const [x, y] of [[1100, 100], [1900, 100], [1900, 900]]) state.onEditDrag({ phase: 'end', id: 'sketch', point: { x, y, z: 300 } })
    state.finishSketch()
    expect(state.draft.get(state.selectedZoneId)).toMatchObject({ zone_type: 'floor', parent_id: 1, pos_z: 300, pos_x: 1100 })
    expect(state.draft.get(state.selectedZoneId).map_shape.outline).toHaveLength(3)
  })

  it('still shows a new floor once it is saved', async () => {
    const { state } = await open()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const store = useInventoryStore()
    state.toggleEdit()
    state.showLevel('ground')
    click(state, 'floor', 1500, 500)
    store.saveZoneLayoutBatch = vi.fn(async ({ create }) => {
      store.zones = [...store.zones, { ...create[0], id: 50, parent_id: 1 }]
      return { created: [{ temp_id: create[0].temp_id, id: 50 }] }
    })
    expect(await state.saveLayout()).toBe(true)
    expect(state.level.key).toBe('50')
  })

  it('imports rooms onto the floor that is shown', async () => {
    const { state } = await open()
    state.toggleEdit()
    state.showLevel('2')
    const square = x => ({ points: [[x, 200], [x + 200, 200], [x + 200, 400], [x, 400]].map(([px, y]) => ({ x: px, y })) })
    state.onDxfImport([square(400), square(1500)])
    expect([...state.draft.values()].map(z => [z.parent_id, z.pos_z])).toEqual([[2, 300]])
  })

  it('puts a new location at the height of what it is in, and of its type', async () => {
    const { state } = await open()
    state.toggleEdit()
    state.showLevel('2')
    click(state, 'rack', 700, 700)
    await flush()
    const id = state.selectedZoneId
    const now = () => { const { parent_id, pos_z, map_height } = state.draft.get(id); return [parent_id, pos_z, map_height] }
    expect(now()).toEqual([2, 300, 200])
    state.onAddLevels(2)
    state.selectZone(id)
    state.onUpdateNew({ parent_id: 1 })
    expect(now()).toEqual([1, 0, 200])
    expect(Math.min(...[...state.draft.values()].filter(z => z.parent_id === id).map(z => z.pos_z))).toBeLessThan(100) // the shelves too
    // As high in the new parent as in the old one.
    state.onPatch({ pos_z: 50 })
    state.onUpdateNew({ parent_id: 2 })
    expect(now()).toEqual([2, 350, 200])
    state.onUpdateNew({ parent_id: 1 })
    expect(now()).toEqual([1, 50, 200])
    state.onUpdateNew({ zone_type: 'floor' })
    expect(now()[1]).toBe(600)
    state.onUpdateNew({ zone_type: 'stairs' })
    expect(now()).toEqual([1, 0, 300])
    state.onUpdateNew({ zone_type: 'rack' })
    expect(now()).toEqual([1, 0, 200])
  })

  it('keeps the reference image of an upper floor on that floor', async () => {
    const { state } = await open()
    const { useInventoryStore } = await import('../../src/stores/inventory')
    expect(state.planSaved).toEqual({ file_id: 3 })
    state.showLevel('2')
    expect(state.planSaved).toBeNull()
    await state.savePlan({ file_id: 8 })
    expect(useInventoryStore().setZoneFloorPlan).toHaveBeenCalledWith(2, { file_id: 8 })
  })
})

describe('stock counted by quantity', () => {
  const levels = [{ product_id: 2, zone_id: 3, on_hand: 40 }, { product_id: 2, zone_id: 2, on_hand: 6 }]
  const extra = (store) => {
    store.zones = [zone(1), zone(2, { pos_x: 300 }), zone(3, { parent_id: 1, zone_type: 'shelf', map_height: 3 })]
    store.devices = []
    store.stockLevels = levels
  }

  it('is listed for the chosen location, and is selected in the list and in the view alike', async () => {
    const { api } = await import('../../src/boot/axios')
    api.get.mockImplementation(async url => ({ data: url.endsWith('/stock-levels') ? levels : [] }))
    const el = await mountTab({}, { extra })
    const state = tabRef.value.$.setupState
    state.selectZone(1)
    await flush()
    const row = el.querySelector('[data-test="stock-2-3"]')
    expect(row.textContent).toContain('Cable')
    expect(row.textContent).toContain('Zone 3')
    expect(row.textContent).toContain('40')
    expect(el.querySelector('[data-test="stock-2-2"]')).toBeNull()
    expect(el.querySelector('[data-test="tab-devices"]').textContent).toContain('Contents (1)')
    row.click()
    await flush()
    expect([state.selectedZoneId, state.selectedStockKeys]).toEqual([1, ['2-3']])
    expect(row.classList.contains('warehouse-3d-tab__active')).toBe(true)
    row.click()
    expect(state.selectedStockKeys).toEqual([])
    state.side = 'check'
    state.onPick({ zoneId: 2, deviceIds: [], itemId: 'stock-2-2' })
    expect([state.selectedZoneId, state.side, state.selectedStockKeys]).toEqual([2, 'devices', ['2-2']])
    state.selectZone(1)
    expect(state.selectedStockKeys).toEqual([])
    api.get.mockReset()
  })

  it('is moved to another location, all of it or some', async () => {
    const { api } = await import('../../src/boot/axios')
    api.get.mockImplementation(async url => ({ data: url.endsWith('/stock-levels') ? levels : [] }))
    const el = await mountTab({}, { role: 'warehouse', extra })
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const store = useInventoryStore()
    store.moveBulkStock = vi.fn(async () => ({}))
    const state = tabRef.value.$.setupState
    state.selectZone(1)
    await flush()
    expect(el.querySelector('[data-test="stock-move"]')).toBeNull()
    el.querySelector('[data-test="stock-2-3"]').click()
    await flush()
    el.querySelector('[data-test="stock-move"]').click()
    await flush()
    const dialog = document.querySelector('[data-test="stock-move-dialog"]')
    const confirm = () => document.querySelector('[data-test="stock-move-confirm"]')
    expect(dialog.textContent).toContain('Cable')
    expect(confirm().disabled).toBe(true)
    const { default: MoveStockDialog } = await import('../../src/components/MoveStockDialog.vue')
    const find = (vnode) => {
      if (vnode?.component?.type === MoveStockDialog) return vnode.component.setupState
      const kids = [vnode?.component?.subTree, ...(Array.isArray(vnode?.children) ? vnode.children : [])].filter(Boolean)
      for (const kid of kids) { const hit = find(kid); if (hit) return hit }
      return null
    }
    const form = find(tabRef.value.$.subTree)
    expect(form.quantity).toBe(40)
    expect(form.places.map(option => option.value)).not.toContain(3)
    form.target = 2
    form.quantity = 41
    await flush()
    expect(confirm().disabled).toBe(true)
    form.quantity = 15
    await flush()
    confirm().click()
    await flush()
    expect(store.moveBulkStock).toHaveBeenCalledWith(2, { from_zone_id: 3, to_zone_id: 2, quantity: 15 })
    expect(state.selectedStockKeys).toEqual([])
    api.get.mockReset()
  })

  it('is placed by hand, at once or as part of the layout draft', async () => {
    const { api } = await import('../../src/boot/axios')
    api.get.mockImplementation(async url => ({ data: url.endsWith('/stock-levels') ? levels : [] }))
    api.put.mockImplementation(async (url, data) => ({ data: { product_id: 2, on_hand: 6, map_x: null, map_y: null, map_rotation: null, ...data } }))
    const el = await mountTab({}, { role: 'admin', extra })
    const { useInventoryStore } = await import('../../src/stores/inventory')
    const store = useInventoryStore()
    store.updateDevice = vi.fn()
    const state = tabRef.value.$.setupState
    state.selectZone(2)
    await flush()
    el.querySelector('[data-test="stock-2-2"]').click()
    await flush()
    expect(el.querySelector('[data-test="position-editor"]').textContent).toContain('Cable')
    el.querySelector('[data-test="rotate-right"]').click()
    await flush()
    const url = '/api/v1/inventory/products/2/stock/position'
    expect(api.put).toHaveBeenLastCalledWith(url, { zone_id: 2, map_x: 0, map_y: 0, map_rotation: 15 })
    expect(store.stockLevels.find(level => level.zone_id === 2).map_rotation).toBe(15)

    api.put.mockClear()
    state.toggleEdit()
    state.onPick({ zoneId: 2, deviceIds: [], itemId: 'stock-2-2' })
    await flush()
    expect(el.querySelector('[data-test="stacking"]')).toBeNull()
    expect(state.editHandles.map(handle => handle.kind)).toEqual(['rotate'])
    state.onEditDrag({ phase: 'start', id: 'body', point: { x: 0, y: 0, z: 0 } })
    state.onEditDrag({ phase: 'move', id: 'body', point: { x: 20, y: -10, z: 0 } })
    state.onEditDrag({ phase: 'end', id: 'body', point: { x: 20, y: -10, z: 0 } })
    await flush()
    expect(api.put).not.toHaveBeenCalled()
    expect(state.viewStock.find(level => level.id === '2-2')).toMatchObject({ map_x: 20, map_y: -10 })
    expect(state.changeCount).toBe(1)
    await state.saveLayout()
    expect(api.put).toHaveBeenCalledWith(url, { zone_id: 2, map_x: 20, map_y: -10 })
    expect(store.updateDevice).not.toHaveBeenCalled()
    expect(state.draft.size).toBe(0)
    api.get.mockReset()
    api.put.mockReset()
  })
})

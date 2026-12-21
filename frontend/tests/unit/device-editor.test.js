import { describe, expect, it } from 'vitest'
import {
  itemsStandingOn, applyDevicePatch, deviceChangesFrom, deviceHandles, deviceKey, dragDevice, isDeviceKey, liftDevice, mergeDevices, restOn, rotateDevice, screenNudge, supportAt,
} from '../../src/utils/device-editor'

const devices = [{ id: 1, map_x: 10, map_y: 0, map_rotation: null }, { id: 2 }]
const item = (id, over = {}) => ({ id: `device-${id}`, kind: 'device', deviceIds: [id], x: 100, y: 100, z: 0, w: 60, d: 40, h: 30, rotation: 0, ...over })

describe('the draft', () => {
  it('lays device edits over the saved devices and ignores them for zones', () => {
    const draft = new Map([[deviceKey(1), { map_x: 55 }], [7, { pos_x: 1 }]])
    expect(mergeDevices(devices, draft)[0]).toMatchObject({ id: 1, map_x: 55, map_y: 0 })
    expect(mergeDevices(devices, draft)[1]).toEqual({ id: 2 })
    expect(isDeviceKey(deviceKey(3))).toBe(true)
    expect(isDeviceKey(7)).toBe(false)
  })
  it('adds patches to one entry and drops an entry that is back to what is saved', () => {
    let draft = applyDevicePatch(devices, new Map(), 1, { map_x: 55 })
    draft = applyDevicePatch(devices, draft, 1, { map_y: 20 })
    expect(draft.get(deviceKey(1))).toEqual({ map_x: 55, map_y: 20 })
    draft = applyDevicePatch(devices, draft, 1, { map_x: 10, map_y: 0 })
    expect(draft.size).toBe(0)
  })
  it('lists the updates to send, only the fields that differ', () => {
    const draft = new Map([[deviceKey(1), { map_x: 10, map_y: 5, map_z: 20, map_on_device_id: 2 }], [deviceKey(2), { map_x: null }]])
    expect(deviceChangesFrom(devices, draft)).toEqual([{ id: 1, payload: { map_y: 5, map_z: 20, map_on_device_id: 2 } }])
  })
})

describe('moving, turning, lifting and stacking', () => {
  it('drags from where it was, snapped to the grid', () => {
    expect(dragDevice({ x: 20, y: -10 }, { x: 100, y: 100 }, { x: 143, y: 87 })).toEqual({ map_x: 65, map_y: -25 })
  })
  it('turns towards the pointer in steps, straight ahead being no turn', () => {
    const it1 = item(1)
    expect(rotateDevice(it1, { x: 130, y: 0 })).toEqual({ map_rotation: 0 })
    expect(rotateDevice(it1, { x: 400, y: 120 })).toEqual({ map_rotation: 90 })
    expect(rotateDevice(it1, { x: 130, y: 400 })).toEqual({ map_rotation: 180 })
    expect(rotateDevice(it1, { x: 0, y: 120 })).toEqual({ map_rotation: 270 })
    expect(rotateDevice(it1, { x: 330, y: -80 })).toEqual({ map_rotation: 45 })
  })
  it('lifts so that the top follows the pointer, counted from what it rests on, never below it', () => {
    expect(liftDevice(item(1), 0, { z: 100 })).toEqual({ map_z: 70 })
    expect(liftDevice(item(1), 50, { z: 100 })).toEqual({ map_z: 20 })
    expect(liftDevice(item(1), 50, { z: 60 })).toEqual({ map_z: 0 })
  })
  it('finds the highest thing under a point, ignoring a bin fill', () => {
    const low = item(2)
    const high = item(3, { z: 30 })
    const fill = item(4, { kind: 'fill', h: 500 })
    expect(supportAt([low, high, fill], { x: 120, y: 120 })).toBe(high)
    expect(supportAt([low], { x: 500, y: 500 })).toBeNull()
  })
  it('stacks on the support or lets go of it', () => {
    expect(restOn(item(2), {})).toEqual({ map_on_device_id: 2, map_z: 0 })
    expect(restOn(null, { map_on_device_id: 2 })).toEqual({ map_on_device_id: null, map_z: 0 })
    expect(restOn(null, {})).toEqual({})
  })
  it('puts the handles in front of the device (turned with it) and on its top', () => {
    const handles = deviceHandles(item(1, { rotation: 90 }))
    expect(handles.find(h => h.id === 'top')).toMatchObject({ x: 130, y: 120, z: 30 })
    const rot = handles.find(h => h.id === 'rot')
    expect(rot.x).toBeCloseTo(130 + 60, 5)
    expect(rot.y).toBeCloseTo(120, 5)
  })
})

describe('arrows that go the way they point on screen', () => {
  // The plan's X runs right and Y runs down on screen (a top-down view from the front).
  const front = { x: [1, 0], y: [0, 1] }
  it('follows the plan when it is not told where the camera is', () => {
    expect(screenNudge('up', null)).toEqual([0, -1])
    expect(screenNudge('right', null)).toEqual([1, 0])
  })
  it('is the plan direction when the camera looks from the front', () => {
    expect(['left', 'right', 'up', 'down'].map(w => screenNudge(w, front))).toEqual([[-1, 0], [1, 0], [0, -1], [0, 1]])
  })
  it('turns with the camera: from the side, up on screen is along X', () => {
    const orbited = { x: [0, -1], y: [1, 0] } // plan X now runs up the screen, Y to the right
    expect(screenNudge('up', orbited)).toEqual([1, 0])
    expect(screenNudge('right', orbited)).toEqual([0, 1])
    expect(screenNudge('down', orbited)).toEqual([-1, 0])
    expect(screenNudge('left', orbited)).toEqual([0, -1])
  })
  it('turns with the location too', () => {
    // A location turned a quarter: its own X axis runs down the plan's Y.
    expect(screenNudge('right', front, 90)).toEqual([0, -1]) // local -y points to plan +x
    expect(screenNudge('down', front, 90)).toEqual([1, 0])
  })
})

describe('what stands on a device, at any level', () => {
  it('finds the items stacked on it directly and through others', () => {
    const items = [
      { id: 'a', deviceIds: [1], supportId: null },
      { id: 'b', deviceIds: [2], supportId: 1 },
      { id: 'c', deviceIds: [3, 4], supportId: 2 },
      { id: 'd', deviceIds: [5], supportId: 4 },
      { id: 'e', deviceIds: [6], supportId: null },
    ]
    expect([...itemsStandingOn(items, 1)].sort()).toEqual(['b', 'c', 'd'])
    expect([...itemsStandingOn(items, 6)]).toEqual([])
  })
})

// Placing devices in the 3D layout editor: drag a device along the floor, turn it, lift it, stack it
// on another. Pure; the tab passes in what the scene drew and the pointer. Edits live in the same
// draft as the layout edits (under the key `device:<id>`) so they share undo, Save and the leave
// prompt; a device edit is a patch of map_x, map_y (cm from the middle of the location), map_rotation,
// map_z (cm raised) and map_on_device_id (the device it stands on).

import { snap } from './layout-editor'

export const DEVICE_FIELDS = ['map_x', 'map_y', 'map_rotation', 'map_z', 'map_on_device_id']
export const DEVICE_GRID_CM = 5
export const DEVICE_ROTATE_SNAP = 15
const HANDLE_REACH_CM = 40

export const deviceKey = id => `device:${id}`
export const isDeviceKey = key => typeof key === 'string' && key.startsWith('device:')
// A pile of units counted by quantity is edited in the same way, under its stockKey() instead of a device id.
export const isPileId = id => typeof id === 'string'
export const deviceIdOf = (key) => {
  const id = String(key).slice(7)
  return Number.isNaN(Number(id)) ? id : Number(id)
}

// The devices as the editor sees them: saved values with the draft laid over them.
export function mergeDevices(devices, draft) {
  if (!draft || ![...draft.keys()].some(isDeviceKey)) return devices
  return devices.map(device => (draft.has(deviceKey(device.id)) ? { ...device, ...draft.get(deviceKey(device.id)) } : device))
}

// Adds a patch to a device's draft entry; an entry that ends up equal to what is saved is dropped.
export function applyDevicePatch(devices, draft, id, patch) {
  const next = new Map(draft)
  const entry = { ...(next.get(deviceKey(id)) || {}), ...patch }
  const saved = devices.find(device => device.id === id) || {}
  for (const field of Object.keys(entry)) if ((entry[field] ?? null) === (saved[field] ?? null)) delete entry[field]
  if (Object.keys(entry).length) next.set(deviceKey(id), entry)
  else next.delete(deviceKey(id))
  return next
}

// The updates to send: for each edited device the fields that differ from what is saved.
export function deviceChangesFrom(devices, draft) {
  const byId = new Map(devices.map(device => [device.id, device]))
  const out = []
  for (const [key, patch] of draft) {
    if (!isDeviceKey(key)) continue
    const id = deviceIdOf(key)
    const saved = byId.get(id) || {}
    const payload = {}
    for (const field of DEVICE_FIELDS) if (field in patch && (patch[field] ?? null) !== (saved[field] ?? null)) payload[field] = patch[field] ?? null
    if (Object.keys(payload).length) out.push({ id, payload })
  }
  return out
}

const centreOf = item => ({ x: item.x + item.w / 2, y: item.y + item.d / 2 })

// Where the drag handles of a drawn device stand (plan coordinates): the turn handle in front of
// it, the lift handle on its top.
export function deviceHandles(item) {
  const c = centreOf(item)
  const a = ((item.rotation || 0) * Math.PI) / 180
  const reach = item.d / 2 + HANDLE_REACH_CM
  return [
    { id: 'top', kind: 'height', x: c.x, y: c.y, z: item.z + item.h },
    { id: 'rot', kind: 'rotate', x: c.x + reach * Math.sin(a), y: c.y - reach * Math.cos(a), z: item.z },
  ]
}

// The new map_x and map_y when the device is dragged from `start` to `point` (plan coordinates), from
// where it was when the drag began (`base`: { x, y } offsets from the middle of the location).
export function dragDevice(base, start, point, { grid = DEVICE_GRID_CM } = {}) {
  return {
    map_x: Math.round(snap(base.x + (point.x - start.x), grid)),
    map_y: Math.round(snap(base.y + (point.y - start.y), grid)),
  }
}

// The turn when the turn handle is dragged to `point`: straight in front of the device is no turn.
export function rotateDevice(item, point, { step = DEVICE_ROTATE_SNAP } = {}) {
  const c = centreOf(item)
  const degrees = (Math.atan2(point.y - c.y, point.x - c.x) * 180) / Math.PI + 90
  return { map_rotation: ((Math.round(snap(degrees, step)) % 360) + 360) % 360 }
}

// The raise when the lift handle is dragged to `point`: the top of the device follows the pointer,
// and the raise is counted from what it stands on (`restZ`: the floor, or the top of the support).
export function liftDevice(item, restZ, point, { grid = DEVICE_GRID_CM } = {}) {
  return { map_z: Math.max(0, Math.round(snap(point.z - item.h - restZ, grid))) }
}

// Where a device would rest if dropped at `centre` (plan point): the highest drawn item in the same
// location that is under that point. `others` are the items of that location except the device.
export function supportAt(others, centre) {
  let best = null
  for (const item of others) {
    if (item.kind === 'fill' || item.stock) continue // nothing is stacked on units without devices
    if (centre.x < item.x || centre.x > item.x + item.w || centre.y < item.y || centre.y > item.y + item.d) continue
    if (!best || item.z + item.h > best.z + best.h) best = item
  }
  return best
}

// The device id a support item stands for (a group is a pile of the same product: its first one).
export const supportIdOf = item => item.deviceIds[0]

// The patch for a device whose centre is now at `centre`, resting on `support` (an item) or the floor.
// Dropping on something stacks on it (no extra raise); dropping on the floor lets go of it.
export function restOn(support, current) {
  if (support) return { map_on_device_id: supportIdOf(support), map_z: 0 }
  return current?.map_on_device_id != null ? { map_on_device_id: null, map_z: 0 } : {}
}

// Which way an arrow button moves a device so that it goes that way on the screen: the nearest of
// the four directions along the location's own axes (a device's map_x/map_y are in the location's
// frame, turned with it). `axes` is where the plan's X and Y run on screen now (unit steps right
// and down, as the compass shows them); without it the arrows follow the plan, as they always did.
const SCREEN_WAY = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] }
export function screenNudge(way, axes, rotationDeg = 0) {
  const wanted = SCREEN_WAY[way]
  if (!wanted) return [0, 0]
  if (!axes?.x || !axes?.y) return { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] }[way]
  const r = (rotationDeg * Math.PI) / 180
  const onScreen = ([px, py]) => [px * axes.x[0] + py * axes.y[0], px * axes.x[1] + py * axes.y[1]]
  const localX = onScreen([Math.cos(r), Math.sin(r)])
  const localY = onScreen([-Math.sin(r), Math.cos(r)])
  const options = [[[1, 0], localX], [[-1, 0], [-localX[0], -localX[1]]], [[0, 1], localY], [[0, -1], [-localY[0], -localY[1]]]]
  let best = options[0]
  for (const option of options) if (option[1][0] * wanted[0] + option[1][1] * wanted[1] > best[1][0] * wanted[0] + best[1][1] * wanted[1]) best = option
  return best[0]
}

// The ids of the scene items standing on a device, however many levels up (a case on a case on
// it), so it is never offered a place on top of what it carries.
export function itemsStandingOn(items, deviceId) {
  const devices = new Set([deviceId])
  const found = new Set()
  let grew = true
  while (grew) {
    grew = false
    for (const item of items) {
      if (found.has(item.id) || !devices.has(item.supportId)) continue
      found.add(item.id)
      for (const id of item.deviceIds || []) devices.add(id)
      grew = true
    }
  }
  return found
}

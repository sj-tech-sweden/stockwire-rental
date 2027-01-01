import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '../boot/axios'
import {
  cacheSnapshot,
  changeHeaders,
  isOnline,
  newChangeId,
  queueMutation,
  readSnapshot,
} from '../services/offline/orbitSync'
import {
  addQueuedHomeLoad,
  addQueuedPrepack,
  changeVehicleInView,
  withoutItems,
} from '../utils/prepacking'
import { useModulesStore } from './modules'
import { useRoutePlannerStore } from './routePlanner'

const PACKING = '/api/v1/warehouse/packing'
const UNPACK = '/api/v1/warehouse/unpack'
const VEHICLES_KEY = 'sw_loading_vehicles'

// What a page can follow for a job. Each view is cached, so it can be read without a connection.
const VIEW_URLS = {
  prepacked: id => `${PACKING}/jobs/${id}/prepacked`,
  loads: id => `${PACKING}/jobs/${id}/loads`,
  transport: id => `/api/v1/route-planner/jobs/${id}/transport`,
}

function readChosen() {
  try {
    return JSON.parse(window.localStorage.getItem(VEHICLES_KEY)) || {}
  } catch {
    return {}
  }
}

/** Packing in two steps: what is prepacked, in which vehicle things are, and what is to be unpacked. */
export const usePrepackingStore = defineStore('prepacking', () => {
  const modulesStore = useModulesStore()
  const views = ref({ prepacked: {}, loads: {}, transport: {} })
  const followers = new Map()
  const toUnpack = ref([])
  let unpackLoaded = false
  // Vehicles are managed in the route planner, so they go with it when that is turned off.
  const vehiclesOn = computed(() => modulesStore.isOn('routes'))

  const prepacked = computed(() => views.value.prepacked)
  const loads = computed(() => views.value.loads)
  const transport = computed(() => views.value.transport)

  function setInMemory(kind, id, view) {
    views.value = { ...views.value, [kind]: { ...views.value[kind], [id]: view } }
  }

  async function setView(kind, jobId, view) {
    const id = Number(jobId)
    setInMemory(kind, id, view)
    await cacheSnapshot(`prepacking.${kind}.${id}`, view)
  }

  // Never an error for the page: offline or failed, it keeps what it had.
  async function refresh(kind, jobId) {
    const id = Number(jobId)
    if (!id || (kind === 'transport' && !vehiclesOn.value)) return
    if (isOnline()) {
      try {
        const { data } = await api.get(VIEW_URLS[kind](id))
        await setView(kind, id, data)
        return
      } catch {
        // Fall through to the cached view below.
      }
    }
    if (views.value[kind][id]) return
    const cached = await readSnapshot(`prepacking.${kind}.${id}`)
    if (cached && !views.value[kind][id]) setInMemory(kind, id, cached)
  }

  // Keep a view fresh while a page shows it. Returns the function that stops it.
  function follow(kind, jobId) {
    const id = Number(jobId)
    if (!id) return () => {}
    const key = `${kind}:${id}`
    followers.set(key, (followers.get(key) || 0) + 1)
    void refresh(kind, id)
    let released = false
    return () => {
      if (released) return
      released = true
      const left = followers.get(key) - 1
      if (left > 0) followers.set(key, left)
      else followers.delete(key)
    }
  }

  // What pages show, for one job or for all of them, or only one kind of view.
  async function refreshFollowed({ jobId = null, kind: only = null } = {}) {
    await Promise.all([...followers.keys()].map(key => {
      const [kind, id] = key.split(':')
      if ((jobId && Number(id) !== Number(jobId)) || (only && kind !== only)) return null
      return refresh(kind, id)
    }))
  }

  // Send a change, or keep it until there is a connection. `optimistic` shows it right away then.
  async function send({ method, url, data }, { onSaved, optimistic }) {
    const id = newChangeId()
    if (isOnline()) {
      try {
        const response = await api.request({ method, url, data, headers: changeHeaders(id) })
        await onSaved(response.data)
        return { queued: false }
      } catch (error) {
        if (error?.response) throw error
      }
    }
    await queueMutation({ id, method, url, data, conflictPolicy: 'guarded' })
    await optimistic()
    return { queued: true }
  }

  function undo(jobId, itemIds) {
    return send({ method: 'post', url: `${VIEW_URLS.prepacked(jobId)}/undo`, data: { item_ids: itemIds } }, {
      onSaved: view => setView('prepacked', jobId, view),
      optimistic: () => setView('prepacked', jobId, withoutItems(views.value.prepacked[jobId], itemIds)),
    })
  }

  function setWaitingPlace(jobId, itemId, zoneId, place = null) {
    return send({ method: 'put', url: `${VIEW_URLS.prepacked(jobId)}/${itemId}/place`, data: { zone_id: zoneId } }, {
      onSaved: view => setView('prepacked', jobId, view),
      optimistic: () => {
        const view = views.value.prepacked[jobId]
        const lines = view.lines.map(line => (line.id === itemId ? { ...line, waiting_zone_id: zoneId, waiting_place: place } : line))
        return setView('prepacked', jobId, { ...view, lines })
      },
    })
  }

  // See VehicleChangeRequest in the backend.
  function changeVehicle(jobId, payload) {
    return send({ method: 'post', url: VIEW_URLS.loads(jobId), data: payload }, {
      onSaved: async view => {
        await setView('loads', jobId, view)
        await refreshFollowed({ jobId, kind: 'transport' })
      },
      optimistic: () => setView('loads', jobId, changeVehicleInView(views.value.loads[jobId], payload)),
    })
  }

  // A scan that is saved offline shows right away. `mode` is that of the packing session.
  async function noteQueuedScan(jobId, mode, payload) {
    const id = Number(jobId)
    if (!id) return
    if (mode === 'load_home') {
      if (!views.value.loads[id]) await refresh('loads', id)
      const view = views.value.loads[id]
      if (view) await setView('loads', id, addQueuedHomeLoad(view, payload))
      return
    }
    if (!views.value.prepacked[id]) await refresh('prepacked', id)
    const view = views.value.prepacked[id]
    if (mode === 'prepack') {
      await setView('prepacked', id, addQueuedPrepack(view, payload))
      return
    }
    // Loaded: it is no longer among what is left to load.
    const line = view?.lines.find(item => item.asset_tag === payload.scan_code)
    if (line) await setView('prepacked', id, withoutItems(view, [line.id]))
  }

  // ---- The vehicle this device is loading ----

  // The vehicles to choose from. Without a connection, the ones of the last time are fine.
  async function loadVehicles() {
    const routePlanner = useRoutePlannerStore()
    if (routePlanner.vehicles.length) return
    try {
      await routePlanner.fetchVehicles()
      await cacheSnapshot('prepacking.vehicles', routePlanner.vehicles)
    } catch {
      const cached = await readSnapshot('prepacking.vehicles')
      if (cached && !routePlanner.vehicles.length) routePlanner.vehicles = cached
    }
  }

  const chosen = ref(readChosen())
  const chosenKey = (jobId, direction) => `${jobId}:${direction}`

  function chooseVehicle(jobId, direction, vehicleId) {
    chosen.value = { ...chosen.value, [chosenKey(jobId, direction)]: vehicleId ?? 0 }
    window.localStorage.setItem(VEHICLES_KEY, JSON.stringify(chosen.value))
  }

  function plannedVehicles(jobId, direction) {
    return (views.value.transport[jobId]?.[direction] || []).filter(row => row.planned)
  }

  // What was chosen here, else the vehicle that is planned when there is only one. Null is no vehicle.
  function vehicleFor(jobId, direction) {
    if (!vehiclesOn.value || !jobId) return null
    const choice = chosen.value[chosenKey(jobId, direction)]
    if (choice !== undefined) return choice || null
    const planned = plannedVehicles(jobId, direction)
    return planned.length === 1 ? planned[0].vehicle_id : null
  }

  // What a scan sends along, for a session of the given mode.
  function vehicleFields(jobId, mode) {
    const direction = { pack: 'out', load_home: 'home' }[mode]
    const vehicleId = direction ? vehicleFor(jobId, direction) : null
    return vehicleId ? { vehicle_id: vehicleId } : {}
  }

  // ---- Unpacking ----

  async function setToUnpack(list) {
    toUnpack.value = list
    unpackLoaded = true
    await cacheSnapshot('prepacking.toUnpack', list)
  }

  async function fetchToUnpack() {
    if (isOnline()) {
      try {
        const { data } = await api.get(UNPACK)
        await setToUnpack(data)
        return
      } catch {
        // Fall through to the cached list below.
      }
    }
    if (!unpackLoaded) toUnpack.value = (await readSnapshot('prepacking.toUnpack')) || []
  }

  // Only where the list was read before, as in the menu.
  async function refreshToUnpack() {
    if (unpackLoaded) await fetchToUnpack()
  }

  function withoutUnpacked(ids) {
    return toUnpack.value
      .map(group => ({ ...group, lines: group.lines.filter(line => !ids.has(line.id)) }))
      .filter(group => group.lines.length)
  }

  function unpack(itemIds, zoneId = null) {
    return send({ method: 'post', url: UNPACK, data: { item_ids: itemIds, zone_id: zoneId } }, {
      onSaved: setToUnpack,
      optimistic: () => setToUnpack(withoutUnpacked(new Set(itemIds))),
    })
  }

  // Returns the answer of the server, or what is known here when the scan is saved offline.
  async function scanUnpacked(code) {
    let answer = null
    const { queued } = await send({ method: 'post', url: `${UNPACK}/scan`, data: { scan_code: code } }, {
      onSaved: async data => {
        answer = data
        await fetchToUnpack()
      },
      optimistic: async () => {
        const lines = toUnpack.value.filter(group => group.case_tag === code).flatMap(group => group.lines)
        const line = toUnpack.value.flatMap(group => group.lines).find(item => item.asset_tag === code)
        await setToUnpack(withoutUnpacked(new Set([...lines, line].filter(Boolean).map(item => item.id))))
        answer = {
          message_code: line?.place ? 'unpacked_to' : 'unpacked_no_place',
          message_params: { device: code, place: line?.place || '' },
          known: Boolean(line || lines.length),
        }
      },
    })
    return { queued, answer }
  }

  return {
    prepacked,
    loads,
    transport,
    toUnpack,
    vehiclesOn,
    refresh,
    follow,
    refreshFollowed,
    undo,
    setWaitingPlace,
    changeVehicle,
    noteQueuedScan,
    loadVehicles,
    chooseVehicle,
    plannedVehicles,
    vehicleFor,
    vehicleFields,
    fetchToUnpack,
    refreshToUnpack,
    unpack,
    scanUnpacked,
  }
})

import { defineStore } from 'pinia'
import { Notify } from 'quasar'
import { reactive, ref } from 'vue'

import { api } from '../boot/axios'
import { getApiBaseUrl } from '../utils/runtime-config'
import {
  cacheSnapshot,
  isOnline,
  queueMutation,
  readSnapshot,
} from '../services/offline/orbitSync'

const IDLE_DEBOUNCE_MS = 1800
const sessions = reactive({})
const configs = new Map()
const timers = new Map()
const running = new Map()
let unloadFlushed = false

const ENTITY_UPDATE_URLS = {
  job: (id) => `/api/v1/jobs/${id}`,
  job_requirement: (id) => `/api/v1/jobs/requirements/${id}`,
  job_crew_requirement: (id) => `/api/v1/crew/jobs/0/crew-requirements/${id}`,
  company: (id) => `/api/v1/companies/${id}`,
  person: (id) => `/api/v1/persons/${id}`,
  venue: (id) => `/api/v1/venues/${id}`,
  product: (id) => `/api/v1/inventory/products/${id}`,
  project: (id) => `/api/v1/projects/${id}`,
  device: (id) => `/api/v1/inventory/devices/${id}`,
  maintenance: (id) => `/api/v1/inventory/maintenance/${id}`,
  maintenance_schedule: (id) => `/api/v1/inventory/maintenance-schedules/${id}`,
  defect_report: (id) => `/api/v1/inventory/defect-reports/${id}`,
  purchase_order: (id) => `/api/v1/purchasing/purchase-orders/${id}`,
  crew_member: (id) => `/api/v1/crew/members/${id}`,
  crew_role: (id) => `/api/v1/crew/roles/${id}`,
  quote_settings: () => '/api/v1/quotes/settings',
  company_profile: () => '/api/v1/settings/company-profile',
}

function sameValue(a, b) {
  if (a === b) return true
  try {
    return JSON.stringify(a) === JSON.stringify(b)
  } catch {
    return false
  }
}

export function autoSaveKey(entityType, entityId) {
  return `${entityType}:${entityId}`
}

function blankSession() {
  return {
    status: 'saved',
    pending: {},
    history: [],
    revision: 0,
    busy: false,
    error: null,
    active: false,
    loaded: false,
  }
}

function newClientEditId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID()
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
}

export const useAutoSaveStore = defineStore('autoSave', () => {
  const activeKey = ref(null)
  const undoDialog = reactive({ open: false, entry: null, direction: 'undo', key: null })

  function setActiveKey(key) {
    activeKey.value = key || null
  }

  function nextUndoEntry(key) {
    const session = sessions[key]
    return (session?.history || []).find(entry => entry.state === 'applied' && entry.can_undo) || null
  }

  function nextRedoEntry(key) {
    const session = sessions[key]
    return (session?.history || []).find(entry => entry.state === 'undone') || null
  }

  function requestUndo(key = activeKey.value) {
    const entry = key ? nextUndoEntry(key) : null
    if (!entry) return false
    undoDialog.entry = entry
    undoDialog.direction = 'undo'
    undoDialog.key = key
    undoDialog.open = true
    return true
  }

  function requestRedo(key = activeKey.value) {
    const entry = key ? nextRedoEntry(key) : null
    if (!entry) return false
    undoDialog.entry = entry
    undoDialog.direction = 'redo'
    undoDialog.key = key
    undoDialog.open = true
    return true
  }

  async function confirmUndoDialog() {
    const entry = undoDialog.entry
    const key = undoDialog.key || activeKey.value
    undoDialog.open = false
    undoDialog.entry = null
    if (!entry || !key) return { ok: false }
    return undo(key, entry)
  }

  async function confirmRedoDialog() {
    const entry = undoDialog.entry
    const key = undoDialog.key || activeKey.value
    undoDialog.open = false
    undoDialog.entry = null
    if (!entry || !key) return { ok: false }
    return redo(key, entry)
  }

  function register(config) {
    const key = autoSaveKey(config.entityType, config.entityId)
    if (!sessions[key]) sessions[key] = blankSession()
    sessions[key].active = true
    configs.set(key, config)
    if (!sessions[key].loaded) void loadHistory(key)
    return key
  }

  function unregister(key) {
    const timer = timers.get(key)
    if (timer) clearTimeout(timer)
    timers.delete(key)
    configs.delete(key)
    if (sessions[key]) {
      sessions[key].active = false
      // Nothing can ever save edits made to a never-created record (id 0), so
      // don't let them leak into the next new-record editor.
      if (key.endsWith(':0')) {
        sessions[key].pending = {}
        sessions[key].status = 'saved'
      }
    }
  }

  // After a new record is created its editor switches from `<type>:0` to the
  // real id. Edits made while the create request was in flight are still
  // pending on the old session; move them over so they are saved.
  function migratePending(fromKey, toKey) {
    const from = sessions[fromKey]
    const to = sessions[toKey]
    if (!from || !to || fromKey === toKey) return
    const entries = Object.entries(from.pending || {})
    if (!entries.length) return
    for (const [field, entry] of entries) to.pending[field] = { ...entry, coalesceKey: null }
    from.pending = {}
    from.status = 'saved'
    to.status = 'unsaved'
    clearTimer(fromKey)
    schedule(toKey, entries.some(([, entry]) => entry.kind === 'textarea') ? 'textarea' : 'discrete')
  }

  function getSession(key) {
    return sessions[key] || null
  }

  function sessionFor(entityType, entityId) {
    return sessions[autoSaveKey(entityType, entityId)] || null
  }

  function clearTimer(key) {
    const timer = timers.get(key)
    if (timer) clearTimeout(timer)
    timers.delete(key)
  }

  function schedule(key, kind) {
    clearTimer(key)
    if (kind === 'discrete') {
      timers.set(key, setTimeout(() => void flush(key, 'auto-discrete'), 0))
    } else if (kind === 'textarea') {
      timers.set(key, setTimeout(() => void flush(key, 'idle'), IDLE_DEBOUNCE_MS))
    }
  }

  function markDirty(key, field, value, kind = 'typed', coalesceGroup = null) {
    const config = configs.get(key)
    const session = sessions[key]
    if (!config || !session) return
    const baseline = config.baseline() || {}
    const pending = session.pending[field]
    if (!pending && sameValue(baseline[field], value)) return

    session.pending[field] = {
      value,
      kind,
      coalesceKey: coalesceGroup ? `${config.entityType}:${config.entityId}:${coalesceGroup}` : null,
    }
    session.status = 'unsaved'
    session.error = null
    schedule(key, kind)
  }

  function markBlur(key, field) {
    const session = sessions[key]
    if (!session || !session.pending[field]) return
    clearTimer(key)
    void flush(key, 'blur')
  }

  function buildMeta(config, session, patch, fields) {
    const keys = fields.map((field) => session.pending[field]?.coalesceKey || null)
    const coalesceKey = keys.every((key) => key && key === keys[0]) ? keys[0] : null
    return {
      clientEditId: newClientEditId(),
      coalesceKey,
      summary: config.summary ? config.summary(patch) : '',
      fields,
      reversible: true,
      sideEffects: config.sideEffects ? config.sideEffects(patch) : [],
      source: 'ui',
      action: config.action || 'update',
      expectedRevision: session.revision || 0,
    }
  }

  // Pending fields the editor cannot save yet (such as an end date before the start date).
  function heldFields(config, session) {
    return (config.heldFields?.() || []).filter(field => session.pending[field])
  }

  async function flush(key, reason = 'manual') {
    const session = sessions[key]
    const config = configs.get(key)
    if (!session || !config) return { ok: false, error: 'No active editor' }
    if (running.has(key)) {
      // Writes for one record must be serialized: wait for the in-flight save,
      // then save whatever was edited meanwhile, so callers (manual save,
      // unmount, navigation) never proceed while newer edits are unsaved and
      // an older request can't land after a newer one.
      const current = await running.get(key)
      const latest = sessions[key]
      if (current?.ok && latest && Object.keys(latest.pending).length) return flush(key, reason)
      return current
    }
    if (!Object.keys(session.pending).length) return { ok: true, skipped: true }
    if (config.canSave && !config.canSave()) {
      // Keep the edits pending without showing an error (e.g. a new record that
      // still needs its required fields before it can be created).
      return { ok: true, skipped: true, waiting: true }
    }

    clearTimer(key)
    const held = heldFields(config, session)
    if (reason === 'navigation' || reason === 'unmount') {
      // The editor is going away and its error with it: these edits must not turn up later.
      for (const field of held) delete session.pending[field]
      if (!Object.keys(session.pending).length) session.status = 'saved'
    }
    const fields = Object.keys(session.pending).filter(field => !held.includes(field))
    if (!fields.length) return { ok: true, skipped: true, waiting: held.length > 0 }
    const collection = Object.fromEntries(fields.map(field => [field, session.pending[field]]))
    const patch = config.toPatch ? config.toPatch(collection) : Object.fromEntries(
      fields.map((field) => [field, collection[field].value])
    )
    const meta = buildMeta(config, session, patch, fields)
    session.status = 'saving'
    session.busy = true
    session.error = null

    const task = (async () => {
      try {
        const result = await config.save(patch, meta, config.entityId)
        // A field edited while the request was in flight is newer than this
        // patch: keep it pending and never write the stale value back.
        const stableFields = fields.filter(field => (
          session.pending[field] && sameValue(session.pending[field].value, collection[field].value)
        ))
        const acceptedPatch = Object.fromEntries(stableFields.map(field => [field, patch[field]]))
        config.accept(acceptedPatch, result)
        for (const field of stableFields) delete session.pending[field]
        if (Object.keys(session.pending).length) {
          session.status = 'unsaved'
          const pending = Object.values(session.pending)
          if (pending.some(entry => entry.kind === 'textarea')) {
            schedule(key, 'textarea')
          } else {
            clearTimer(key)
            timers.set(key, setTimeout(() => void flush(key, 'auto-after-save'), 0))
          }
        } else {
          session.status = 'saved'
          session.revision = Number(session.revision || 0) + 1
        }
        void loadHistory(key, true)
        return { ok: true, result }
      } catch (error) {
        session.status = 'error'
        session.error = error?.response?.data?.detail || error?.message || 'Save failed'
        // The status only says that saving failed, with the reason in a hover text.
        if (error?.inputRefused) Notify.create({ type: 'negative', message: session.error })
        return { ok: false, error: session.error }
      } finally {
        session.busy = false
        running.delete(key)
      }
    })()
    running.set(key, task)
    return task
  }

  async function flushAll(reason = 'navigation') {
    const results = await Promise.allSettled(
      Object.keys(sessions)
        .filter((key) => Object.keys(sessions[key].pending || {}).length)
        .map((key) => flush(key, reason))
    )
    return results
  }

  async function loadHistory(key, silent = false) {
    const session = sessions[key]
    const config = configs.get(key)
    if (!session || !config) return
    const cacheKey = `autoSave.history.${key}`
    try {
      const [entries, state] = await Promise.all([
        api.get('/api/v1/history/entries', {
          params: { entity_type: config.entityType, entity_id: config.entityId, limit: 50 },
        }),
        api.get('/api/v1/history/state', {
          params: { entity_type: config.entityType, entity_id: config.entityId },
        }),
      ])
      session.history = entries.data || []
      session.revision = state.data?.revision ?? session.revision
      session.loaded = true
      await cacheSnapshot(cacheKey, { history: session.history, revision: session.revision })
    } catch (error) {
      if (!silent) {
        const cached = await readSnapshot(cacheKey)
        if (cached) {
          session.history = cached.history || []
          session.revision = cached.revision ?? session.revision
        }
      }
    }
  }

  function applyHistoryPatch(config, changes, direction) {
    const patch = {}
    for (const [field, change] of Object.entries(changes || {})) {
      patch[field] = change[direction === 'undo' ? 'before' : 'after']
    }
    if (config.applyPatch) config.applyPatch(patch)
    config.accept(patch, null)
    return patch
  }

  async function undo(key, entry, confirmExternal = false) {
    return applyDirection(key, entry, true, confirmExternal)
  }

  async function redo(key, entry, confirmExternal = false) {
    return applyDirection(key, entry, false, confirmExternal)
  }

  async function applyDirection(key, entry, undoDirection, confirmExternal) {
    const session = sessions[key]
    const config = configs.get(key)
    if (!session || !config || !entry) return { ok: false, error: 'No active editor' }
    session.busy = true
    session.error = null
    try {
      if (!isOnline()) {
        applyHistoryPatch(config, entry.changes, undoDirection ? 'undo' : 'redo')
        if (config.onHistoryApplied) config.onHistoryApplied(entry, undoDirection ? 'undo' : 'redo', null)
        const local = (session.history || []).find(item => item.id === entry.id)
        if (local) local.state = undoDirection ? 'undone' : 'applied'
        const expectedRevision = session.revision || 0
        session.revision = expectedRevision + 1
        session.status = 'saved'
        await queueMutation({
          method: 'post',
          url: `/api/v1/history/entries/${entry.id}/${undoDirection ? 'undo' : 'redo'}`,
          data: { expected_revision: expectedRevision, confirm_external: confirmExternal },
          conflictPolicy: 'guarded',
        })
        return { ok: true, queued: true }
      }
      const { data } = await api.post(`/api/v1/history/entries/${entry.id}/${undoDirection ? 'undo' : 'redo'}`, {
        expected_revision: session.revision || 0,
        confirm_external: confirmExternal,
      })
      applyHistoryPatch(config, entry.changes, undoDirection ? 'undo' : 'redo')
      if (config.onHistoryApplied) config.onHistoryApplied(entry, undoDirection ? 'undo' : 'redo', data)
      session.revision = data.revision
      session.status = 'saved'
      await loadHistory(key, true)
      return { ok: true, result: data }
    } catch (error) {
      const detail = error?.response?.data?.detail
      session.status = 'error'
      const conflicts = detail?.conflicts
        ? Object.entries(detail.conflicts).map(([field, values]) => `${field}: ${values.actual} ≠ ${values.expected}`).join('; ')
        : ''
      session.error = typeof detail === 'string'
        ? detail
        : `${detail?.message || error?.message || 'Undo failed'}${conflicts ? ` (${conflicts})` : ''}`
      await loadHistory(key, true).catch(() => {})
      return {
        ok: false,
        error: session.error,
        conflict: error?.response?.status === 409,
        detail,
      }
    } finally {
      session.busy = false
    }
  }

  function applyRemoteRevision(payload) {
    const session = sessionFor(payload?.entity_type, payload?.entity_id)
    if (!session) return
    if (typeof payload?.revision === 'number' && payload.revision > session.revision) {
      session.revision = payload.revision
    }
    for (const key of Object.keys(sessions)) {
      if (sessions[key] === session) void loadHistory(key, true)
    }
  }

  async function flushForUnload() {
    if (unloadFlushed) return
    unloadFlushed = true
    const edits = []
    for (const [key, session] of Object.entries(sessions)) {
      const config = configs.get(key)
      if (!config) continue
      const held = heldFields(config, session)
      const fields = Object.keys(session.pending || {}).filter(field => !held.includes(field))
      if (!fields.length) continue
      const collection = Object.fromEntries(fields.map(field => [field, session.pending[field]]))
      const patch = config.toPatch ? config.toPatch(collection) : Object.fromEntries(
        fields.map((field) => [field, collection[field].value])
      )
      const meta = buildMeta(config, session, patch, fields)
      edits.push({
        key,
        config,
        edit: { entity_type: config.entityType, entity_id: config.entityId, patch, meta },
      })
      session.pending = {}
      session.status = 'saved'
    }
    if (!edits.length) return

    if (!isOnline()) {
      for (const { config, edit } of edits) {
        const makeUrl = config.url || ENTITY_UPDATE_URLS[config.entityType]
        if (!makeUrl) continue
        try {
          await queueMutation({
            method: 'put',
            url: makeUrl(config.entityId),
            data: edit.patch,
            headers: { 'X-Auto-Save-Meta': JSON.stringify(edit.meta) },
          })
        } catch {
          // IndexedDB may be unavailable during unload; nothing else can be done.
        }
      }
      return
    }

    const token = typeof window !== 'undefined' ? window.localStorage.getItem('sw_token') : null
    const headers = { 'Content-Type': 'application/json' }
    if (token) headers.Authorization = `Bearer ${token}`
    try {
      await fetch(`${getApiBaseUrl()}/api/v1/history/flush-pending`, {
        method: 'POST',
        keepalive: true,
        headers,
        body: JSON.stringify({ edits: edits.map(item => item.edit) }),
      })
    } catch {
      // Best effort on unload; edits were cleared locally only after a queued or
      // keepalive attempt so they are not silently duplicated.
    }
  }

  function queueHistoryMeta(meta) {
    return { headers: { 'X-Auto-Save-Meta': JSON.stringify(meta) } }
  }

  return {
    sessions,
    activeKey,
    undoDialog,
    setActiveKey,
    requestUndo,
    requestRedo,
    confirmUndoDialog,
    confirmRedoDialog,
    register,
    unregister,
    migratePending,
    getSession,
    sessionFor,
    markDirty,
    markBlur,
    flush,
    flushAll,
    undo,
    redo,
    loadHistory,
    applyRemoteRevision,
    flushForUnload,
    queueHistoryMeta,
    isOnline,
    queueMutation,
  }
})

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '../boot/axios'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot } from '../services/offline/orbitSync'
import { MODULES, isModuleOn, moduleForPath } from '../utils/modules'
import { useAuthStore } from './auth'

const URL = '/api/v1/settings/modules'
const RULES_SNAPSHOT = 'modules.rules'
// Read before the first page is drawn, so a hidden module never flashes by. Kept per user, because
// people can share a computer or a scanner and see different modules.
const STORAGE_KEY = 'sw_modules_off'
// Before modules could differ per person, there was one list for the whole browser.
const OLD_STORAGE_KEY = 'sw_disabled_modules'

function readJson(key) {
  try {
    return JSON.parse(localStorage.getItem(key) || 'null')
  } catch {
    return null
  }
}

function readStored() {
  const stored = readJson(STORAGE_KEY)
  return stored && typeof stored === 'object' && !Array.isArray(stored) ? stored : {}
}

export const useModulesStore = defineStore('modules', () => {
  const authStore = useAuthStore()
  const userId = computed(() => authStore.me?.id ?? null)

  // What is off, per user id. Only the signed-in user's list is used.
  const offPerUser = ref(readStored())
  const oldList = ref(readJson(OLD_STORAGE_KEY))
  const known = computed(() => offPerUser.value[userId.value] ?? (Array.isArray(oldList.value) ? oldList.value : null))
  const disabled = computed(() => known.value ?? [])

  // Every setting, for Settings > Modules. Null until an admin opens it.
  const rules = ref(null)

  function apply(names, id = userId.value) {
    if (id == null) return
    offPerUser.value = { ...offPerUser.value, [id]: Array.isArray(names) ? names : [] }
    oldList.value = null
    try {
      localStorage.removeItem(OLD_STORAGE_KEY)
      localStorage.setItem(STORAGE_KEY, JSON.stringify(offPerUser.value))
    } catch {
      // Storage is full or blocked: the choice is loaded again next time.
    }
  }

  // An admin's change also counts for the admin's own menu.
  function applyRules(next) {
    rules.value = next
    const me = { role: authStore.me?.role, userId: userId.value }
    apply(MODULES.map(module => module.key).filter(key => !isModuleOn(next, key, me)))
  }

  // Pages and widgets without a module pass null and are always on.
  const isOn = key => !key || !disabled.value.includes(key)
  const isPathOn = path => isOn(moduleForPath(path))

  async function fetch() {
    // Someone else can have signed in before the answer is here.
    const id = userId.value
    const { data } = await api.get(URL)
    apply(data?.disabled, id)
  }

  async function fetchRules() {
    try {
      const { data } = await api.get(`${URL}/rules`)
      rules.value = data
      await cacheSnapshot(RULES_SNAPSHOT, data)
    } catch (error) {
      if (isOnline()) throw error
      const cached = await readSnapshot(RULES_SNAPSHOT)
      if (!cached) throw error
      rules.value = cached
    }
  }

  function changedRules(key, enabled, { role, userId: id }) {
    const { disabled: off, roles, users } = rules.value
    if (role == null && id == null) {
      const others = off.filter(name => name !== key)
      return { disabled: enabled ? others : [...others, key], roles, users }
    }
    const [group, target] = id == null ? ['roles', role] : ['users', id]
    const own = { ...rules.value[group][target] }
    if (enabled == null) delete own[key]
    else own[key] = enabled
    return { disabled: off, roles, users, [group]: { ...rules.value[group], [target]: own } }
  }

  // `target` is { role } or { userId }, or empty for everyone. For a role or a user, null takes the
  // own setting away. Only this module is sent, so the change does not undo another admin's.
  async function setModule(key, enabled, target = {}) {
    const before = rules.value
    applyRules(changedRules(key, enabled, target))
    const path = target.userId != null ? `/users/${target.userId}` : target.role != null ? `/roles/${target.role}` : ''
    const url = `${URL}${path}/${key}`
    const payload = { enabled }
    if (!isOnline()) {
      await queueMutation({ method: 'put', url, data: payload })
      await cacheSnapshot(RULES_SNAPSHOT, rules.value)
      return
    }
    try {
      const { data } = await api.put(url, payload)
      applyRules(data)
    } catch (error) {
      applyRules(before)
      throw error
    }
  }

  let askedFor = null

  // For opening a link: the stored list may be old, so ask the server before turning a page away.
  // Also ask once for someone who is new on this device, before their first page is drawn.
  async function checkPath(path, timeoutMs = 3000) {
    const isNew = known.value === null && userId.value !== null && askedFor !== userId.value
    if (!isNew && isPathOn(path)) return true
    if (!isOnline()) return isPathOn(path)
    askedFor = userId.value
    await Promise.race([
      fetch().catch(() => {}),
      new Promise(resolve => setTimeout(resolve, timeoutMs)),
    ])
    return isPathOn(path)
  }

  return { disabled, rules, isOn, isPathOn, checkPath, fetch, fetchRules, setModule }
})

import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api } from '../boot/axios'
import { isOnline, queueMutation } from '../services/offline/orbitSync'
import { moduleForPath } from '../utils/modules'

const URL = '/api/v1/settings/modules'
// Read before the first page is drawn, so a hidden module never flashes by.
const STORAGE_KEY = 'sw_disabled_modules'

function readStored() {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
    return Array.isArray(stored) ? stored : []
  } catch {
    return []
  }
}

export const useModulesStore = defineStore('modules', () => {
  const disabled = ref(readStored())

  function apply(names) {
    disabled.value = Array.isArray(names) ? names : []
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(disabled.value))
    } catch {
      // Storage is full or blocked: the choice is loaded again next time.
    }
  }

  // Pages and widgets without a module pass null and are always on.
  const isOn = key => !key || !disabled.value.includes(key)
  const isPathOn = path => isOn(moduleForPath(path))

  async function fetch() {
    const { data } = await api.get(URL)
    apply(data?.disabled)
  }

  async function setModule(key, on) {
    const before = disabled.value
    const next = before.filter(name => name !== key)
    if (!on) next.push(key)
    apply(next)
    // Only this module is sent, so the change does not undo another admin's.
    const url = `${URL}/${key}`
    const payload = { enabled: on }
    if (!isOnline()) {
      await queueMutation({ method: 'put', url, data: payload })
      return
    }
    try {
      const { data } = await api.put(url, payload)
      apply(data?.disabled)
    } catch (error) {
      apply(before)
      throw error
    }
  }

  // For opening a link: the stored list may be old, so ask the server before turning a page away.
  async function checkPath(path, timeoutMs = 3000) {
    if (isPathOn(path)) return true
    if (!isOnline()) return false
    await Promise.race([
      fetch().catch(() => {}),
      new Promise(resolve => setTimeout(resolve, timeoutMs)),
    ])
    return isPathOn(path)
  }

  return { disabled, isOn, isPathOn, checkPath, fetch, setModule }
})

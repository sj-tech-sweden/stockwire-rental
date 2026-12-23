import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '../boot/axios'
import { isOnline, queueMutation } from '../services/offline/orbitSync'
import { GUIDE_STEPS } from '../utils/first-start'

const URL = '/api/v1/settings/first-start'

// How far the first start guide has come. Shared by all admins.
export const useFirstStartStore = defineStore('firstStart', () => {
  const loaded = ref(false)
  // 'done', 'skipped' or null for each step.
  const steps = ref({})
  // Until the server has answered there is nothing to remind anyone about.
  const hidden = ref(true)

  const stepsLeft = computed(() => GUIDE_STEPS.filter(step => steps.value[step.key] !== 'done').length)
  // The first step nobody has done or skipped yet, or null when the guide has been through them all.
  const nextStep = computed(() => GUIDE_STEPS.find(step => !steps.value[step.key])?.key ?? null)

  function apply(data) {
    steps.value = data?.steps || {}
    hidden.value = data?.hidden !== false
    loaded.value = true
  }

  async function fetch() {
    const { data } = await api.get(URL)
    apply(data)
  }

  async function setStep(key, status) {
    const { data } = await api.put(`${URL}/steps/${key}`, { status })
    apply(data)
  }

  async function hide() {
    const payload = { hidden: true }
    if (!isOnline()) {
      hidden.value = true
      await queueMutation({ method: 'put', url: URL, data: payload })
      return
    }
    const { data } = await api.put(URL, payload)
    apply(data)
  }

  return { loaded, steps, hidden, stepsLeft, nextStep, fetch, setStep, hide }
})

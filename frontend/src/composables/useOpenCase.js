import { computed, onBeforeUnmount, ref, unref, watch } from 'vue'

import { usePackingStore } from '../stores/packing'

/**
 * The case that this device is packing in, for the page of a job. While one is open, every scan
 * out sends `scanFields()`, so what is scanned goes in it.
 *
 * `scan(code, fields)` sends a scan of the page and returns `{ queued, result }`, or null when it
 * failed; the page shows what went wrong.
 */
export function useOpenCase(jobId, { scan }) {
  const packing = usePackingStore()
  const id = computed(() => Number(unref(jobId)) || null)
  const stack = computed(() => packing.openCases[id.value] || [])
  const current = computed(() => stack.value.at(-1) || null)
  // A case that was just packed. One tap opens it.
  const offered = ref(null)
  const opening = ref(false)

  let release = null
  watch(id, value => {
    release?.()
    release = value ? packing.followJobCases(value) : null
    offered.value = null
  }, { immediate: true })
  onBeforeUnmount(() => release?.())

  function scanFields() {
    return current.value ? { into_case: current.value.code } : {}
  }

  // Call with the answer of every scan out that was sent.
  function noteScanned(scannedCase) {
    void packing.refreshFollowedCases(id.value)
    offered.value = scannedCase && !stack.value.some(item => item.code === scannedCase.asset_tag) ? scannedCase : null
  }

  async function open(rawCode) {
    const code = String(rawCode || '').trim()
    if (!code || !id.value || opening.value) return
    const job = id.value
    opening.value = true
    try {
      const outcome = await scan(code, { ...scanFields(), open_case: true })
      if (outcome?.queued) packing.openCase(job, { code, name: '' })
      else if (outcome?.result?.scanned_case) {
        const { asset_tag: tag, product_name: name } = outcome.result.scanned_case
        packing.openCase(job, { code: tag, name })
      } else return
      offered.value = null
    } finally {
      opening.value = false
    }
  }

  function close() {
    offered.value = null
    packing.closeCase(id.value)
  }

  return { stack, current, offered, opening, scanFields, noteScanned, open, close }
}

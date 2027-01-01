import { computed, onBeforeUnmount, ref, unref, watch } from 'vue'

import { usePackingStore } from '../stores/packing'
import { usePrepackingStore } from '../stores/prepacking'
import { openCasesKey } from '../utils/packing'

/**
 * The case that this device is packing in, for the page of a job. While one is open, every scan
 * out sends `scanFields()`, so what is scanned goes in it.
 *
 * `scan(code, fields)` sends a scan of the page and returns `{ queued, result }`, or null when it
 * failed; the page shows what went wrong. `mode` is that of the packing session.
 */
export function useOpenCase(jobId, { scan, mode = 'pack' }) {
  const packing = usePackingStore()
  const prepacking = usePrepackingStore()
  const id = computed(() => Number(unref(jobId)) || null)
  const key = computed(() => openCasesKey(id.value, unref(mode)))
  const stack = computed(() => packing.openCases[key.value] || [])
  const current = computed(() => stack.value.at(-1) || null)
  // A case that was just packed. One tap opens it.
  const offered = ref(null)
  const opening = ref(false)

  let release = null
  watch([id, key], ([value]) => {
    release?.()
    release = value ? packing.followJobCases(value) : null
    offered.value = null
  }, { immediate: true })
  onBeforeUnmount(() => release?.())

  function scanFields() {
    return current.value ? { into_case: current.value.code } : {}
  }

  // Call with the answer of every scan out that was sent.
  // `result` is the answer to a scan. A case that was packed before, and is loaded now, is not offered.
  function noteScanned({ scanned_case: scannedCase, message_code: messageCode } = {}) {
    void packing.refreshFollowedCases(id.value)
    void prepacking.refreshFollowed({ jobId: id.value })
    const packed = scannedCase && !['loaded', 'case_loaded', 'loaded_home'].includes(messageCode)
    offered.value = packed && !stack.value.some(item => item.code === scannedCase.asset_tag) ? scannedCase : null
  }

  async function open(rawCode) {
    const code = String(rawCode || '').trim()
    if (!code || !id.value || opening.value) return
    const openKey = key.value
    opening.value = true
    try {
      const outcome = await scan(code, { ...scanFields(), open_case: true })
      if (outcome?.queued) packing.openCase(openKey, { code, name: '' })
      else if (outcome?.result?.scanned_case) {
        const { asset_tag: tag, product_name: name } = outcome.result.scanned_case
        packing.openCase(openKey, { code: tag, name })
      } else return
      offered.value = null
    } finally {
      opening.value = false
    }
  }

  function close() {
    offered.value = null
    packing.closeCase(key.value)
  }

  return { stack, current, offered, opening, scanFields, noteScanned, open, close }
}

import { computed, isRef, onBeforeUnmount, onMounted, ref, unref, watch } from 'vue'

import { autoSaveKey, useAutoSaveStore } from '../stores/autoSave'

/**
 * Wire an editing view to the central auto-save coordinator.
 *
 * - `discrete(field)`: toggles, selects, line add/remove, steppers → save now.
 * - `typed(field)`: text / date / number inputs → save on blur when dirty.
 * - `textarea(field)`: notes / long text → save on blur, plus an idle fallback.
 */
export function useAutoSaveForm(config) {
  const store = useAutoSaveStore()
  const getId = () => Number(
    typeof config.entityId === 'function' ? config.entityId() : unref(config.entityId) || 0
  )
  const key = ref(autoSaveKey(config.entityType, getId()))
  store.register({ ...config, entityId: getId() })

  if (isRef(config.entityId) || typeof config.entityId === 'function') {
    watch(getId, async (next, prev) => {
      if (next === prev) return
      const previousKey = key.value
      // Register the new session first so there is somewhere to move the edits.
      key.value = autoSaveKey(config.entityType, next)
      store.register({ ...config, entityId: next })
      // A record that was just created (id 0 -> real id) keeps its in-flight
      // edits. Migrate them BEFORE unregister(): unregister() clears the :0
      // session's pending map, and while the create request is still in flight
      // flush() short-circuits on `running`, so those edits would otherwise be
      // lost with nothing left to re-save.
      if (!prev) store.migratePending(previousKey, key.value)
      await store.flush(previousKey, 'navigation')
      store.unregister(previousKey)
    })
  }

  onMounted(() => store.setActiveKey(key.value))
  watch(key, (next) => store.setActiveKey(next))

  onBeforeUnmount(() => {
    void store.flush(key.value, 'unmount')
    store.unregister(key.value)
    if (store.activeKey === key.value) store.setActiveKey(null)
  })

  function discrete(field) {
    return {
      'update:modelValue': (value) => store.markDirty(key.value, field, value, 'discrete', null),
    }
  }

  function typed(field) {
    return {
      'update:modelValue': (value) => store.markDirty(key.value, field, value, 'typed', field),
      blur: () => store.markBlur(key.value, field),
    }
  }

  function textarea(field) {
    return {
      'update:modelValue': (value) => store.markDirty(key.value, field, value, 'textarea', field),
      blur: () => store.markBlur(key.value, field),
    }
  }

  return {
    key,
    session: computed(() => store.getSession(key.value)),
    discrete,
    typed,
    textarea,
    markDirty: (field, value, kind, group) => store.markDirty(key.value, field, value, kind, group),
    flush: (reason = 'manual') => store.flush(key.value, reason),
    undo: (entry) => store.undo(key.value, entry),
    redo: (entry) => store.redo(key.value, entry),
    loadHistory: () => store.loadHistory(key.value),
  }
}

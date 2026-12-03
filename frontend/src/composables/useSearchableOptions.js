import { computed, ref, unref } from 'vue'

/**
 * Make a q-select searchable. Pass the full option list (ref/computed/array of
 * `{ label, value }`); bind `options` and `@filter="onFilter"` and add
 * `use-input input-debounce="0"` on the q-select.
 */
export function useSearchableOptions(source) {
  const needle = ref('')
  const options = computed(() => {
    const all = unref(source) || []
    const term = needle.value.trim().toLowerCase()
    if (!term) return all
    return all.filter(option => String(option?.label ?? '').toLowerCase().includes(term))
  })

  function onFilter(value, update) {
    update(() => { needle.value = value || '' })
  }

  return { options, onFilter }
}

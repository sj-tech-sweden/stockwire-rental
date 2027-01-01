import { watch } from 'vue'
import { useInventoryStore } from '../stores/inventory'

let queued = null
function refresh(store) {
  // Several parts of a screen can need them at once: read them one time.
  queued ||= Promise.resolve().then(() => {
    queued = null
    return store.fetchStockLevels()
  })
}

// Keeps the units per location of the products counted by quantity (store.stockLevels) up to date
// while `needed` is true. A change of stock, here or by somebody else, also changes the products.
export function useStockLevels(needed = () => true) {
  const store = useInventoryStore()
  watch(() => (needed() ? store.products : null), (products) => {
    if (products) refresh(store)
  }, { immediate: true })
}

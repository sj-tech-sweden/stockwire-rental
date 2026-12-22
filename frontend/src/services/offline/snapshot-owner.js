import { watch } from 'vue'

import { clearSnapshots } from './orbitSync'

const OWNER_KEY = 'sw_snapshot_owner'

// On a shared device the next user, or the same one with another role, may see less:
// drop the saved copies of the lists when that changes.
export function watchSnapshotOwner(authStore) {
  return watch(
    () => (authStore.me ? `${authStore.me.id}:${authStore.me.role}` : null),
    (owner) => {
      if (!owner || localStorage.getItem(OWNER_KEY) === owner) return
      localStorage.setItem(OWNER_KEY, owner)
      clearSnapshots().catch(() => {})
    },
    { immediate: true, flush: 'sync' },
  )
}

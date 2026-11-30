import { useAutoSaveStore } from '../stores/autoSave'

export default ({ store }) => {
  if (typeof window === 'undefined') return

  const autoSaveStore = useAutoSaveStore(store)

  // Keepalive request: the last dirty edits are flushed even when the tab is
  // closed or reloaded. Store-level flushing is handled by the router guard.
  const flushOnLeave = () => {
    void autoSaveStore.flushForUnload()
  }
  window.addEventListener('beforeunload', flushOnLeave)
  window.addEventListener('pagehide', flushOnLeave)
}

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

  window.addEventListener('keydown', (event) => {
    if (!(event.metaKey || event.ctrlKey)) return
    const target = event.target
    const typing = target && (
      target.isContentEditable
      || ['INPUT', 'TEXTAREA', 'SELECT'].includes(String(target.tagName || '').toUpperCase())
    )
    if (typing) return // let the browser handle in-field text undo

    const key = String(event.key || '').toLowerCase()
    if (key === 'z') {
      event.preventDefault()
      if (event.shiftKey) autoSaveStore.requestRedo()
      else autoSaveStore.requestUndo()
    } else if (key === 'y') {
      event.preventDefault()
      autoSaveStore.requestRedo()
    }
  })
}

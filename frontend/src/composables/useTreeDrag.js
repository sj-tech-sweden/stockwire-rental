// Dragging a row in a tree of categories or locations: the top and bottom of a row mean before and
// after it, the middle means inside it. The styles are the tree-drop--* classes in app.css.
import { ref } from 'vue'

import { dropMove } from '../utils/categories'

export function useTreeDrag({ items, canDrag, move }) {
  const draggingId = ref(null)
  const drop = ref({ id: null, place: null })

  function startDrag(event, node) {
    if (!canDrag()) return
    draggingId.value = node.id
    event.dataTransfer?.setData('text/plain', node.name) // Firefox needs some data to start
  }

  function endDrag() {
    draggingId.value = null
    drop.value = { id: null, place: null }
  }

  function leave(node) {
    if (drop.value.id === node.id) drop.value = { id: null, place: null }
  }

  function dragOver(event, node) {
    if (draggingId.value === null) return
    const box = event.currentTarget.getBoundingClientRect()
    const at = (event.clientY - box.top) / box.height
    const place = at < 0.3 ? 'before' : at > 0.7 ? 'after' : 'inside'
    const allowed = dropMove(items(), draggingId.value, node.id, place)
    drop.value = { id: node.id, place: allowed ? place : null }
    if (allowed) event.preventDefault()
  }

  async function dropOn(node) {
    const id = draggingId.value
    const { place } = drop.value
    endDrag()
    const payload = id !== null && place ? dropMove(items(), id, node.id, place) : null
    if (payload) await move(id, payload)
  }

  async function dropOnTop() {
    const id = draggingId.value
    endDrag()
    if (id !== null) await move(id, { parent_id: null, before_id: null })
  }

  const dropClass = node => (drop.value.id === node.id && drop.value.place ? `tree-drop--${drop.value.place}` : '')

  return { startDrag, endDrag, leave, dragOver, dropOn, dropOnTop, dropClass }
}

import { computed, ref, watch } from 'vue'
import { GROUND, levelChoiceOf, levelParts, levelWith, levelsOf } from '../utils/building-floors'
import { zonePath } from '../utils/warehouse-devices'

// Which floor a map shows: that of what is pointed out or opened, until another is chosen. With `all`,
// every floor is shown until then; otherwise the ground floor.
export function useMapLevel({ zones, highlightIds, focusId = () => null, pointed = () => null, all = false }) {
  const choice = ref(all ? null : GROUND)
  const levels = computed(() => levelsOf(zones()))
  const level = computed(() => levelWith(levels.value, choice.value) || (all ? null : levelWith(levels.value, GROUND)))
  const parts = computed(() => levelParts(zones(), level.value))
  const levelZones = computed(() => (level.value ? zones().filter(zone => parts.value.own.has(zone.id)) : zones()))

  const known = id => zones().some(zone => zone.id === id)
  watch(() => `${highlightIds().join(',')}:${levels.value.length > 0}`, () => {
    if (!levels.value.length) return
    // The 2D map points out the parents too: the floor is that of the location itself, the one furthest in.
    const ids = highlightIds().filter(known)
    const depth = id => zonePath(zones(), id).length
    const target = ids.reduce((best, id) => (best == null || depth(id) > depth(best) ? id : best), null)
    if (target != null && !parts.value.own.has(target)) choice.value = levelChoiceOf(zones(), target)
  }, { immediate: true })
  const show = (id) => {
    if (id == null || !known(id)) return
    // The building itself is on every floor: opening it keeps the one that is shown.
    if (!parts.value.own.has(id)) choice.value = levelChoiceOf(zones(), id)
  }
  watch(focusId, show, { immediate: true })
  watch(pointed, one => show(one?.id))

  return { levels, level, levelZones, showLevel: (key) => { choice.value = key } }
}

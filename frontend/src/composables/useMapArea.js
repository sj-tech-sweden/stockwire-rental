import { computed, ref, watch } from 'vue'
import { areaWith, mapAreas, rootIdOf, zonesInArea } from '../utils/map-areas'

// Which address a map shows: that of what is pointed out or opened, until another is chosen.
// `pointed` ({ id }) is one the user asks for, also when others are highlighted.
export function useMapArea({ zones, highlightIds, focusId = () => null, pointed = () => null }) {
  const rootId = ref(null)
  const areas = computed(() => mapAreas(zones()))
  const area = computed(() => areaWith(areas.value, rootId.value) || areas.value[0] || null)
  const areaZones = computed(() => (areas.value.length > 1 ? zonesInArea(zones(), area.value) : zones()))

  watch(() => `${highlightIds().join(',')}:${areas.value.length > 0}`, () => {
    const roots = highlightIds().map(id => rootIdOf(zones(), id)).filter(id => id != null)
    if (roots.length && !roots.some(id => area.value?.roots.some(zone => zone.id === id))) rootId.value = roots[0]
  }, { immediate: true })
  watch(pointed, (one) => { if (one) rootId.value = rootIdOf(zones(), one.id) })
  watch(focusId, (id) => { if (id != null) rootId.value = rootIdOf(zones(), id) }, { immediate: true })

  return { areas, area, areaZones, showArea: (id) => { rootId.value = id } }
}

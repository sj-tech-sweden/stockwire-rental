import { computed, ref } from 'vue'

// A list of places beside a map: all of them are highlighted, or only the one chosen in the list.
// `places` is a getter of [{ zoneId, deviceIds, stockKeys }].
export function useMapPlaces(places, zones) {
  const pickedZoneId = ref(null)
  const focusId = ref(null) // the location the 2D map is opened in

  function pick(zoneId) {
    if (zoneId == null || places().filter(place => place.zoneId != null).length < 2) return
    pickedZoneId.value = pickedZoneId.value === zoneId ? null : zoneId
    focusId.value = null
  }
  function reset() {
    pickedZoneId.value = null
    focusId.value = null
  }
  const openIn = (treeNode) => { focusId.value = treeNode?.id ?? null }

  const shown = computed(() => {
    const picked = places().filter(place => place.zoneId === pickedZoneId.value && place.zoneId != null)
    return picked.length ? picked : places().filter(place => place.zoneId != null)
  })
  const targetZoneIds = computed(() => shown.value.map(place => place.zoneId))
  // The 2D map marks the locations around them too, so they are found from the top.
  const highlightZoneIds = computed(() => {
    const byId = new Map(zones().map(zone => [zone.id, zone]))
    const ids = new Set()
    for (const zoneId of targetZoneIds.value) {
      for (let zone = byId.get(zoneId); zone && !ids.has(zone.id); zone = byId.get(zone.parent_id)) ids.add(zone.id)
    }
    return [...ids]
  })
  // What WarehouseMapSwitch needs to show them.
  const mapProps = computed(() => ({
    highlightZoneIds: highlightZoneIds.value,
    targetZoneIds: targetZoneIds.value,
    targetDeviceIds: shown.value.flatMap(place => place.deviceIds || []),
    targetStockKeys: shown.value.flatMap(place => place.stockKeys || []),
    focusZoneId: focusId.value,
  }))
  return { pickedZoneId, pick, reset, openIn, mapProps }
}

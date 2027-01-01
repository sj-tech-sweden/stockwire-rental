import { onMounted, unref } from 'vue'
import { useI18n } from 'vue-i18n'

import { usePrepackingStore } from '../stores/prepacking'
import { useRoutePlannerStore } from '../stores/routePlanner'

/** The vehicles to choose from for a job, the planned ones first, and texts about what is in them. */
export function useVehicleNames(jobId) {
  const { t } = useI18n()
  const prepacking = usePrepackingStore()
  const routePlanner = useRoutePlannerStore()

  onMounted(() => {
    if (prepacking.vehiclesOn) void prepacking.loadVehicles()
  })

  function vehicleName(id) {
    if (!id) return t('warehouse.prepack.noVehicle')
    const view = prepacking.transport[unref(jobId)]
    const known = [...(view?.out || []), ...(view?.home || [])].find(row => row.vehicle_id === id)
    return known?.vehicle_name || routePlanner.vehicles.find(vehicle => vehicle.id === id)?.name || `#${id}`
  }

  function vehicleOptions(direction) {
    const planned = prepacking.plannedVehicles(unref(jobId), direction)
    const ids = new Set(planned.map(row => row.vehicle_id))
    return [
      ...planned.map(row => ({ id: row.vehicle_id, name: row.vehicle_name, planned: true })),
      ...routePlanner.vehicles
        .filter(vehicle => vehicle.is_active && !ids.has(vehicle.id))
        .map(vehicle => ({ id: vehicle.id, name: vehicle.name, planned: false })),
      { id: null, name: t('warehouse.prepack.noVehicle'), planned: false },
    ]
  }

  // "12 units · 340 / 800 kg · 2.1 / 9 m³", and a word when it is more than that.
  function loadText(load) {
    const part = (value, max, unit) => (max ? `${Number(value)} / ${Number(max)} ${unit}` : `${Number(value)} ${unit}`)
    const parts = [
      t('warehouse.prepack.unitsLoaded', { count: load.units }, load.units),
      part(load.weight_kg, load.max_weight_kg, 'kg'),
      part(load.volume_m3, load.max_volume_m3, 'm³'),
    ]
    if (load.unmeasured?.length) parts.push(t('warehouse.prepack.notMeasured', { products: load.unmeasured.join(', ') }))
    return parts.join(' · ')
  }

  return { vehicleName, vehicleOptions, loadText }
}

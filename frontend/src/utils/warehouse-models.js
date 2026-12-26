// How a 3D model is shown in the warehouse, by its role in the plan: see-through or highlighted.
// The models themselves come from @sj-tech-sweden/3d-models.
import { ROLE_OPACITY, HIGHLIGHT_COLOR } from './warehouse-plan'

export function look(material, role) {
  const opacity = ROLE_OPACITY[role] ?? 1
  if (opacity < 1) {
    material.transparent = true
    material.opacity *= opacity
    material.depthWrite = false
  }
  if (role === 'highlight') {
    material.color?.set(HIGHLIGHT_COLOR)
    material.emissive?.set(HIGHLIGHT_COLOR)
    if (material.emissive) { material.emissiveIntensity = 0.35; material.emissiveMap = null }
  }
}

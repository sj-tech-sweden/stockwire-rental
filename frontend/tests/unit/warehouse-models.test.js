import { expect, it } from 'vitest'
import * as THREE from 'three'
import { look } from '../../src/utils/warehouse-models'
import { HIGHLIGHT_COLOR } from '../../src/utils/warehouse-plan'

it('shows a model see-through or highlighted by its role in the plan', () => {
  const shown = (role) => {
    const material = new THREE.MeshStandardMaterial()
    look(material, role)
    return material
  }
  expect(shown('solid')).toMatchObject({ opacity: 1, transparent: false })
  expect(shown('dim')).toMatchObject({ opacity: 0.3, transparent: true, depthWrite: false })
  expect(shown('highlight').color.getHexString()).toBe(HIGHLIGHT_COLOR.slice(1))
})

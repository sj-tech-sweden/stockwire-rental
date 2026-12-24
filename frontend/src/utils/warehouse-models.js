// Turns models (the ones that come with the app and uploaded GLB files) into meshes for the 3D
// warehouse. Each model is built or loaded once and drawn for all its items with instancing, so a
// hundred of the same speaker cost one geometry. three.js is passed in: this file is only loaded
// with the 3D view.
import { baseModelShapes, hasBaseModel } from './base-models'
import { scaleBoxUVs, TEXTURE_TILE_CM } from './warehouse-textures'
import { ROLE_OPACITY, HIGHLIGHT_COLOR } from './warehouse-plan'

const FINISH = {
  plain: { roughness: 0.75, metalness: 0.05 },
  laminate: { roughness: 0.7, metalness: 0.05, texture: 'laminate' },
  metal: { roughness: 0.4, metalness: 0.45, texture: 'metal' },
  grille: { roughness: 0.6, metalness: 0.2, texture: 'grille' },
  screen: { roughness: 0.2, metalness: 0.1 },
}
const FLAT = 1e-6
const MIN_REPEATS = 5

// Shiny metal only mirrors its surroundings, and there are none here: past this it would turn black.
const MAX_METALNESS = 0.45

// How big an uploaded model is drawn: `size` is the model's own bounding box and `room` the item's
// (both [across, up, deep]). Contain keeps the model's shape and fits it inside; stretch fills the room.
export function fitScale(size, room, fit) {
  const each = size.map((length, i) => (length > FLAT ? room[i] / length : null))
  const known = each.filter(value => value != null)
  if (!known.length) return [1, 1, 1]
  const uniform = Math.min(...known)
  return each.map(value => (fit === 'stretch' ? value ?? uniform : uniform))
}

export function createModelLibrary(THREE, { mergeGeometries, textureFor, loadModel, onChange }) {
  const bases = new Map() // `${key}|${w}|${d}|${h}` -> template
  const files = new Map() // file id -> { state: 'loading' | 'ready' | 'failed', template }
  const finishes = new Map()
  let disposed = false

  function look(material, role) {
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
    return material
  }

  function finishMaterial(finish, role) {
    const key = `${finish}|${role}`
    if (!finishes.has(key)) {
      const { texture, ...surface } = FINISH[finish] || FINISH.plain
      finishes.set(key, look(new THREE.MeshStandardMaterial({ ...surface, map: textureFor(texture), vertexColors: true }), role))
    }
    return finishes.get(key)
  }

  // Repeats the grille on something round, so its holes stay small. Never fewer than MIN_REPEATS
  // times, or the head of a microphone would have only a few.
  function repeatUVs(uv, across, up) {
    const repeats = length => Math.max(MIN_REPEATS, Math.round(length / TEXTURE_TILE_CM.grille))
    for (let i = 0; i < uv.count; i += 1) uv.setXY(i, uv.getX(i) * repeats(across), uv.getY(i) * repeats(up))
  }

  // A box with its corners moved to the four of the wedge's side.
  function wedgeGeometry({ x, sx, side: [lowBack, lowFront, highFront, highBack], finish }) {
    const geometry = new THREE.BoxGeometry(1, 1, 1)
    const { position, uv } = geometry.attributes
    for (let i = 0; i < position.count; i += 1) {
      const front = position.getZ(i) > 0
      const [y, z] = position.getY(i) > 0 ? (front ? highFront : highBack) : (front ? lowFront : lowBack)
      position.setXYZ(i, x + position.getX(i) * sx, z, y)
    }
    geometry.computeVertexNormals()
    const tile = TEXTURE_TILE_CM[FINISH[finish]?.texture]
    const across = axis => Math.max(...[lowFront, highFront, highBack].map(corner => Math.abs(corner[axis] - lowBack[axis])))
    if (tile) scaleBoxUVs(uv, sx, across(1), across(0), tile)
    return geometry
  }

  function shapeGeometry(shape) {
    let geometry
    if (shape.form === 'box') {
      geometry = new THREE.BoxGeometry(shape.sx, shape.sz, shape.sy)
      const tile = TEXTURE_TILE_CM[FINISH[shape.finish]?.texture]
      if (tile) scaleBoxUVs(geometry.attributes.uv, shape.sx, shape.sz, shape.sy, tile)
      geometry.translate(shape.x, shape.z, shape.y)
    } else if (shape.form === 'ball') {
      geometry = new THREE.SphereGeometry(0.5, 10, 6)
      if (shape.finish === 'grille') repeatUVs(geometry.attributes.uv, Math.PI * shape.sx, (Math.PI / 2) * shape.sz)
      geometry.scale(shape.sx, shape.sz, shape.sy)
      geometry.translate(shape.x, shape.z, shape.y)
    } else if (shape.form === 'wedge') {
      geometry = wedgeGeometry(shape)
    } else {
      const from = new THREE.Vector3(shape.from[0], shape.from[2], shape.from[1])
      const to = new THREE.Vector3(shape.to[0], shape.to[2], shape.to[1])
      const along = to.clone().sub(from)
      geometry = new THREE.CylinderGeometry(shape.r2, shape.r, along.length(), shape.r > 4 ? 20 : 8)
      if (shape.finish === 'grille') repeatUVs(geometry.attributes.uv, 2 * shape.r, 2 * shape.r)
      geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), along.normalize()))
      const middle = from.add(to).multiplyScalar(0.5)
      geometry.translate(middle.x, middle.y, middle.z)
    }
    const color = new THREE.Color(shape.color)
    const colors = new Float32Array(geometry.attributes.position.count * 3)
    for (let i = 0; i < colors.length; i += 3) colors.set([color.r, color.g, color.b], i)
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3))
    return geometry
  }

  function baseTemplate(key, w, d, h) {
    const id = `${key}|${w}|${d}|${h}`
    if (!bases.has(id)) {
      const byFinish = new Map()
      for (const shape of baseModelShapes(key, { w, d, h })) {
        if (!byFinish.has(shape.finish)) byFinish.set(shape.finish, [])
        byFinish.get(shape.finish).push(shapeGeometry(shape))
      }
      const pieces = [...byFinish].map(([finish, geometries]) => {
        const geometry = mergeGeometries(geometries)
        for (const one of geometries) one.dispose()
        return { geometry, matrix: new THREE.Matrix4(), material: role => finishMaterial(finish, role) }
      })
      bases.set(id, { id, pieces, size: null })
    }
    return bases.get(id)
  }

  function fileTemplate(fileId, root) {
    root.updateMatrixWorld(true)
    const bounds = new THREE.Box3()
    const pieces = []
    root.traverse((node) => {
      if (!node.isMesh || !node.geometry?.attributes?.position) return
      node.geometry.computeBoundingBox()
      bounds.union(node.geometry.boundingBox.clone().applyMatrix4(node.matrixWorld))
      const mirrored = node.matrixWorld.determinant() < 0
      const roles = new Map()
      pieces.push({
        geometry: node.geometry,
        matrix: node.matrixWorld.clone(),
        roles,
        source: node.material,
        material: (role) => {
          if (!roles.has(role)) {
            const material = look(node.material.clone(), role)
            if (material.metalness > MAX_METALNESS) material.metalness = MAX_METALNESS
            if (mirrored) material.side = THREE.DoubleSide // a mirrored part is inside out
            roles.set(role, material)
          }
          return roles.get(role)
        },
      })
    })
    if (!pieces.length || bounds.isEmpty()) return null
    const size = bounds.getSize(new THREE.Vector3())
    return { id: `file|${fileId}`, pieces, size: [size.x, size.y, size.z], middle: bounds.getCenter(new THREE.Vector3()), floor: bounds.min.y }
  }

  async function load(fileId) {
    const entry = { state: 'loading', template: null }
    files.set(fileId, entry)
    try {
      const [buffer, { GLTFLoader }] = await Promise.all([loadModel(fileId), import('three/examples/jsm/loaders/GLTFLoader.js')])
      const gltf = await new GLTFLoader().parseAsync(buffer, '')
      entry.template = fileTemplate(fileId, gltf.scene)
      entry.state = entry.template ? 'ready' : 'failed'
    } catch {
      entry.state = 'failed'
    }
    if (disposed) { if (entry.template) disposeTemplate(entry.template) } else onChange?.()
  }

  // The template to draw a model part with now: the uploaded model once it is loaded, until then
  // (or when it cannot be read) the base model it falls back to, or null for a box.
  function templateFor(part) {
    if (part.fileId && loadModel) {
      if (!files.has(part.fileId)) void load(part.fileId)
      const { template } = files.get(part.fileId)
      if (template) return template
    }
    if (!hasBaseModel(part.base)) return null
    const [w, d] = acrossAndDeep(part)
    return baseTemplate(part.base, w, d, part.sz)
  }

  // A model turned a quarter has its width along the item's depth.
  const acrossAndDeep = part => (Math.round((part.turn || 0) / 90) % 2 ? [part.sy, part.sx] : [part.sx, part.sy])

  const up = new THREE.Vector3(0, 1, 0)
  // Where one item's copy of a template goes; position is the item's centre in three.js axes.
  function placement(template, part, position) {
    const turn = new THREE.Quaternion().setFromAxisAngle(up, -(((part.rotation || 0) + (part.turn || 0)) * Math.PI) / 180)
    const matrix = new THREE.Matrix4().compose(position, turn, new THREE.Vector3(1, 1, 1))
    matrix.multiply(new THREE.Matrix4().makeTranslation(0, -part.sz / 2, 0))
    if (template.size) {
      const [w, d] = acrossAndDeep(part)
      matrix.multiply(new THREE.Matrix4().makeScale(...fitScale(template.size, [w, part.sz, d], part.fit)))
      matrix.multiply(new THREE.Matrix4().makeTranslation(-template.middle.x, -template.floor, -template.middle.z))
    }
    return matrix
  }

  // Forget built sizes that nothing uses any more (a product's size was changed).
  function prune(usedIds) {
    for (const [id, template] of bases) {
      if (usedIds.has(id)) continue
      for (const piece of template.pieces) piece.geometry.dispose()
      bases.delete(id)
    }
  }

  function disposeMaterial(material) {
    for (const value of Object.values(material)) {
      if (!value?.isTexture) continue
      value.source?.data?.close?.()
      value.dispose()
    }
    material.dispose()
  }
  function disposeTemplate(template) {
    for (const piece of template.pieces) {
      piece.geometry.dispose()
      for (const material of piece.roles?.values() || []) material.dispose()
      if (piece.source) disposeMaterial(piece.source)
    }
  }

  return {
    templateFor,
    placement,
    prune,
    failed: () => [...files].filter(([, entry]) => entry.state === 'failed').map(([id]) => id),
    // Try the failed ones again (back online).
    retry() {
      let any = false
      for (const [id, entry] of files) if (entry.state === 'failed') { files.delete(id); any = true }
      if (any) onChange?.()
    },
    dispose() {
      disposed = true
      prune(new Set())
      for (const { template } of files.values()) if (template) disposeTemplate(template)
      files.clear()
      for (const material of finishes.values()) material.dispose()
    },
  }
}

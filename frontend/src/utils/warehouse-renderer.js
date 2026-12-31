// The WebGL side of the 3D warehouse view. Loaded with a dynamic import() so three.js stays out of
// the main bundle: only people who open the 3D view download it. Everything about what to draw
// lives in warehouse-plan.js; this file only turns that list of boxes into meshes and runs the
// camera. It renders on demand (when the camera moves, the plan changes or the size changes).
import { ROLE_OPACITY } from './warehouse-plan'
import { createModelLibrary } from '@sj-tech-sweden/3d-models/library'
import { createTextures, scaleBoxUVs } from '@sj-tech-sweden/3d-models/textures'
import { look } from './warehouse-models'
import { paintTexture, TEXTURE_TILE_CM } from './warehouse-textures'
import { EYE_HEIGHT_CM, MAX_PITCH, RUN_FACTOR, WALK_SPEED_CM_S, walkStep } from './warehouse-walk'

const FLY_MS = 600
const ease = t => (t < 0.5 ? 2 * t * t : 1 - ((-2 * t + 2) ** 2) / 2)

export function webglSupported() {
  try {
    const canvas = document.createElement('canvas')
    return Boolean(canvas.getContext('webgl2') || canvas.getContext('webgl'))
  } catch {
    return false
  }
}

// Scene axes (x, y on the floor, z up) to three.js axes (y up). Keeping x and mapping y to three's
// z means the view from above matches the 2D map.
const toThree = (x, y, z) => [x, z, y]

export async function createWarehouseRenderer(host, { onPick, onWalk, onContextLost, onEditDrag, onAxes, loadModel, onModelsFailed } = {}) {
  const THREE = await import('three')
  const { OrbitControls } = await import('three/examples/jsm/controls/OrbitControls.js')
  const { RoundedBoxGeometry } = await import('three/examples/jsm/geometries/RoundedBoxGeometry.js')
  const { mergeGeometries } = await import('three/examples/jsm/utils/BufferGeometryUtils.js')

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap
  // The layout does not move, only the camera, so the shadows are drawn once per plan, not per frame.
  renderer.shadowMap.autoUpdate = false
  host.appendChild(renderer.domElement)
  renderer.domElement.style.display = 'block'
  renderer.domElement.style.touchAction = 'none'

  const scene = new THREE.Scene()
  scene.add(new THREE.AmbientLight(0xffffff, 1.1))
  const sun = new THREE.DirectionalLight(0xffffff, 1.6)
  sun.position.set(300, 800, 400)
  sun.castShadow = true
  const small = typeof matchMedia === 'function' && matchMedia('(pointer: coarse), (max-width: 700px)').matches
  sun.shadow.mapSize.set(small ? 1024 : 2048, small ? 1024 : 2048)
  sun.shadow.bias = -0.0005
  scene.add(sun)
  scene.add(sun.target)

  const camera = new THREE.PerspectiveCamera(45, 1, 5, 20000)
  camera.position.set(0, 600, 800)
  const controls = new OrbitControls(camera, renderer.domElement)
  controls.maxPolarAngle = Math.PI * 0.495 // never below the floor
  controls.screenSpacePanning = true

  const content = new THREE.Group()
  scene.add(content)
  const materials = new Map()
  let frame = 0
  let flight = null
  let disposed = false

  function render() {
    frame = 0
    if (disposed) return
    scaleHandles()
    renderer.render(scene, camera)
    reportAxes()
  }
  // Where the plan's X and Y run on the screen now (unit steps right and down), for the compass.
  let axesKey = ''
  const axisDir = new THREE.Vector3()
  function reportAxes() {
    if (!onAxes) return
    camera.updateMatrixWorld()
    const out = {}
    for (const [name, x, up, z] of [['x', 1, 0, 0], ['y', 0, 0, 1], ['z', 0, 1, 0]]) {
      axisDir.set(x, up, z).transformDirection(camera.matrixWorldInverse)
      out[name] = [Number(axisDir.x.toFixed(2)), Number((-axisDir.y).toFixed(2))]
    }
    const key = JSON.stringify(out)
    if (key !== axesKey) { axesKey = key; onAxes(out) }
  }
  function requestRender() {
    if (!frame && !disposed) frame = requestAnimationFrame(render)
  }
  controls.addEventListener('change', requestRender)

  function resize() {
    const width = Math.max(host.clientWidth, 1)
    const height = Math.max(host.clientHeight, 1)
    renderer.setSize(width, height, false)
    renderer.domElement.style.width = `${width}px`
    renderer.domElement.style.height = `${height}px`
    camera.aspect = width / height
    camera.updateProjectionMatrix()
    requestRender()
  }
  const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(resize)
  observer?.observe(host)
  resize()

  const textures = createTextures(THREE, paintTexture)
  const { textureFor } = textures

  function material(color, role, own = 1, textureKind = null) {
    const key = `${color}|${role}|${own}|${textureKind}`
    if (!materials.has(key)) {
      const opacity = (ROLE_OPACITY[role] ?? 1) * own
      materials.set(key, new THREE.MeshStandardMaterial({
        color, map: textureFor(textureKind), roughness: 0.75, metalness: textureKind === 'metal' ? 0.5 : 0.05, transparent: opacity < 1, opacity, depthWrite: opacity >= 1,
        emissive: role === 'highlight' ? color : 0x000000, emissiveIntensity: role === 'highlight' ? 0.35 : 0,
      }))
    }
    return materials.get(key)
  }

  function badge(text) {
    const canvas = document.createElement('canvas')
    canvas.width = 96
    canvas.height = 96
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = '#11181d'
    ctx.beginPath()
    ctx.arc(48, 48, 44, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = '#fff'
    ctx.font = 'bold 44px sans-serif'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(text, 48, 52)
    const texture = new THREE.CanvasTexture(canvas)
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, depthTest: false, sizeAttenuation: false }))
    sprite.scale.set(0.05, 0.05, 1)
    sprite.renderOrder = 10
    return sprite
  }

  function disposeNode(node) {
    node.geometry?.dispose?.()
    if (node.isSprite) { node.material.map?.dispose(); node.material.dispose() }
    if (node.isLineSegments) node.material.dispose()
  }

  // What is on screen, by a stable key per part, so a new plan only touches what changed (a drag
  // moves one location; the other hundreds of meshes keep their geometry).
  let shown = new Map() // key -> { objects: [mesh, lines?], geo }
  function release(entry) {
    for (const object of entry.objects) {
      content.remove(object)
      object.traverse(disposeNode)
    }
  }
  function clear() {
    for (const entry of shown.values()) release(entry)
    shown = new Map()
    for (const batch of batches.values()) releaseBatch(batch)
    batches = new Map()
  }

  // Things drawn as models: one instanced mesh per surface of a model, for all items that share
  // the model and the way they are shown (solid, dimmed, highlighted).
  const models = createModelLibrary(THREE, { mergeGeometries, textureFor, look, loadFile: loadModel, onChange: modelsChanged })
  let batches = new Map() // `${template}|${role}` -> { count, meshes }
  let current = null // the last plan, to draw again when a model has loaded
  let failedKey = ''
  function modelsChanged() {
    if (disposed) return
    if (current) setPlan(current.plan, current.bounds)
    const failed = models.failed()
    if (failed.join() !== failedKey) { failedKey = failed.join(); onModelsFailed?.(failed) }
  }
  function releaseBatch(batch) {
    for (const mesh of batch.meshes) {
      content.remove(mesh)
      mesh.dispose() // the instances only: the geometry and materials belong to the model library
    }
  }
  function setBatches(groups) {
    const next = new Map()
    for (const [key, { template, role, parts }] of groups) {
      let batch = batches.get(key)
      if (batch && (batch.count !== parts.length || batch.template !== template)) batch = null
      if (batch) batches.delete(key)
      else {
        batch = { count: parts.length, template, meshes: template.pieces.map(piece => new THREE.InstancedMesh(piece.geometry, piece.material(role), parts.length)) }
        for (const mesh of batch.meshes) {
          mesh.castShadow = (ROLE_OPACITY[role] ?? 1) >= 0.99
          mesh.receiveShadow = mesh.castShadow
          content.add(mesh)
        }
      }
      const instances = parts.map(p => ({ zoneId: p.zoneId, deviceIds: p.deviceIds, itemId: p.itemId, role: p.role }))
      parts.forEach((p, i) => {
        const placed = models.placement(template, p, new THREE.Vector3(...toThree(p.cx, p.cy, p.cz)))
        batch.meshes.forEach((mesh, j) => mesh.setMatrixAt(i, placed.clone().multiply(template.pieces[j].matrix)))
      })
      for (const mesh of batch.meshes) {
        mesh.userData = { instances }
        mesh.instanceMatrix.needsUpdate = true
        mesh.computeBoundingSphere() // for culling and picking
      }
      next.set(key, batch)
    }
    for (const batch of batches.values()) releaseBatch(batch)
    batches = next
    models.prune(new Set([...groups.values()].map(group => group.template.id)))
  }
  // What was hit: an instanced mesh knows its items by number, any other mesh is one thing.
  const dataOf = hit => (hit.instanceId != null ? hit.object.userData.instances?.[hit.instanceId] : hit.object.userData) || {}
  const solid = (hit) => { const { role } = dataOf(hit); return role && role !== 'shell' }
  const hitSolid = hits => hits.find(solid)
  // What is seen through a wall is picked, not the wall in front of it.
  const hitThrough = hits => hits.find(hit => solid(hit) && !dataOf(hit).seeThrough) || hitSolid(hits)

  // Shadows are cast by solid parts only (not by the see-through shells), and the light's view is
  // sized to the layout so the shadow map is not spread over empty ground.
  function fitSun(bounds) {
    if (!bounds) return
    const cx = (bounds.min.x + bounds.max.x) / 2
    const cy = (bounds.min.y + bounds.max.y) / 2
    const radius = Math.max(Math.hypot(bounds.max.x - bounds.min.x, bounds.max.y - bounds.min.y, bounds.max.z - bounds.min.z) / 2, 100)
    sun.target.position.set(cx, 0, cy)
    sun.position.set(cx + radius * 0.4, radius * 1.2, cy + radius * 0.8)
    renderer.shadowMap.needsUpdate = true
    const cam = sun.shadow.camera
    cam.left = -radius
    cam.right = radius
    cam.top = radius
    cam.bottom = -radius
    cam.near = 1
    cam.far = radius * 4
    cam.updateProjectionMatrix()
  }

  // A floor of any outline: the shape in the plan's x, y extruded up by the part's thickness.
  function polyGeometry(p) {
    const ring = points => points.map(([x, y]) => new THREE.Vector2(x, -y))
    const shape = new THREE.Shape(ring(p.outline))
    for (const hole of p.holes || []) shape.holes.push(new THREE.Path(ring(hole)))
    const geometry = new THREE.ExtrudeGeometry(shape, { depth: p.sz, bevelEnabled: false })
    geometry.rotateX(-Math.PI / 2)
    geometry.translate(0, -p.sz / 2, 0)
    return geometry
  }

  function buildPart(p, x, y, z) {
    if (p.kind === 'badge') {
      const sprite = badge(p.text)
      sprite.position.set(x, y, z)
      sprite.userData = { itemId: p.itemId }
      return { objects: [sprite], geo: `badge|${p.text}` }
    }
    const geometry = p.kind === 'poly'
      ? polyGeometry(p)
      : p.rounded > 0 && Math.min(p.sx, p.sy, p.sz) > p.rounded * 2
      ? new RoundedBoxGeometry(p.sx, p.sz, p.sy, 3, p.rounded)
      : new THREE.BoxGeometry(p.sx, p.sz, p.sy)
    const rounded = p.rounded > 0 && geometry instanceof RoundedBoxGeometry
    const textureKind = rounded || p.kind === 'poly' ? null : p.texture
    if (textureKind) scaleBoxUVs(geometry.attributes.uv, p.sx, p.sz, p.sy, TEXTURE_TILE_CM[textureKind])
    const mesh = new THREE.Mesh(geometry, material(p.color, p.role, p.opacity ?? 1, textureKind))
    const solid = (ROLE_OPACITY[p.role] ?? 1) * (p.opacity ?? 1) >= 0.99
    mesh.castShadow = solid && p.part !== 'floor'
    mesh.receiveShadow = solid || p.part === 'floor'
    const objects = [mesh]
    if (p.dashed) {
      const lines = new THREE.LineSegments(
        new THREE.EdgesGeometry(geometry),
        new THREE.LineDashedMaterial({ color: 0xffffff, dashSize: 3, gapSize: 2, transparent: true, opacity: 0.7 }),
      )
      lines.computeLineDistances()
      objects.push(lines)
    }
    return { objects, geo: geoSignature(p) }
  }

  // What the shape of a part depends on; a part whose signature is unchanged keeps its geometry.
  const geoSignature = p => `${p.kind === 'poly' ? JSON.stringify([p.outline, p.holes]) : ''}|${p.sx}|${p.sy}|${p.sz}|${p.rounded || 0}|${p.texture || ''}|${p.dashed ? 1 : 0}|${p.part === 'floor' ? 1 : 0}`
  const keyOf = (p, seen) => {
    const base = `${p.kind === 'badge' ? 'b' : 'm'}|${p.zoneId ?? ''}|${p.itemId ?? ''}|${p.part ?? ''}`
    const n = seen.get(base) || 0
    seen.set(base, n + 1)
    return `${base}|${n}`
  }

  function place(entry, p, x, y, z) {
    const [mesh, lines] = entry.objects
    mesh.position.set(x, y, z)
    if (p.kind === 'badge') { mesh.userData = { itemId: p.itemId }; return }
    mesh.rotation.y = -((p.rotation || 0) * Math.PI) / 180
    mesh.userData = { zoneId: p.zoneId, deviceIds: p.deviceIds, itemId: p.itemId, role: p.role, seeThrough: p.opacity < 0.5 }
    mesh.material = material(p.color, p.role, p.opacity ?? 1, entry.rounded ? null : p.texture)
    if (lines) { lines.position.copy(mesh.position); lines.rotation.copy(mesh.rotation) }
  }

  function setPlan(plan, bounds) {
    current = { plan, bounds }
    fitSun(bounds)
    renderer.shadowMap.needsUpdate = true
    const next = new Map()
    const seen = new Map()
    const groups = new Map()
    for (let p of plan.parts) {
      if (p.kind === 'model') {
        const template = models.templateFor(p)
        if (template) {
          const id = `${template.id}|${p.role}`
          if (!groups.has(id)) groups.set(id, { template, role: p.role, parts: [] })
          groups.get(id).parts.push(p)
          continue
        }
        p = { ...p, kind: 'box' } // still loading, or not readable
      }
      const key = keyOf(p, seen)
      const [x, y, z] = toThree(p.cx, p.cy, p.cz)
      let entry = shown.get(key)
      if (entry && entry.geo === (p.kind === 'badge' ? `badge|${p.text}` : geoSignature(p))) {
        shown.delete(key)
      } else {
        if (entry) { release(entry); shown.delete(key) }
        entry = buildPart(p, x, y, z)
        for (const object of entry.objects) content.add(object)
        entry.rounded = p.kind === 'poly' || (p.rounded > 0 && entry.objects[0].geometry instanceof RoundedBoxGeometry)
      }
      place(entry, p, x, y, z)
      next.set(key, entry)
    }
    for (const entry of shown.values()) release(entry)
    shown = next
    setBatches(groups)
    requestRender()
  }

  function step(now) {
    if (!flight || disposed) return
    const t = Math.min((now - flight.start) / FLY_MS, 1)
    const k = ease(t)
    camera.position.lerpVectors(flight.fromPos, flight.toPos, k)
    controls.target.lerpVectors(flight.fromTarget, flight.toTarget, k)
    controls.update()
    render()
    if (t < 1) requestAnimationFrame(step)
    else flight = null
  }

  // Move the camera to a framing from framingFor(); animated unless asked not to (or reduced motion).
  function flyTo(framing, animate = true) {
    if (!framing) return
    const toPos = new THREE.Vector3(...toThree(framing.position.x, framing.position.y, framing.position.z))
    const toTarget = new THREE.Vector3(...toThree(framing.target.x, framing.target.y, framing.target.z))
    const reduced = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches
    if (!animate || reduced) {
      camera.position.copy(toPos)
      controls.target.copy(toTarget)
      controls.update()
      requestRender()
      return
    }
    flight = { start: performance.now(), fromPos: camera.position.clone(), fromTarget: controls.target.clone(), toPos, toTarget }
    requestAnimationFrame(step)
  }

  // A tap or click that did not drag picks the nearest thing that is not a see-through shell.
  const raycaster = new THREE.Raycaster()
  let down = null
  const onDown = (event) => { down = { x: event.clientX, y: event.clientY } }
  const onUp = (event) => {
    if (!down || Math.hypot(event.clientX - down.x, event.clientY - down.y) > 5) return
    const rect = renderer.domElement.getBoundingClientRect()
    const pointer = new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1, -(((event.clientY - rect.top) / rect.height) * 2 - 1))
    raycaster.setFromCamera(pointer, camera)
    const hit = hitThrough(raycaster.intersectObjects(content.children, false))
    // Walking: a tap on nothing (floor, wall, a tiny look-drag) must not clear the selection and
    // send you back to the start.
    if (!hit && walk) return
    onPick?.(hit ? { zoneId: dataOf(hit).zoneId ?? null, deviceIds: dataOf(hit).deviceIds || [], itemId: dataOf(hit).itemId ?? null } : null)
  }
  renderer.domElement.addEventListener('pointerdown', onDown)
  renderer.domElement.addEventListener('pointerup', onUp)
  const lost = (event) => { event.preventDefault(); onContextLost?.() }
  renderer.domElement.addEventListener('webglcontextlost', lost)

  // --- Editing ---------------------------------------------------------------------------
  // In edit mode the selected location shows drag handles (edge, height, turn) and can itself be
  // dragged along the floor. The renderer only works out where the pointer is, in scene
  // coordinates, and reports it; layout-editor.js decides what that does to the location.
  const editGroup = new THREE.Group()
  scene.add(editGroup)
  // Drawing aids on top of the scene: the outline being drawn and the distances to what is nearby.
  const overlayGroup = new THREE.Group()
  scene.add(overlayGroup)
  function textSprite(text) {
    const canvas = document.createElement('canvas')
    canvas.width = 192
    canvas.height = 64
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = 'rgba(17, 24, 29, 0.85)'
    ctx.beginPath()
    ctx.roundRect(2, 8, 188, 48, 14)
    ctx.fill()
    ctx.fillStyle = '#fff'
    ctx.font = 'bold 30px sans-serif'
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillText(text, 96, 33)
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), depthTest: false, sizeAttenuation: false }))
    sprite.scale.set(0.12, 0.04, 1)
    sprite.renderOrder = 12
    return sprite
  }
  function setOverlay(overlay) {
    for (const child of [...overlayGroup.children]) {
      overlayGroup.remove(child)
      child.geometry?.dispose?.()
      if (child.material) { child.material.map?.dispose?.(); child.material.dispose() }
    }
    const dot = (point, color, size = 1) => {
      const mesh = new THREE.Mesh(new THREE.SphereGeometry(1, 12, 8), new THREE.MeshBasicMaterial({ color, depthTest: false, transparent: true, opacity: 0.95 }))
      mesh.position.set(...toThree(point.x, point.y, point.z ?? 0.5))
      mesh.renderOrder = 11
      mesh.userData = { dot: size }
      overlayGroup.add(mesh)
    }
    const line = (points, color, dashed = false) => {
      if (points.length < 2) return
      const material = dashed
        ? new THREE.LineDashedMaterial({ color, dashSize: 8, gapSize: 6, depthTest: false })
        : new THREE.LineBasicMaterial({ color, depthTest: false })
      const mesh = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points.map(p => new THREE.Vector3(...toThree(p.x, p.y, p.z ?? 0.5)))), material)
      if (dashed) mesh.computeLineDistances()
      mesh.renderOrder = 11
      overlayGroup.add(mesh)
    }
    const sketch = overlay?.sketch
    if (sketch?.points?.length) {
      line(sketch.points, 0x8e24aa)
      if (sketch.hover) line([sketch.points[sketch.points.length - 1], sketch.hover], 0x8e24aa, true)
      sketch.points.forEach((point, i) => dot(point, i === 0 ? 0xf9a825 : 0x8e24aa, i === 0 ? 1.4 : 1))
    }
    for (const measure of overlay?.measures || []) {
      line([measure.from, measure.to], 0xff6d00)
      dot(measure.from, 0xff6d00, 0.5)
      dot(measure.to, 0xff6d00, 0.5)
      const tag = textSprite(measure.label)
      tag.position.set(...toThree((measure.from.x + measure.to.x) / 2, (measure.from.y + measure.to.y) / 2, (measure.from.z ?? 0.5) + 4))
      overlayGroup.add(tag)
    }
    requestRender()
  }
  // The picture to trace over: a flat, see-through plane just above the floor, under everything else.
  let referenceMesh = null
  let referenceUrl = null
  let referenceLoad = 0
  function clearReference() {
    if (!referenceMesh) return
    scene.remove(referenceMesh)
    referenceMesh.geometry.dispose()
    referenceMesh.material.map?.dispose()
    referenceMesh.material.dispose()
    referenceMesh = null
  }
  function placeReference(ref) {
    const aspect = referenceMesh.userData.aspect
    const depth = ref.width / aspect
    referenceMesh.geometry.dispose()
    referenceMesh.geometry = new THREE.PlaneGeometry(ref.width, depth).rotateX(-Math.PI / 2)
    referenceMesh.position.set(...toThree(ref.x + ref.width / 2, ref.y + depth / 2, (ref.z || 0) + 0.2))
    referenceMesh.rotation.y = -((ref.rotation || 0) * Math.PI) / 180
    referenceMesh.material.opacity = ref.opacity ?? 0.6
    requestRender()
  }
  // ref: { url, x, y, width, rotation, opacity } or null. The url is loaded once; moving or fading the picture reuses it.
  function setReference(ref) {
    if (!ref || !ref.url) {
      referenceLoad++
      referenceUrl = null
      clearReference()
      requestRender()
      return
    }
    if (referenceMesh && referenceUrl === ref.url) {
      placeReference(ref)
      return
    }
    referenceUrl = ref.url
    const load = ++referenceLoad
    new THREE.TextureLoader().load(ref.url, (texture) => {
      if (load !== referenceLoad) { texture.dispose(); return }
      clearReference()
      texture.colorSpace = THREE.SRGBColorSpace
      const aspect = texture.image.width / texture.image.height || 1
      referenceMesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false, side: THREE.DoubleSide }))
      referenceMesh.userData = { aspect, reference: true }
      referenceMesh.renderOrder = -1
      scene.add(referenceMesh)
      placeReference(ref)
    }, undefined, () => { if (load === referenceLoad) referenceUrl = null })
  }
  const sketchPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)
  let edit = null // { zoneId, handles }
  let drawing = false // drawing a new location on the floor
  let drawZ = 0 // the height of the floor that is drawn on
  let drawKind = 'rect' // 'rect': drag out a rectangle; 'poly': click the corners of an outline
  let drag = null // { id, plane, normal }
  const HANDLE_COLOR = { resize: 0x1976d2, height: 0x2e7d32, rotate: 0xf9a825, vertex: 0x8e24aa, midpoint: 0xce93d8, opening: 0x00acc1 }

  function setEdit(next) {
    for (const child of [...editGroup.children]) {
      editGroup.remove(child)
      child.geometry?.dispose()
      child.material?.dispose()
    }
    edit = next && next.zoneId != null ? next : null
    if (edit) {
      for (const handle of edit.handles || []) {
        const mesh = new THREE.Mesh(
          // Solid shapes so they are easy to hit: a ball for an edge, a taller one for the height, a diamond to turn.
          handle.kind === 'rotate' ? new THREE.OctahedronGeometry(1.3) : new THREE.SphereGeometry(1, 16, 12),
          new THREE.MeshBasicMaterial({ color: HANDLE_COLOR[handle.kind] || 0x1976d2, depthTest: false, transparent: true, opacity: 0.95 }),
        )
        mesh.position.set(...toThree(handle.x, handle.y, handle.z))
        mesh.renderOrder = 10
        mesh.userData = { handleId: handle.id, kind: handle.kind }
        editGroup.add(mesh)
      }
    }
    renderer.domElement.style.cursor = edit || drawing ? 'crosshair' : ''
    requestRender()
  }
  // Draw mode: a drag anywhere on the floor reports the corner points of a new location.
  function setDraw(on, kind = 'rect', z = 0) {
    drawing = Boolean(on)
    drawZ = z || 0
    sketchPlane.constant = -drawZ
    drawKind = kind === 'poly' || kind === 'points' ? kind : 'rect'
    renderer.domElement.style.cursor = edit || drawing ? 'crosshair' : ''
  }

  // The handles keep about the same size on screen however far the camera is (see scaleHandles).
  function scaleHandles() {
    for (const mesh of overlayGroup.children) if (mesh.userData.dot) mesh.scale.setScalar(Math.max(camera.position.distanceTo(mesh.position) / 110, 1) * mesh.userData.dot)
    for (const mesh of editGroup.children) mesh.scale.setScalar(Math.max(camera.position.distanceTo(mesh.position) / 70, 1.5) * (mesh.userData.kind === 'midpoint' ? 0.65 : 1))
  }

  const toScene = v => ({ x: v.x, y: v.z, z: v.y })
  function pointerRay(event) {
    const rect = renderer.domElement.getBoundingClientRect()
    raycaster.setFromCamera(new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1, -(((event.clientY - rect.top) / rect.height) * 2 - 1)), camera)
    return raycaster.ray
  }
  function editPoint(event) {
    const hit = new THREE.Vector3()
    return pointerRay(event).intersectPlane(drag.plane, hit) ? toScene(hit) : null
  }
  function planeFor(id, anchor) {
    if (id === 'top') {
      // Height is dragged on a plane standing up through the handle, facing the camera.
      const toward = new THREE.Vector3(camera.position.x - anchor.x, 0, camera.position.z - anchor.z)
      if (toward.lengthSq() < 1e-6) toward.set(0, 0, 1)
      return new THREE.Plane().setFromNormalAndCoplanarPoint(toward.normalize(), new THREE.Vector3(...toThree(anchor.x, anchor.y, anchor.z)))
    }
    return new THREE.Plane(new THREE.Vector3(0, 1, 0), -anchor.z)
  }
  function editDown(event) {
    if (!(edit || drawing) || event.button !== 0 || walk) return
    pointerRay(event)
    let id = null
    let anchor = null
    const handleHit = drawing ? null : raycaster.intersectObjects(editGroup.children, false)[0]
    if (drawing && drawKind !== 'rect') {
      // Clicking corners: the camera keeps orbiting on a drag, a click that did not move adds a point.
      down = null
      drag = { id: 'sketch', plane: planeFor('sketch', { x: 0, y: 0, z: drawZ }), pointerId: event.pointerId, passive: true, from: { x: event.clientX, y: event.clientY } }
      return
    }
    if (drawing) {
      id = 'draw'
      anchor = { x: 0, y: 0, z: drawZ }
    } else if (handleHit) {
      id = handleHit.object.userData.handleId
      const handle = edit.handles.find(item => item.id === id)
      anchor = { x: handle.x, y: handle.y, z: handle.z }
    } else {
      const body = edit && hitSolid(raycaster.intersectObjects(content.children, false))
      const grabbed = body && dataOf(body)
      // A device being edited is grabbed by its own parts; a location by its own (not what stands in it).
      const mine = body && (edit.itemId != null ? grabbed.itemId === edit.itemId : grabbed.zoneId === edit.zoneId && !grabbed.itemId)
      if (mine) {
        id = 'body'
        anchor = { x: toScene(body.point).x, y: toScene(body.point).y, z: edit.baseZ ?? 0 }
      }
    }
    if (id == null) return
    down = null
    // Ours: no orbiting, no pick, until the pointer is let go.
    event.stopImmediatePropagation()
    event.preventDefault()
    drag = { id, plane: planeFor(id, anchor), pointerId: event.pointerId }
    controls.enabled = false
    try { renderer.domElement.setPointerCapture(event.pointerId) } catch { /* no capture: the window still gets the moves */ }
    const point = editPoint(event)
    if (point) onEditDrag?.({ phase: 'start', id, point })
  }
  function editMove(event) {
    if (!drag && drawing && drawKind !== 'rect') {
      drag = null
      const hit = new THREE.Vector3()
      if (pointerRay(event).intersectPlane(sketchPlane, hit)) onEditDrag?.({ phase: 'hover', id: 'sketch', point: toScene(hit) })
      return
    }
    if (!drag || drag.passive) return
    const point = editPoint(event)
    if (point) onEditDrag?.({ phase: 'move', id: drag.id, point })
  }
  function editUp(event) {
    if (!drag) return
    if (drag.passive) {
      const moved = Math.hypot(event.clientX - drag.from.x, event.clientY - drag.from.y)
      const point = editPoint(event)
      drag = null
      if (moved < 6 && point) onEditDrag?.({ phase: 'end', id: 'sketch', point })
      return
    }
    const point = editPoint(event)
    const id = drag.id
    drag = null
    controls.enabled = !walk
    try { renderer.domElement.releasePointerCapture(event.pointerId) } catch { /* already released */ }
    onEditDrag?.({ phase: 'end', id, point })
  }
  renderer.domElement.addEventListener('pointerdown', editDown, true)
  renderer.domElement.addEventListener('pointermove', editMove)
  renderer.domElement.addEventListener('pointerup', editUp)
  renderer.domElement.addEventListener('pointercancel', editUp)

  // --- Walking ---------------------------------------------------------------------------
  // First person: the camera stands at eye height on the floor, you drag to look and move with
  // the keys (or the on-screen buttons on a phone). Orbiting is off while walking.
  let walk = null // { x, y, yaw, pitch, colliders, bounds }
  const keys = new Set()
  const pad = { forward: 0, right: 0, run: false }
  let walkFrame = 0
  let walkLast = 0

  function applyWalkCamera() {
    camera.position.set(...toThree(walk.x, walk.y, walk.z + EYE_HEIGHT_CM))
    camera.rotation.set(walk.pitch, walk.yaw, 0, 'YXZ')
  }

  function axis(positive, negative, padValue) {
    const value = (keys.has(positive[0]) || keys.has(positive[1]) ? 1 : 0) - (keys.has(negative[0]) || keys.has(negative[1]) ? 1 : 0) + padValue
    return Math.max(-1, Math.min(1, value))
  }

  function walkTick(now) {
    walkFrame = 0
    if (!walk || disposed) return
    const dt = Math.min((now - walkLast) / 1000, 0.1)
    walkLast = now
    const forward = axis(['w', 'arrowup'], ['s', 'arrowdown'], pad.forward)
    const right = axis(['d', 'arrowright'], ['a', 'arrowleft'], pad.right)
    if (!forward && !right) return
    const speed = WALK_SPEED_CM_S * (keys.has('shift') || pad.run ? RUN_FACTOR : 1) * dt
    Object.assign(walk, walkStep(walk, { forward: forward * speed, right: right * speed }, walk.yaw, walk.colliders, walk.bounds, undefined, walk.walls, walk.surfaces))
    onWalk?.({ x: walk.x, y: walk.y, z: walk.z })
    applyWalkCamera()
    render()
    walkFrame = requestAnimationFrame(walkTick)
  }

  function kickWalk() {
    if (!walk || walkFrame) return
    walkLast = performance.now()
    walkFrame = requestAnimationFrame(walkTick)
  }

  const typing = target => target instanceof HTMLElement && (target.isContentEditable || /^(input|textarea|select)$/i.test(target.tagName))
  const onKeyDown = (event) => {
    if (!walk || typing(event.target)) return
    // Ctrl/Cmd/Alt shortcuts (save, select all, find) are the browser's, not movement. Cmd also
    // swallows the key-up of the letter, so drop what is held rather than keep walking.
    if (event.ctrlKey || event.metaKey || event.altKey) { keys.clear(); return }
    const key = event.key.toLowerCase()
    if (!['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright', 'shift'].includes(key)) return
    event.preventDefault()
    keys.add(key)
    kickWalk()
  }
  const onKeyUp = (event) => { keys.delete(event.key.toLowerCase()) }
  const onBlur = () => { keys.clear() }

  // Dragging moves the view as if you grabbed the world: drag right to look left, down to look up.
  let lookFrom = null
  const onLookDown = (event) => { lookFrom = { x: event.clientX, y: event.clientY } }
  const onLookMove = (event) => {
    if (!walk || !lookFrom || !(event.buttons & 1 || event.pointerType === 'touch')) return
    walk.yaw += (event.clientX - lookFrom.x) * 0.005
    walk.pitch = Math.max(-MAX_PITCH, Math.min(MAX_PITCH, walk.pitch + (event.clientY - lookFrom.y) * 0.005))
    lookFrom = { x: event.clientX, y: event.clientY }
    applyWalkCamera()
    requestRender()
  }
  const onLookUp = () => { lookFrom = null }

  // `surfaces` are the floors, stairs and elevators (see walkSurfaces); without them the ground is flat.
  function startWalk(start, colliders, bounds, walls, surfaces) {
    flight = null
    controls.enabled = false
    walk = { x: start.x, y: start.y, z: start.z || 0, yaw: start.yaw || 0, pitch: start.pitch || 0, colliders: colliders || [], bounds: bounds || null, walls: walls || [], surfaces: surfaces || null }
    camera.fov = 70
    camera.near = 2
    camera.updateProjectionMatrix()
    applyWalkCamera()
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('keyup', onKeyUp)
    window.addEventListener('blur', onBlur)
    renderer.domElement.addEventListener('pointerdown', onLookDown)
    renderer.domElement.addEventListener('pointermove', onLookMove)
    window.addEventListener('pointerup', onLookUp)
    requestRender()
  }

  function stopWalk() {
    if (!walk) return
    walk = null
    keys.clear()
    pad.forward = 0
    pad.right = 0
    pad.run = false
    if (walkFrame) cancelAnimationFrame(walkFrame)
    walkFrame = 0
    window.removeEventListener('keydown', onKeyDown)
    window.removeEventListener('keyup', onKeyUp)
    window.removeEventListener('blur', onBlur)
    renderer.domElement.removeEventListener('pointerdown', onLookDown)
    renderer.domElement.removeEventListener('pointermove', onLookMove)
    window.removeEventListener('pointerup', onLookUp)
    camera.fov = 45
    camera.near = 5
    camera.rotation.set(0, 0, 0)
    camera.updateProjectionMatrix()
    controls.enabled = true
    requestRender()
  }

  // An elevator takes you to another height, on the same spot.
  function rideTo(z) {
    if (!walk) return
    walk.z = z
    applyWalkCamera()
    requestRender()
  }

  // The on-screen buttons: each is held down to move, so they set a direction and a speed.
  function setMove(state) {
    Object.assign(pad, state)
    kickWalk()
  }

  function dispose() {
    disposed = true
    if (frame) cancelAnimationFrame(frame)
    observer?.disconnect()
    renderer.domElement.removeEventListener('pointerdown', onDown)
    renderer.domElement.removeEventListener('pointerup', onUp)
    renderer.domElement.removeEventListener('pointerdown', editDown, true)
    renderer.domElement.removeEventListener('pointermove', editMove)
    renderer.domElement.removeEventListener('pointerup', editUp)
    renderer.domElement.removeEventListener('pointercancel', editUp)
    renderer.domElement.removeEventListener('webglcontextlost', lost)
    clearReference()
    controls.dispose()
    clear()
    models.dispose()
    stopWalk()
    for (const m of materials.values()) m.dispose()
    textures.dispose()
    renderer.dispose()
    renderer.domElement.remove()
  }

  return { setPlan, flyTo, resize, dispose, startWalk, stopWalk, rideTo, setMove, setEdit, setDraw, setOverlay, setReference, retryModels: models.retry, isWalking: () => walk != null }
}

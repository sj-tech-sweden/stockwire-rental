// The WebGL side of the 3D warehouse view. Loaded with a dynamic import() so three.js stays out of
// the main bundle: only people who open the 3D view download it. Everything about what to draw
// lives in warehouse-plan.js; this file only turns that list of boxes into meshes and runs the
// camera. It renders on demand (when the camera moves, the plan changes or the size changes).
import { ROLE_OPACITY } from './warehouse-plan'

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

export async function createWarehouseRenderer(host, { onPick, onContextLost } = {}) {
  const THREE = await import('three')
  const { OrbitControls } = await import('three/examples/jsm/controls/OrbitControls.js')
  const { RoundedBoxGeometry } = await import('three/examples/jsm/geometries/RoundedBoxGeometry.js')

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
  host.appendChild(renderer.domElement)
  renderer.domElement.style.display = 'block'
  renderer.domElement.style.touchAction = 'none'

  const scene = new THREE.Scene()
  scene.add(new THREE.AmbientLight(0xffffff, 1.1))
  const sun = new THREE.DirectionalLight(0xffffff, 1.6)
  sun.position.set(300, 800, 400)
  scene.add(sun)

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
    if (!disposed) renderer.render(scene, camera)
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

  function material(color, role, own = 1) {
    const key = `${color}|${role}|${own}`
    if (!materials.has(key)) {
      const opacity = (ROLE_OPACITY[role] ?? 1) * own
      materials.set(key, new THREE.MeshStandardMaterial({
        color, roughness: 0.75, metalness: 0.05, transparent: opacity < 1, opacity, depthWrite: opacity >= 1,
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

  function clear() {
    for (const child of [...content.children]) {
      content.remove(child)
      child.traverse((node) => {
        node.geometry?.dispose?.()
        if (node.isSprite) { node.material.map?.dispose(); node.material.dispose() }
        if (node.isLineSegments) node.material.dispose()
      })
    }
  }

  function setPlan(plan) {
    clear()
    for (const p of plan.parts) {
      const [x, y, z] = toThree(p.cx, p.cy, p.cz)
      if (p.kind === 'badge') {
        const sprite = badge(p.text)
        sprite.position.set(x, y, z)
        sprite.userData = { itemId: p.itemId }
        content.add(sprite)
        continue
      }
      const geometry = p.rounded > 0 && Math.min(p.sx, p.sy, p.sz) > p.rounded * 2
        ? new RoundedBoxGeometry(p.sx, p.sz, p.sy, 3, p.rounded)
        : new THREE.BoxGeometry(p.sx, p.sz, p.sy)
      const mesh = new THREE.Mesh(geometry, material(p.color, p.role, p.opacity ?? 1))
      mesh.position.set(x, y, z)
      mesh.rotation.y = -((p.rotation || 0) * Math.PI) / 180
      mesh.userData = { zoneId: p.zoneId, deviceIds: p.deviceIds, itemId: p.itemId, role: p.role }
      content.add(mesh)
      if (p.dashed) {
        const lines = new THREE.LineSegments(
          new THREE.EdgesGeometry(geometry),
          new THREE.LineDashedMaterial({ color: 0xffffff, dashSize: 3, gapSize: 2, transparent: true, opacity: 0.7 }),
        )
        lines.computeLineDistances()
        lines.position.copy(mesh.position)
        lines.rotation.copy(mesh.rotation)
        content.add(lines)
      }
    }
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
    const hit = raycaster.intersectObjects(content.children, false).find(h => h.object.userData?.role && h.object.userData.role !== 'shell')
    onPick?.(hit ? { zoneId: hit.object.userData.zoneId ?? null, deviceIds: hit.object.userData.deviceIds || [] } : null)
  }
  renderer.domElement.addEventListener('pointerdown', onDown)
  renderer.domElement.addEventListener('pointerup', onUp)
  const lost = (event) => { event.preventDefault(); onContextLost?.() }
  renderer.domElement.addEventListener('webglcontextlost', lost)

  function dispose() {
    disposed = true
    if (frame) cancelAnimationFrame(frame)
    observer?.disconnect()
    renderer.domElement.removeEventListener('pointerdown', onDown)
    renderer.domElement.removeEventListener('pointerup', onUp)
    renderer.domElement.removeEventListener('webglcontextlost', lost)
    controls.dispose()
    clear()
    for (const m of materials.values()) m.dispose()
    renderer.dispose()
    renderer.domElement.remove()
  }

  return { setPlan, flyTo, resize, dispose }
}

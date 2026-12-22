import { describe, expect, it, vi } from 'vitest'
import * as THREE from 'three'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'
import { createModelLibrary } from '../../src/utils/warehouse-models'

// The smallest GLB with something to draw: one triangle, 2 across and 1 up, in a fully metallic finish.
function metalTriangle() {
  const positions = new Float32Array([0, 0, 0, 2, 0, 0, 0, 1, 0])
  let json = JSON.stringify({
    asset: { version: '2.0' },
    scene: 0,
    scenes: [{ nodes: [0] }],
    nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 }, material: 0 }] }],
    materials: [{ pbrMetallicRoughness: { metallicFactor: 1, roughnessFactor: 0.3 } }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [0, 0, 0], max: [2, 1, 0] }],
    bufferViews: [{ buffer: 0, byteLength: 36 }],
    buffers: [{ byteLength: 36 }],
  })
  json = json.padEnd(Math.ceil(json.length / 4) * 4)
  const buffer = new ArrayBuffer(12 + 8 + json.length + 8 + 36)
  const view = new DataView(buffer)
  const words = [0x46546c67, 2, buffer.byteLength, json.length, 0x4e4f534a]
  words.forEach((word, i) => view.setUint32(i * 4, word, true))
  new Uint8Array(buffer, 20, json.length).set([...json].map(c => c.charCodeAt(0)))
  view.setUint32(20 + json.length, 36, true)
  view.setUint32(24 + json.length, 0x004e4942, true)
  new Uint8Array(buffer, 28 + json.length).set(new Uint8Array(positions.buffer))
  return buffer
}

const part = { fileId: 7, base: null, sx: 60, sy: 40, sz: 90 }

function library(loadModel) {
  const onChange = vi.fn()
  return { onChange, models: createModelLibrary(THREE, { mergeGeometries, textureFor: () => null, loadModel, onChange }) }
}

describe('uploaded models', () => {
  it('stay a box until loaded, and metal ones are not drawn fully metallic', async () => {
    const { models, onChange } = library(async () => metalTriangle())
    expect(models.templateFor(part)).toBeNull()
    await vi.waitFor(() => expect(onChange).toHaveBeenCalled())
    const template = models.templateFor(part)
    expect(template.size).toEqual([2, 1, 0])
    expect(template.pieces[0].source.metalness).toBe(1)
    expect(template.pieces[0].material('device').metalness).toBeLessThan(0.5)
  })

  it('stand on the floor of the item, fitted to its size', async () => {
    const { models, onChange } = library(async () => metalTriangle())
    models.templateFor(part)
    await vi.waitFor(() => expect(onChange).toHaveBeenCalled())
    const matrix = models.placement(models.templateFor(part), part, new THREE.Vector3(100, 45, 0))
    const corner = new THREE.Vector3(0, 0, 0).applyMatrix4(matrix)
    const opposite = new THREE.Vector3(2, 1, 0).applyMatrix4(matrix)
    expect([corner.x, corner.y]).toEqual([70, 0])
    expect([opposite.x, opposite.y]).toEqual([130, 30])
  })

  it('are reported when they fail, and loaded again on retry', async () => {
    const loadModel = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue(metalTriangle())
    const { models } = library(loadModel)
    models.templateFor(part)
    await vi.waitFor(() => expect(models.failed()).toEqual([7]))
    expect(models.templateFor(part)).toBeNull()
    expect(loadModel).toHaveBeenCalledTimes(1)
    models.retry()
    models.templateFor(part)
    await vi.waitFor(() => expect(models.templateFor(part)).not.toBeNull())
    expect(models.failed()).toEqual([])
  })
})

// Surface textures for the 3D warehouse, painted on a canvas at run time so there are no image
// files to ship or cache. Each is a light, low-contrast pattern: the part's own colour is
// multiplied into it, so a highlighted bin is still amber and a rack still green.

export const TEXTURE_SIZE = 128
// How many centimetres one repeat of the pattern covers.
export const TEXTURE_TILE_CM = { concrete: 200, wood: 80, metal: 40, plastic: 60 }
// Which texture each part of the plan gets (see warehouse-plan.js).
export const TEXTURE_OF = {
  floor: 'concrete',
  board: 'wood',
  deck: 'wood',
  runner: 'wood',
  block: 'wood',
  post: 'metal',
  'case-cap': 'metal',
  'case-latch': 'metal',
  'bin-floor': 'plastic',
  'bin-wall': 'plastic',
}

// A small seeded generator, so the same texture is painted every time.
export function seeded(seed) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const grey = (value, alpha = 1) => `rgba(${value},${value},${value},${alpha})`

export function paintTexture(ctx, kind, size = TEXTURE_SIZE) {
  const random = seeded(kind.split('').reduce((sum, ch) => sum * 31 + ch.charCodeAt(0), 7))
  if (kind === 'concrete') {
    ctx.fillStyle = grey(222)
    ctx.fillRect(0, 0, size, size)
    for (let i = 0; i < 900; i += 1) {
      ctx.fillStyle = grey(180 + Math.floor(random() * 70), 0.35)
      ctx.fillRect(random() * size, random() * size, 1 + random() * 2, 1 + random() * 2)
    }
    ctx.strokeStyle = grey(170, 0.5)
    ctx.strokeRect(0.5, 0.5, size - 1, size - 1) // a faint expansion joint at the tile edge
  } else if (kind === 'wood') {
    ctx.fillStyle = grey(236)
    ctx.fillRect(0, 0, size, size)
    for (let y = 0; y < size; y += 2) {
      ctx.fillStyle = grey(190 + Math.floor(random() * 50), 0.4)
      ctx.fillRect(0, y, size, 1 + random())
    }
    ctx.fillStyle = grey(150, 0.6)
    ctx.fillRect(0, 0, size, 1) // the gap between planks
    ctx.fillRect(0, size / 2, size, 1)
  } else if (kind === 'metal') {
    ctx.fillStyle = grey(235)
    ctx.fillRect(0, 0, size, size)
    for (let x = 0; x < size; x += 1) {
      ctx.fillStyle = grey(205 + Math.floor(random() * 50), 0.5)
      ctx.fillRect(x, 0, 1, size)
    }
  } else if (kind === 'plastic') {
    ctx.fillStyle = grey(244)
    ctx.fillRect(0, 0, size, size)
    for (let y = 8; y < size; y += 16) {
      ctx.fillStyle = grey(200, 0.5)
      ctx.fillRect(0, y, size, 2)
    }
  }
}

// Repeats a box's texture by size instead of once per face, so a long board shows the same
// grain scale as a short one. `uv` is a BufferAttribute of a three.js BoxGeometry(sx, sy, sz),
// where sy is the vertical size (its y axis points up).
export function scaleBoxUVs(uv, sx, sy, sz, tile) {
  // Faces come in the order +x, -x, +y, -y, +z, -z, four vertices each.
  const faces = [[sz, sy], [sz, sy], [sx, sz], [sx, sz], [sx, sy], [sx, sy]]
  for (let face = 0; face < 6; face += 1) {
    for (let vertex = 0; vertex < 4; vertex += 1) {
      const i = face * 4 + vertex
      uv.setXY(i, (uv.getX(i) * faces[face][0]) / tile, (uv.getY(i) * faces[face][1]) / tile)
    }
  }
  uv.needsUpdate = true
}

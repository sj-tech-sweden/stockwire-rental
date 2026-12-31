// Surface textures for the 3D warehouse, painted on a canvas at run time so there are no image
// files to ship or cache. Each is a light, low-contrast pattern: the part's own colour is
// multiplied into it, so a highlighted bin is still amber and a rack still green.

import { TEXTURE_SIZE, TEXTURE_TILE_CM as MODEL_TILE_CM, paintTexture as paintModelTexture, seeded } from '@sj-tech-sweden/3d-models/textures'

// How many centimetres one repeat of the pattern covers.
export const TEXTURE_TILE_CM = { ...MODEL_TILE_CM, concrete: 200, wood: 80, plastic: 60 }
// Which texture each part of the plan gets (see warehouse-plan.js).
export const TEXTURE_OF = {
  floor: 'concrete',
  board: 'wood',
  deck: 'wood',
  runner: 'wood',
  block: 'wood',
  post: 'metal',
  step: 'metal',
  storey: 'concrete',
  'bin-floor': 'plastic',
  'bin-wall': 'plastic',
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
  } else if (kind === 'plastic') {
    ctx.fillStyle = grey(244)
    ctx.fillRect(0, 0, size, size)
    for (let y = 8; y < size; y += 16) {
      ctx.fillStyle = grey(200, 0.5)
      ctx.fillRect(0, y, size, 2)
    }
  } else paintModelTexture(ctx, kind, size)
}

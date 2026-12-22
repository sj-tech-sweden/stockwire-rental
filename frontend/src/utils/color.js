import { TYPE_COLORS } from './zone-colors'

// Colours the user types or picks: `#rgb` or `#rrggbb`, kept as lowercase `#rrggbb`.

const SHORT = /^#?([0-9a-f]{3})$/i
const LONG = /^#?([0-9a-f]{6})$/i

export function normalizeHex(value) {
  const text = String(value ?? '').trim()
  const long = LONG.exec(text)
  if (long) return `#${long[1].toLowerCase()}`
  const short = SHORT.exec(text)
  if (short) return `#${[...short[1]].map(ch => ch + ch).join('').toLowerCase()}`
  return null
}

export const isHexColor = value => normalizeHex(value) !== null

// Black or white, whichever reads better on the colour (for text over a swatch).
export function textColorOn(value) {
  const hex = normalizeHex(value)
  if (!hex) return '#000000'
  const [r, g, b] = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16))
  return (r * 299 + g * 587 + b * 114) / 1000 >= 150 ? '#000000' : '#ffffff'
}

// A starting set for the picker: muted greens, blues and purples, then the colours the location
// types start with, then signal colours (the LEDs use these), then neutrals.
export const DEFAULT_PALETTE = [
  '#2d4a3e', '#3a5a4a', '#4a6a5a', '#5a7a6a', '#4a5a6a', '#5a4a6a', '#6a5a4a', '#6a4a5a',
  ...Object.values(TYPE_COLORS),
  '#e53935', '#ff6600', '#fb8c00', '#fdd835', '#43a047', '#00acc1', '#1e88e5', '#8e24aa',
  '#ffffff', '#cfd8dc', '#9e9e9e', '#000000',
]

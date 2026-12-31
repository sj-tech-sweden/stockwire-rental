// Which top-level locations share a map. Positions on the floor only mean something between
// buildings at the same place, so each address has a map of its own. The address decides, not the
// coordinates: those can stand for a whole postal code or city when the street was not found.

const words = value => String(value ?? '').normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim()

// The same text for the same address, whatever its capitals, spaces and punctuation ("" for none).
export function addressKey(zone) {
  const street = words(zone?.address_line1).replace(/(\d) (?=\p{L}(?![\p{L}\p{N}]))/gu, '$1') // "1 B" is "1B"
  const postal = words(zone?.postal_code).replaceAll(' ', '')
  const city = words(zone?.city)
  return street || postal || city ? [street, postal, city].join('|') : ''
}

export function addressLabel(zone) {
  const part = value => String(value ?? '').trim()
  return [part(zone?.address_line1), [part(zone?.postal_code), part(zone?.city)].filter(Boolean).join(' ')].filter(Boolean).join(', ')
}

// The maps of these locations: [{ key, label, roots }], in the order of the locations. With at most
// one address known everything is on one map. With more, the locations without one have a map
// of their own (key and label ''), last.
export function mapAreas(zones) {
  const roots = (zones || []).filter(zone => zone.parent_id == null)
  const byKey = new Map()
  for (const zone of roots) {
    const key = addressKey(zone)
    if (!byKey.has(key)) byKey.set(key, { key, label: addressLabel(zone), roots: [] })
    byKey.get(key).roots.push(zone)
  }
  const none = byKey.get('')
  const known = [...byKey.values()].filter(area => area !== none)
  if (known.length < 2) return roots.length ? [{ key: known[0]?.key ?? '', label: known[0]?.label ?? '', roots }] : []
  return none ? [...known, none] : known
}

export const areaWith = (areas, rootId) => areas.find(area => area.roots.some(zone => zone.id === rootId)) || null

// Everything on one map: its top-level locations and what is in them.
export function zonesInArea(zones, area) {
  const ids = new Set((area?.roots || []).map(zone => zone.id))
  const byId = new Map(zones.map(zone => [zone.id, zone]))
  return zones.filter(zone => ids.has(topOf(byId, zone.id)))
}

function topOf(byId, id) {
  let current = byId.get(id)
  for (let i = 0; current && byId.has(current.parent_id) && i < 20; i += 1) current = byId.get(current.parent_id)
  return current?.id ?? null
}
export const rootIdOf = (zones, id) => topOf(new Map(zones.map(zone => [zone.id, zone])), id)

const NEAR_M = 100
function metresBetween(a, b) {
  const rad = degrees => (Number(degrees) * Math.PI) / 180
  const x = rad(b.longitude - a.longitude) * Math.cos(rad((Number(a.latitude) + Number(b.latitude)) / 2))
  return Math.hypot(x, rad(b.latitude - a.latitude)) * 6_371_000
}

// Maps that may be the same place written in two ways: [[location, location]], one pair for each two maps.
export function alikeAreas(areas) {
  const placed = areas.filter(area => area.key)
    .map(area => area.roots.find(zone => zone.latitude != null && zone.longitude != null)).filter(Boolean)
  const pairs = []
  placed.forEach((a, i) => { for (const b of placed.slice(i + 1)) if (metresBetween(a, b) <= NEAR_M) pairs.push([a, b]) })
  return pairs
}

const ADDRESS_FIELDS = ['address_line1', 'address_line2', 'postal_code', 'city', 'country', 'latitude', 'longitude']
// The address of a map, for a new location that is drawn on it.
export function addressOfArea(area) {
  const zone = area?.roots.find(root => addressKey(root))
  return zone ? Object.fromEntries(ADDRESS_FIELDS.filter(field => zone[field] != null).map(field => [field, zone[field]])) : {}
}

// The colours a location gets when it has none of its own, shared by the 2D map and the 3D view:
// what the real thing usually looks like. A location's own colour always wins.
export const TYPE_COLORS = {
  warehouse: '#a3a49f', // concrete
  rack: '#24559c', // blue pallet-rack uprights
  shelf: '#c49a62', // chipboard
  bin: '#c8372d', // red picking bin
  pallet: '#c9a877', // pine
  stage: '#3c3a38', // black stage plywood
  truck: '#dfe3e6', // white box body
  workshop: '#6f8577', // grey-green workshop floor paint
  floor: '#b9ada0', // screed
  stairs: '#8d949b', // steel
  elevator: '#5f7f96', // blue-grey shaft
}
const FALLBACK_COLOR = '#8a9099'

export const typeColor = type => TYPE_COLORS[type] || FALLBACK_COLOR

// Parts of a type that are not its main colour in reality: orange load beams on a blue rack, steel
// posts under chipboard shelves. Only used while the location has no colour of its own.
const PART_COLORS = {
  rack: { board: '#dd6b1f' },
  shelf_unit: { post: '#9aa2aa' },
}
export const partColor = (kind, part) => PART_COLORS[kind]?.[part] || null

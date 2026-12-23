// The category step of the first start guide: suggested and existing categories in one tree.
import { translatePrefillCategorySegment } from '../i18n/prefillContent'

const same = (a, b) => String(a).trim().toLowerCase() === String(b).trim().toLowerCase()

// Adds a path such as ['Audio', 'Cables'] to the tree and returns its last node. A part may be
// written as it is shown ("Ljud") or as it is stored ("Audio").
export function addPath(tree, path, t, existing = false) {
  const shown = name => translatePrefillCategorySegment(name, t)
  let level = tree
  let node = null
  for (const part of path) {
    const above = node
    node = level.find(item => same(item.name, part) || same(shown(item.name), shown(part)))
    if (!node) {
      const name = String(part).trim()
      node = { id: `${above ? above.id : ''}/${name.toLowerCase()}`, name, path: [...(above?.path || []), name], children: [] }
      level.push(node)
    }
    if (existing) node.existing = true
    level = node.children
  }
  return node
}

function addExisting(tree, categories, t, above = []) {
  for (const category of categories || []) {
    const path = [...above, category.name]
    addPath(tree, path, t, true)
    addExisting(tree, category.children, t, path)
  }
}

export function buildTree(suggestions, existing, t) {
  const tree = []
  addExisting(tree, existing, t)
  suggestions.forEach(path => addPath(tree, path, t))
  return tree
}

export function flatten(nodes) {
  return nodes.flatMap(node => [node, ...flatten(node.children)])
}

// The nodes from the top down to the one with this id.
function branch(nodes, id) {
  for (const node of nodes) {
    if (node.id === id) return [node]
    const below = branch(node.children, id)
    if (below.length) return [node, ...below]
  }
  return []
}

export function tick(tree, ticked, id, { below = true } = {}) {
  const path = branch(tree, id)
  const added = [...path, ...(below ? flatten(path.at(-1)?.children || []) : [])]
  return [...new Set([...ticked, ...added.map(node => node.id)])]
}

// One box was clicked. A ticked category needs the ones above it and brings the ones below it; an
// unticked one takes away what is below. A category that exists stays ticked, so clicking it ticks
// or unticks everything below it.
export function toggle(tree, before, after) {
  const added = after.find(id => !before.includes(id))
  if (added) return tick(tree, before, added)
  const removed = branch(tree, before.find(id => !after.includes(id))).at(-1)
  if (!removed) return before
  const below = flatten(removed.children)
  if (removed.existing && below.some(node => !before.includes(node.id))) return tick(tree, before, removed.id)
  const gone = new Set([removed, ...below].filter(node => !node.existing).map(node => node.id))
  return before.filter(id => !gone.has(id))
}

export function parsePath(text) {
  return String(text || '').split('>').map(part => part.trim()).filter(Boolean)
}

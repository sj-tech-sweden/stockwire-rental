// The category step of the first start guide: suggested and existing categories in one tree.
import { translatePrefillCategorySegment } from '../i18n/prefillContent'

const same = (a, b) => String(a).trim().toLowerCase() === String(b).trim().toLowerCase()

// Adds a path such as ['Audio', 'Cables'] to the tree and returns its last node. A part may be
// written as it is shown ("Ljud") or as it is stored ("Audio").
export function addPath(tree, path, t, existing = false) {
  let level = tree
  let node = null
  for (const part of path) {
    const above = node
    node = level.find(item => same(item.name, part) || same(translatePrefillCategorySegment(item.name, t), part))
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

export function leaves(tree) {
  return tree.flatMap(node => (node.children.length ? leaves(node.children) : [node]))
}

export function parsePath(text) {
  return String(text || '').split('>').map(part => part.trim()).filter(Boolean)
}

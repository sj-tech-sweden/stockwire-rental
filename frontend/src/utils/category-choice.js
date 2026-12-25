// The category step of the first start guide: suggested and existing categories in one tree.
import { translatePrefillCategorySegment } from '../i18n/prefillContent'
import { translateCategory } from './translate-helpers'

const same = (a, b) => String(a).trim().toLowerCase() === String(b).trim().toLowerCase()

// Adds a path such as ['Audio', 'Cables'] to the tree and returns its last node. A part may be
// written as it is shown ("Ljud") or as it is stored ("Audio").
export function addPath(tree, path, t) {
  const shown = name => translatePrefillCategorySegment(name, t)
  let level = tree
  let node = null
  for (const part of path) {
    const above = node
    node = level.find(item => same(item.label || item.name, part)) || level.find(item => same(item.name, part) || same(shown(item.name), shown(part)) || (item.label && same(item.label, shown(part))))
    if (!node) {
      const name = String(part).trim()
      node = { id: `${above ? above.id : ''}/${name.toLowerCase()}`, name, path: [...(above?.path || []), name], children: [] }
      level.push(node)
    }
    level = node.children
  }
  return node
}

// As they are: two with names that look alike are still two.
function addExisting(tree, categories, t, above = { id: '', path: [] }) {
  for (const category of categories || []) {
    const path = [...above.path, category.name]
    const id = `${above.id}/${category.name.trim().toLowerCase()}`
    const node = {
      id: tree.some(item => item.id === id) ? `${id}#${category.id}` : id,
      name: category.name,
      label: translateCategory(category, t),
      path,
      existing: true,
      children: [],
    }
    tree.push(node)
    addExisting(node.children, category.children, t, node)
  }
}

export function buildTree(suggestions, existing, t) {
  const tree = []
  addExisting(tree, existing, t)
  suggestions.forEach(path => addPath(tree, path, t))
  return tree
}

// Only what can be added, with the existing categories that lead to it.
export function addable(nodes) {
  return nodes
    .map(node => ({ ...node, children: addable(node.children) }))
    .filter(node => !node.existing || node.children.length)
}

export function flatten(nodes) {
  return nodes.flatMap(node => [node, ...flatten(node.children)])
}

// The paths to store for a tree: one per category that has nothing below it.
export function leafPaths(nodes) {
  return nodes.flatMap(node => (node.children.length ? leafPaths(node.children) : [node.path]))
}

export function removeNode(nodes, id) {
  return nodes.filter(node => node.id !== id).map(node => ({ ...node, children: removeNode(node.children, id) }))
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

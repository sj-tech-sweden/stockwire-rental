// Product categories: the tree, the lists to choose from, moving them and their names per language.
// Locations use the same tree and moves.
import { translatePrefillCategorySegment } from '../i18n/prefillContent'
import { i18n, SUPPORTED_LOCALES } from '../i18n'
import { translateCategory } from './translate-helpers'

// Those with the same sort order stay as the server listed them: it sorts names its own way.
const compare = (a, b) => (a.sort_order || 0) - (b.sort_order || 0)

// The same tree as the server makes, for changes made offline.
export function buildCategoryTree(categories) {
  const nodes = new Map(categories.map(category => [category.id, { ...category, children: [] }]))
  const top = []
  for (const node of [...nodes.values()].sort(compare)) {
    const above = nodes.get(node.parent_id)
    if (above) above.children.push(node)
    else top.push(node)
  }
  return top
}

export function siblingsOf(categories, parentId) {
  return categories.filter(category => (category.parent_id ?? null) === (parentId ?? null)).sort(compare)
}

export function withDescendants(categories, id) {
  const ids = new Set([id])
  let size
  do {
    size = ids.size
    for (const category of categories) if (ids.has(category.parent_id)) ids.add(category.id)
  } while (ids.size > size)
  return ids
}

// Last among its siblings. Suggested categories share one sort order, so they are listed by name;
// a new one joins them there.
export function nextSortOrder(categories, parentId) {
  const orders = siblingsOf(categories, parentId).map(category => category.sort_order || 0)
  if (!orders.length) return 0
  return new Set(orders).size === 1 ? orders[0] : Math.max(...orders) + 1
}

// The list after a move, as the server does it.
export function moveInList(categories, id, { parent_id: parentId, before_id: beforeId }) {
  const moved = { ...categories.find(category => category.id === id), parent_id: parentId ?? null }
  const siblings = siblingsOf(categories, parentId).filter(category => category.id !== id)
  const at = siblings.findIndex(category => category.id === beforeId)
  siblings.splice(at < 0 ? siblings.length : at, 0, moved)
  const placed = new Map(siblings.map((category, index) => [category.id, { ...category, sort_order: index }]))
  return categories.map(category => placed.get(category.id) || category)
}

// The same for a location. Only one at the top has a site of its own; everything in it is at that site.
export function moveZoneInList(zones, id, payload) {
  const zone = zones.find(item => item.id === id)
  const moved = moveInList(zones, id, payload)
  if (!zone || (zone.parent_id ?? null) === (payload.parent_id ?? null)) return moved
  const above = zones.find(item => item.id === payload.parent_id)
  const site = (above || zone).effective_site_id ?? null
  const inside = withDescendants(moved, id)
  return moved.map(item => (inside.has(item.id)
    ? { ...item, effective_site_id: site, ...(item.id === id ? { site_id: above ? null : site } : {}) }
    : item))
}

// What to ask the server when a category is dropped 'before', 'after' or 'inside' another one, or null
// when it can't go there.
export function dropMove(categories, id, targetId, place) {
  const target = categories.find(category => category.id === targetId)
  if (!target || withDescendants(categories, id).has(targetId)) return null
  if (place === 'inside') return { parent_id: target.id, before_id: null }
  const parentId = target.parent_id ?? null
  if (place === 'before') return { parent_id: parentId, before_id: target.id }
  const siblings = siblingsOf(categories, parentId).filter(category => category.id !== id)
  const next = siblings[siblings.findIndex(category => category.id === targetId) + 1]
  return { parent_id: parentId, before_id: next?.id ?? null }
}

// One step up (-1) or down (1) among its siblings, or null at the end.
export function stepMove(categories, id, step) {
  const category = categories.find(item => item.id === id)
  if (!category) return null
  const siblings = siblingsOf(categories, category.parent_id)
  const other = siblings[siblings.findIndex(item => item.id === id) + step]
  return other ? dropMove(categories, id, other.id, step < 0 ? 'before' : 'after') : null
}

// Options with the whole path as the label. With `activeOnly`, inactive categories are left out, except
// the one in `keep`: what a product already has stays readable. `without` leaves out a set of ids.
export function categoryOptions(tree, t, { activeOnly = false, keep = null, without = new Set() } = {}) {
  const flat = []
  const walk = (nodes, above) => {
    for (const node of nodes || []) {
      const name = translateCategory(node, t)
      const label = above ? `${above} / ${name}` : name
      const hidden = without.has(node.id) || (activeOnly && node.is_active === false && node.id !== keep)
      if (!hidden) flat.push({ label, value: node.id })
      walk(node.children, label)
    }
  }
  walk(tree, '')
  return flat
}

// The nodes that match with everything in them, and the ones above to reach them.
export function searchTree(nodes, needle) {
  const wanted = needle.trim().toLowerCase()
  if (!wanted) return nodes
  return nodes.flatMap((node) => {
    if (String(node.label).toLowerCase().includes(wanted)) return [node]
    const children = searchTree(node.children, needle)
    return children.length ? [{ ...node, children }] : []
  })
}

const isSuggestedName = name => translatePrefillCategorySegment(name, () => null) === null

// The name the app has for a suggested category in a language, or null for a name of your own.
export function builtInName(name, locale) {
  if (!name || !isSuggestedName(name)) return null
  return translatePrefillCategorySegment(name, key => i18n.global.t(key, {}, { locale }))
}

export function nameIn(category, locale) {
  return category.translations?.[locale] || builtInName(category.name, locale) || category.name
}

// What the form shows: the name in the language of the app, and the names in the other languages
// where they differ from it.
export function categoryNameForm(category, locale, locales = SUPPORTED_LOCALES) {
  const name = category ? nameIn(category, locale) : ''
  const others = {}
  for (const other of locales) {
    if (other === locale) continue
    const value = category ? nameIn(category, other) : ''
    others[other] = value === name ? '' : value
  }
  return { name, others }
}

// The stored name after an edit. A suggested category is stored in English, so a new Swedish name for
// "Högtalare" is a Swedish name for "Speakers" and leaves the English one alone, also when the two
// were the same, as for "XLR".
export function storedName(category, name, locale) {
  if (!category) return name
  const shown = nameIn(category, locale)
  const keeps = shown === name || shown !== category.name || (locale !== 'en' && builtInName(category.name, locale))
  return keeps ? category.name : name
}

// What an empty field for another language comes down to.
export function emptyNameIn(category, name, locale, other) {
  return builtInName(storedName(category, name, locale), other) || name
}

// How to save what the form shows: the stored name, and the names per language that it needs.
export function planCategoryNames(category, { name, others }, locale) {
  const stored = storedName(category, name, locale)
  const translations = {}
  const wanted = { [locale]: name }
  for (const other of Object.keys(others)) {
    wanted[other] = others[other]?.trim() || emptyNameIn(category, name, locale, other)
  }
  const after = { name: stored, translations: category?.translations }
  for (const [language, value] of Object.entries(wanted)) {
    if (nameIn(after, language) !== value) translations[language] = value
  }
  return { name: stored, translations }
}

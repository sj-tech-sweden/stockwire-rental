// Which 3D model a product is drawn with. A model can be set on the product itself, on a category
// and on a product type; the closest one wins: product, then its category and the categories
// above it, then its type. With none of those it is a box, and a case is a flight case. A case does
// not take the look of what its category is for: a flight case for microphones is no microphone.
import { DEFAULT_CASE, PLAIN_BOX, groupOfModel } from '@sj-tech-sweden/3d-models'

export const MODEL_SCOPES = ['product', 'category', 'product_type']
export const modelKey = (scope, ref) => `${scope}:${ref}`

export function indexModels(models) {
  return new Map((models || []).map(model => [modelKey(model.scope, model.ref), model]))
}

// Whether a category's model can be used for a case.
const suitsCase = model => model.source === 'file' || model.base_model === PLAIN_BOX || groupOfModel(model.base_model) === 'cases'

// The assignment that applies to a product, or null. `above` leaves out the product's own, which
// says what it would fall back to.
export function assignedModel(product, index, categoriesById, { above = false } = {}) {
  if (!product) return null
  const own = above ? null : index.get(modelKey('product', product.id))
  if (own) return own
  let category = categoriesById.get(product.category_id)
  for (let depth = 0; category && depth < 20; depth += 1) {
    const found = index.get(modelKey('category', category.id))
    if (found && (product.product_type !== 'case' || suitsCase(found))) return found
    category = categoriesById.get(category.parent_id)
  }
  return index.get(modelKey('product_type', product.product_type || 'equipment')) || null
}

// What to draw: { base, turn, paint } for a model that comes with the app, with the colour chosen for its
// cloth or lacquer, { fileId, fit, turn, triangles } for
// an uploaded one, or null for a box.
export function modelToDraw(product, index, categoriesById) {
  const isCase = product?.product_type === 'case'
  const assigned = assignedModel(product, index, categoriesById)
  if (!assigned) return isCase ? { base: DEFAULT_CASE, turn: 0 } : null
  if (assigned.source === 'file') {
    return {
      fileId: assigned.file_id, fit: assigned.fit || 'contain', turn: assigned.turn || 0, triangles: assigned.triangles || 0,
      base: isCase ? DEFAULT_CASE : null, // drawn until the file is there, or when it cannot be read
    }
  }
  return assigned.base_model === PLAIN_BOX ? null : {
    base: assigned.base_model, turn: assigned.turn || 0, ...(assigned.color ? { paint: assigned.color } : {}),
  }
}

/**
 * Translation helpers for product types and categories.
 *
 * Product types are stored as English strings (equipment, accessory, etc.)
 * and need to be translated to the user's locale when displayed.
 *
 * Categories use a two-tier translation system:
 * 1. Database translations (from category_translations table) — highest priority
 * 2. Static prefill mapping (from prefillContent.js) — fallback for known English names
 * 3. Original name — fallback for unknown categories
 */

import { i18n } from '../i18n'
import { translatePrefillCategoryLine, translatePrefillCategorySegment } from '../i18n/prefillContent'

/**
 * Map of product type values to their i18n keys.
 */
const PRODUCT_TYPE_I18N_KEYS = {
  equipment: 'inventory.productTypeEquipment',
  accessory: 'inventory.productTypeAccessory',
  consumable: 'inventory.productTypeConsumable',
  case: 'inventory.productTypeCase',
  bundle: 'inventory.productTypeBundle',
  rental: 'inventory.productTypeRental',
  crew: 'inventory.productTypeCrew',
}

/**
 * Translate a product type value to its localized label.
 * @param {string|null} type - The raw product type value
 * @param {Function} t - The i18n translation function
 * @returns {string} The translated label, or the original value if no translation exists
 */
export function translateProductType(type, t) {
  if (!type) return '-'
  const key = PRODUCT_TYPE_I18N_KEYS[type]
  return key ? t(key) : type
}

/**
 * The name of a category in the language of the app: the one chosen for this language, or else the
 * translation of a suggested name, or else the name itself.
 * @param {object|string|null} category - The category, or only its name when that is all there is
 * @param {Function} t - The i18n translation function
 * @returns {string} The translated name
 */
export function translateCategory(category, t) {
  const name = typeof category === 'string' ? category : category?.name
  if (!name) return '-'
  return category.translations?.[i18n.global.locale.value] || translatePrefillCategorySegment(name, t)
}

/**
 * The name of the category of a product. The category itself goes before the copy of its name on the product.
 * @param {object|null} product
 * @param {Map<number, object>} categoryById
 * @param {Function} t - The i18n translation function
 * @returns {string} The translated name, or '' without a category
 */
export function productCategoryName(product, categoryById, t) {
  const category = categoryById.get(product?.category_id)
  return category ? translateCategory(category, t) : translatePrefillCategoryLine(product?.category, t)
}

// Re-export the prefill path/line translators (defined in prefillContent.js) so
// callers can import all category helpers from this single module.
export {
  translatePrefillCategorySegment,
  translatePrefillCategoryPath,
  translatePrefillCategoryLine,
} from '../i18n/prefillContent'

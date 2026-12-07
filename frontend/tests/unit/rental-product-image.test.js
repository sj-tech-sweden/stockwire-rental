import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

const source = file => readFileSync(resolve(process.cwd(), file), 'utf8')

describe('rental product images', () => {
  it('lets a rental product upload and replace an image, like an owned product', () => {
    const dialog = source('src/components/RentalProductDialog.vue')
    expect(dialog).toContain("import { useProductImage } from '../composables/useProductImage'")
    expect(dialog).toContain("import { api } from '../boot/axios'")
    expect(dialog).toContain('v-model="productImageFile"')
    expect(dialog).toContain(":label=\"t('inventory.uploadImage')\"")
    expect(dialog).toContain("t('inventory.productImage')")
    expect(dialog).toContain("formData.append('entity_type', 'product')")
    expect(dialog).toContain("formData.append('category', 'product-image')")
    expect(dialog).toContain('await uploadProductImage(savedProduct.id)')
    expect(dialog).toContain('await loadExistingProductImage(props.product.id)')
  })

  it('shows the image in the rental product info dialog', () => {
    const info = source('src/components/RentalProductInfoDialog.vue')
    expect(info).toContain("import { useProductImage } from '../composables/useProductImage'")
    expect(info).toContain('v-if="productImageUrl"')
    expect(info).toContain('fetchProductImage(props.product?.id)')
    expect(info).toContain('cleanupProductImage()')
  })

  it('reuses the existing localized image strings', () => {
    for (const file of ['src/i18n/locales/en.js', 'src/i18n/locales/sv.js']) {
      const locale = source(file)
      expect(locale).toMatch(/\bproductImage: '[^']+'/)
      expect(locale).toMatch(/\buploadImage: '[^']+'/)
      expect(locale.match(/\bproductImage:/g)).toHaveLength(1)
      expect(locale.match(/\buploadImage:/g)).toHaveLength(1)
    }
  })
})

import { describe, expect, it } from 'vitest'
import { useProductHelpers } from '../../src/utils/product-picker'

const products = [
  { id: 1, name: 'Mic', in_store_devices: 5 },
  { id: 2, name: 'Cable', tracking_mode: 'bulk', in_store_devices: 0, on_hand_quantity: 40 },
  { id: 3, name: 'Stand', in_store_devices: 9 },
]
const store = {
  categories: [],
  zones: [{ id: 1, code: 'HALL' }, { id: 2, code: 'A', parent_id: 1 }, { id: 3, code: 'B', parent_id: 1 }, { id: 4, code: 'C', parent_id: 1 }],
  devices: [{ id: 1, product_id: 1, location_zone_id: 2 }, { id: 2, product_id: 3, location_zone_id: 4 }],
  stockLevels: [{ product_id: 2, zone_id: 3, on_hand: 40 }, { product_id: 2, zone_id: 2, on_hand: 0 }],
}
const { compareProducts, productLocationPath } = useProductHelpers(store, key => key)
const sorted = mode => [...products].sort((a, b) => compareProducts(a, b, mode)).map(product => product.name)

describe('sorting products to pick', () => {
  it('counts the units on the shelf of products counted by quantity', () => {
    expect(sorted('in_store')).toEqual(['Cable', 'Stand', 'Mic'])
  })

  it('sorts products counted by quantity by where their units are', () => {
    expect(productLocationPath(products[1])).toBe('HALL/B')
    expect(sorted('location')).toEqual(['Mic', 'Cable', 'Stand'])
  })
})

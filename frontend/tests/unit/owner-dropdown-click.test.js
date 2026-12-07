import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

const source = file => readFileSync(resolve(process.cwd(), file), 'utf8')

const ownerSelects = [
  'src/components/ProductDialog.vue',
  'src/components/DeviceDialog.vue',
  'src/pages/InventoryPage.vue',
]

describe('owner dropdown click selection', () => {
  it('binds Quasar itemProps from the option slot scope', () => {
    for (const file of ownerSelects) {
      const text = source(file)
      expect(text).toContain('#option="{ itemProps, opt }"')
      expect(text).toContain('v-bind="itemProps"')
      expect(text).not.toContain('opt.itemProps')
    }
  })
})

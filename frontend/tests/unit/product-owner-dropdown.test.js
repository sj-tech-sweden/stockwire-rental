import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

const source = file => readFileSync(resolve(process.cwd(), file), 'utf8')

const ownerSelects = [
  'src/components/ProductDialog.vue',
  'src/components/DeviceDialog.vue',
  'src/pages/InventoryPage.vue',
  'src/components/BulkProductDialog.vue',
]

describe('owner dropdowns', () => {
  it('binds Quasar itemProps from the option slot scope so clicks select an owner', () => {
    for (const file of ownerSelects) {
      const text = source(file)
      expect(text).toContain('#option="{ itemProps, opt }"')
      expect(text).toContain('v-bind="itemProps"')
      expect(text).not.toContain('opt.itemProps')
    }
  })

  it('offers leave-unchanged, set and clear modes in the bulk editor', () => {
    const dialog = source('src/components/BulkProductDialog.vue')
    expect(dialog).toContain("import { useCrewStore } from '../stores/crew'")
    expect(dialog).toContain("import { useSearchableOptions } from '../composables/useSearchableOptions'")
    expect(dialog).toContain("owner_mode: 'keep'")
    expect(dialog).toContain("t('inventory.leaveUnchanged')")
    expect(dialog).toContain("t('inventory.setOwner')")
    expect(dialog).toContain("t('inventory.clearOwner')")
    expect(dialog).toContain('patch.owner_crew_id = form.value.owner_crew_id')
    expect(dialog).toContain('patch.owner_crew_id = null')
  })

  it('reuses existing strings and adds the two new ones once in both locales', () => {
    for (const file of ['src/i18n/locales/en.js', 'src/i18n/locales/sv.js']) {
      const locale = source(file)
      for (const key of ['leaveUnchanged', 'owner', 'ownerHint', 'setOwner', 'clearOwner']) {
        expect(locale.match(new RegExp(`\\b${key}:`, 'g'))).toHaveLength(1)
      }
    }
  })
})

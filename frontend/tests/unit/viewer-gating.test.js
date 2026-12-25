import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const src = (path) => readFileSync(resolve(process.cwd(), path), 'utf8')

// Viewers are read-only: the backend refuses these writes (#953), so the UI must
// not offer them. LED locate stays available to viewers by decision.
describe('viewer gating (#953)', () => {
  it('keeps viewers away from receiving goods', () => {
    const router = src('src/router/index.js')
    expect(router).toContain("to.path.startsWith('/receive') && !authStore.canScan")
    const layout = src('src/layouts/MainLayout.vue')
    expect(layout).toContain("to: '/receive', requiresScan: true")
    expect(layout).toContain('!child.requiresScan || authStore.canScan')
    expect(layout).toContain('...visibleNavGroups.value.map(')
  })

  it('hides purchase order write actions from viewers', () => {
    const page = src('src/pages/PurchaseOrdersPage.vue')
    for (const action of ['openCombined', 'openNewPo', 'goReceive(props.row.id)', 'confirmDelete(props.row)', 'goReceive(selectedPo.id)', 'confirmDelete(selectedPo)', 'addLineToPo', 'saveStatus', 'openEditLine(props.row)']) {
      const at = page.indexOf(`@click="${action}"`)
      expect(at, action).toBeGreaterThan(-1)
      const tagStart = page.lastIndexOf('<q-btn', at)
      expect(page.slice(tagStart, at), action).toContain(`v-if="authStore.${action.startsWith('goReceive') ? 'canScan' : 'canEdit'}"`)
    }
    expect(page).toContain(':readonly="!authStore.canEdit"')
  })

  it('hides vendor source management and inventory location and category edits from viewers', () => {
    const vendor = src('src/pages/VendorCatalogPage.vue')
    expect(vendor).toMatch(/v-if="authStore\.canEdit"\s+color="primary"\s+icon="add"\s+:label="t\('vendorCatalog\.addSource'\)"/)
    expect(vendor).toContain('<template v-if="authStore.canEdit">\n            <q-btn dense flat icon="visibility" @click="previewSource')

    const inventory = src('src/pages/InventoryPage.vue')
    for (const action of ['openCreateLocation', 'openBulkEditFromTree', 'bulkDeleteDialogOpen = true', 'openEditLocation(prop.node)', 'openBulkCreateSubzones(prop.node)']) {
      const at = inventory.indexOf(`@click${action.includes('prop.node') ? '.stop' : ''}="${action}"`)
      expect(at, action).toBeGreaterThan(-1)
      expect(inventory.slice(inventory.lastIndexOf('<q-btn', at), at), action).toContain('authStore.canEdit')
    }
    expect(inventory).not.toContain('draggable="true"')

    // The server lets only admins change categories.
    const categories = src('src/components/InventoryCategoriesTab.vue')
    expect(categories).toContain('const canEdit = computed(() => authStore.isAdmin)')
    expect(categories).not.toContain('draggable="true"')
  })

  it('hides quote generation from viewers', () => {
    const builder = src('src/components/QuoteBuilder.vue')
    const at = builder.indexOf('@click="generateQuote"')
    expect(builder.slice(builder.lastIndexOf('<q-btn', at), at)).toContain('v-if="authStore.canEdit"')
  })
})

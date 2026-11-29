import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

describe('product info dialog mobile close affordance', () => {
  it('keeps a top close button in product dialogs for phones', () => {
    for (const file of [
      'src/components/JobProductRequirementDialog.vue',
      'src/components/ProductInfoDialog.vue',
      'src/components/RentalProductInfoDialog.vue',
    ]) {
      const source = readFileSync(resolve(process.cwd(), file), 'utf8')
      const buttonBlocks = source.match(/<q-btn[\s\S]*?\/>/g) || []
      const requiresPhoneOnlyClose = file !== 'src/components/JobProductRequirementDialog.vue'
      // The requirement dialog closes through finish() so its edits are saved
      // on close; the info dialogs close directly.
      const closesDialog = block =>
        block.includes(`@click="emit('update:modelValue', false)"`)
        || block.includes('@click="finish"')
      const mobileCloseButton = buttonBlocks.find(block =>
        (!requiresPhoneOnlyClose || block.includes('v-if="isPhone"'))
        && block.includes('icon="close"')
        && block.includes(`:aria-label="t('app.actions.close')"`)
        && closesDialog(block)
      )

      expect(mobileCloseButton).toBeTruthy()
    }
  })
})

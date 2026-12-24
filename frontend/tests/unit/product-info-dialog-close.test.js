import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

describe('product info dialog mobile close affordance', () => {
  it('keeps a top close button in product dialogs for phones', () => {
    // EcDialog makes the close button. Closing goes through onDialogUpdate(), so its edits are saved.
    const requirements = readFileSync(resolve(process.cwd(), 'src/components/JobProductRequirementDialog.vue'), 'utf8')
    expect(requirements).toMatch(/<EcDialog[^>]*@update:model-value="onDialogUpdate"[^>]*:close-label="t\('app.actions.close'\)"/)

    for (const file of ['src/components/ProductInfoDialog.vue', 'src/components/RentalProductInfoDialog.vue']) {
      const source = readFileSync(resolve(process.cwd(), file), 'utf8')
      const buttonBlocks = source.match(/<q-btn[\s\S]*?\/>/g) || []
      const mobileCloseButton = buttonBlocks.find(block =>
        block.includes('v-if="isPhone"')
        && block.includes('icon="close"')
        && block.includes(`:aria-label="t('app.actions.close')"`)
        && block.includes(`@click="emit('update:modelValue', false)"`)
      )

      expect(mobileCloseButton).toBeTruthy()
    }
  })
})

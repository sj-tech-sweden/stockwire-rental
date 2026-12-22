import { readFileSync, readdirSync } from 'node:fs'
import { resolve } from 'node:path'

// The scan page's code: the page, its cards in components/scan/ and its
// camera/NFC composable. Source checks look across all of them.
export function scanPageSource() {
  const root = process.cwd()
  const cards = readdirSync(resolve(root, 'src/components/scan'))
    .filter(name => name.endsWith('.vue') || name.endsWith('.js'))
    .map(name => `src/components/scan/${name}`)
  return ['src/pages/ScanPage.vue', ...cards, 'src/composables/useScanInputDevices.js']
    .map(file => readFileSync(resolve(root, file), 'utf8'))
    .join('\n')
}

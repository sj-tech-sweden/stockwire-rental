// Fails the build when the service worker saves no files, because the app then doesn't open offline.
// Workbox only warns about that, and Quasar doesn't show the warning.
import { readFileSync } from 'node:fs'

const worker = readFileSync(new URL('../dist/pwa/service-worker.js', import.meta.url), 'utf8')
const files = new Set([...worker.matchAll(/\burl:\s*"([^"]+)"/g)].map(([, url]) => url))
const missing = [/^index\.html$/, /^assets\/.+\.js$/, /^assets\/.+\.css$/].filter((kind) => ![...files].some((file) => kind.test(file)))

if (missing.length) {
  console.error(`The service worker saves ${files.size} files for offline use, and none that match ${missing.join(', ')}.`)
  console.error('Check the versions of workbox-build, glob and minimatch in src-pwa.')
  process.exit(1)
}
console.log(`The service worker saves ${files.size} files for offline use.`)

import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { expect, it } from 'vitest'

// Vue keeps only what is inside :global() and drops the rest, so ":global(body.body--dark) .card"
// styles the whole page. The full selector belongs inside.
it('keeps the whole selector inside :global()', () => {
  const src = join(process.cwd(), 'src')
  const wrong = readdirSync(src, { recursive: true })
    .filter(name => name.endsWith('.vue'))
    .filter(name => /:global\([^()]*\)[ >]+[.:#\w]/.test(readFileSync(join(src, name), 'utf8')))
  expect(wrong).toEqual([])
})

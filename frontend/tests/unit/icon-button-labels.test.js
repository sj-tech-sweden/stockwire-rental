import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import en from '../../src/i18n/locales/en'

const root = join(__dirname, '../../src')
const files = readdirSync(root, { recursive: true }).filter(name => name.endsWith('.vue'))
const lookup = key => key.split('.').reduce((node, part) => node?.[part], en)

function buttons(name) {
  const source = readFileSync(join(root, name), 'utf8')
  const template = source.slice(0, source.indexOf('<script'))
  return [...template.matchAll(/<q-btn\b((?:[^>"]|"[^"]*")*)>/g)].map(match => match[1])
}

describe('icon buttons', () => {
  it('all have a name for screen readers', () => {
    const unnamed = files.flatMap(name => buttons(name)
      .filter(attrs => /(?<![\w-]):?icon="/.test(attrs) && !/(?<![\w-]):?(label|aria-label|title)=/.test(attrs))
      .map(attrs => `${name}: ${attrs.replace(/\s+/g, ' ').trim().slice(0, 80)}`))
    expect(unnamed).toEqual([])
  })

  it('use names that exist', () => {
    const missing = files.flatMap(name => buttons(name)
      .flatMap(attrs => [...(attrs.match(/:aria-label="([^"]*)"/)?.[1] || '').matchAll(/'([a-zA-Z]+(?:\.[a-zA-Z0-9]+)+)'/g)])
      .filter(([, key]) => typeof lookup(key) !== 'string')
      .map(([, key]) => `${name}: ${key}`))
    expect(missing).toEqual([])
  })
})

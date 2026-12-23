import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { babelParse } from 'vue/compiler-sfc'
import { describe, expect, it } from 'vitest'
import en from '../../src/i18n/locales/en.js'
import sv from '../../src/i18n/locales/sv.js'

// A key repeated in the same object silently overwrites the first one (that is
// how jobs.created and scan.maintenanceScheduled showed the wrong text), and a
// key in only one locale falls back to English or shows the raw key (#955).

function duplicateKeys(file) {
  const ast = babelParse(readFileSync(resolve(process.cwd(), file), 'utf8'), { sourceType: 'module' })
  const found = []
  const walk = (node, path) => {
    if (!node || typeof node !== 'object') return
    if (Array.isArray(node)) { node.forEach(child => walk(child, path)); return }
    if (node.type === 'ObjectExpression') {
      const seen = new Set()
      for (const prop of node.properties) {
        if (prop.type !== 'ObjectProperty') continue
        const key = prop.key.name ?? prop.key.value
        if (seen.has(key)) found.push([...path, key].join('.'))
        seen.add(key)
        walk(prop.value, [...path, key])
      }
      return
    }
    for (const [field, value] of Object.entries(node)) {
      if (field !== 'loc' && value && typeof value === 'object') walk(value, path)
    }
  }
  walk(ast.program, [])
  return found
}

function leafKeys(obj, prefix = '') {
  return Object.entries(obj).flatMap(([key, value]) => (
    value && typeof value === 'object' && !Array.isArray(value)
      ? leafKeys(value, `${prefix}${key}.`)
      : [`${prefix}${key}`]
  ))
}

describe('locale integrity (#955)', () => {
  it.each(['src/i18n/locales/en.js', 'src/i18n/locales/sv.js'])('%s has no duplicate keys', (file) => {
    expect(duplicateKeys(file)).toEqual([])
  })

  it('en and sv define the same keys', () => {
    const enKeys = new Set(leafKeys(en))
    const svKeys = new Set(leafKeys(sv))
    expect([...enKeys].filter(key => !svKeys.has(key))).toEqual([])
    expect([...svKeys].filter(key => !enKeys.has(key))).toEqual([])
  })
})

describe('Swedish texts', () => {
  it('keep the letters å, ä and ö', () => {
    const texts = obj => Object.values(obj).flatMap(value => (value && typeof value === 'object' ? texts(value) : [String(value)]))
    const bare = /\b(lagg|anvand|losenord|aterstall|varumarke|tillgangsetikett|tillganglig|leverantor|underhall|maste|kravs\b|oppna|slutford)/i
    expect(texts(sv).filter(text => bare.test(text))).toEqual([])
  })
})

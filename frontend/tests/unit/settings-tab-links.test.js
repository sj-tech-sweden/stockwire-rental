import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const source = readFileSync(resolve(process.cwd(), 'src/pages/SettingsPage.vue'), 'utf8')

const listOf = name => [...source.match(new RegExp(`const ${name} = (?:new Set\\()?\\[([\\s\\S]*?)\\n?\\]\\)?\\n`))[1].matchAll(/'([^']+)'/g)].map(m => m[1])

describe('settings tab links', () => {
  it('opens every settings tab from ?tab=', () => {
    const tabs = [...source.matchAll(/<q-tab [^>]*?\bname="([^"]+)"/g)].map(m => m[1])
    const linkable = new Set([...listOf('DRAFT_TABS'), ...listOf('ADMIN_TABS'), ...listOf('knownTabs')])
    expect(tabs.length).toBeGreaterThan(10)
    expect(tabs.filter(tab => !linkable.has(tab))).toEqual([])
  })

  it('only opens the admin tabs for an admin', () => {
    const adminTabs = [...source.matchAll(/<q-tab v-if="authStore\.isAdmin" name="([^"]+)"/g)].map(m => m[1])
    expect(listOf('ADMIN_TABS').sort()).toEqual(adminTabs.sort())
    expect(source).toContain('...(authStore.isAdmin ? ADMIN_TABS : [])')
  })
})

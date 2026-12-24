import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { i18n } from '../../src/i18n'
import { displayLocale } from '../../src/utils/display-locale'
import { formatDay } from '../../src/utils/warehouse-dashboard'

describe('display locale', () => {
  let languages

  beforeEach(() => {
    languages = vi.spyOn(navigator, 'languages', 'get')
  })

  afterEach(() => {
    vi.restoreAllMocks()
    i18n.global.locale.value = 'en'
  })

  it('writes dates in the language of the app when the browser has another one', () => {
    languages.mockReturnValue(['en-GB', 'en'])
    i18n.global.locale.value = 'sv'
    expect(displayLocale()).toBe('sv-SE')
    expect(formatDay('2026-12-24')).toBe('tors 24 dec.')

    languages.mockReturnValue(['sv-SE', 'sv'])
    i18n.global.locale.value = 'en'
    expect(displayLocale()).toBe('en-GB')
    expect(formatDay('2026-12-24')).toMatch(/^Thu,? 24 Dec$/)
  })

  it('keeps the region of a browser in the same language', () => {
    languages.mockReturnValue(['sv-FI', 'en-US'])
    i18n.global.locale.value = 'en'
    expect(displayLocale()).toBe('en-US')
    expect(displayLocale('sv')).toBe('sv-FI')
  })
})

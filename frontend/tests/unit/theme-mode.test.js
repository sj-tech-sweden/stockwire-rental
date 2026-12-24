import { beforeEach, describe, expect, it, vi } from 'vitest'

const dark = vi.hoisted(() => ({ set: vi.fn() }))
vi.mock('quasar', () => ({ Dark: dark }))

import startTheme from '../../src/boot/theme'
import { readThemeMode, saveThemeMode } from '../../src/utils/theme'
import { pickCompanyLogo } from '../../src/utils/company-logo'

let deviceIsDark
let onDeviceChange

beforeEach(() => {
  localStorage.clear()
  dark.set.mockClear()
  deviceIsDark = true
  window.matchMedia = () => ({ get matches() { return deviceIsDark }, addEventListener: (_, listener) => { onDeviceChange = listener } })
})

describe('theme mode', () => {
  it('keeps what people chose with the old light and dark button', () => {
    localStorage.setItem('ec_dark_mode', 'true')
    expect(readThemeMode()).toBe('dark')
    localStorage.setItem('ec_dark_mode', 'false')
    expect(readThemeMode()).toBe('light')
  })

  it('saves and applies a choice, and auto forgets it', () => {
    saveThemeMode('light')
    expect(readThemeMode()).toBe('light')
    expect(dark.set).toHaveBeenLastCalledWith(false)
    saveThemeMode('auto')
    expect(localStorage.getItem('ec_dark_mode')).toBeNull()
    expect(dark.set).toHaveBeenLastCalledWith(true)
  })

  it('follows the device only in auto', () => {
    startTheme()
    expect(dark.set).toHaveBeenLastCalledWith(true)
    deviceIsDark = false
    onDeviceChange()
    expect(dark.set).toHaveBeenLastCalledWith(false)
    saveThemeMode('dark')
    onDeviceChange()
    expect(dark.set).toHaveBeenLastCalledWith(true)
  })
})

describe('company logo', () => {
  const profile = { logo_url: 'any', logo_light_small_url: 'light-small', logo_light_wide_url: 'light-wide', logo_dark_small_url: 'dark-small', logo_dark_wide_url: ' dark-wide ' }

  it('fits the background', () => {
    expect(pickCompanyLogo(profile, true)).toBe('light-small')
    expect(pickCompanyLogo(profile, false)).toBe('dark-small')
    expect(pickCompanyLogo(profile, true, true)).toBe('light-wide')
    expect(pickCompanyLogo(profile, false, true)).toBe('dark-wide')
  })

  it('falls back to another logo', () => {
    expect(pickCompanyLogo({ logo_light_wide_url: 'light-wide' }, false)).toBe('light-wide')
    expect(pickCompanyLogo({ logo_url: 'any', logo_light_wide_url: 'light-wide' }, false)).toBe('any')
    expect(pickCompanyLogo(null, true)).toBe('')
  })
})

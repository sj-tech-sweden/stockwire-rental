import { Dark } from 'quasar'

// The saved choice: 'true' is dark, 'false' is light, and nothing saved follows the device.
const STORAGE_KEY = 'ec_dark_mode'

export function readThemeMode() {
  try {
    return { true: 'dark', false: 'light' }[localStorage.getItem(STORAGE_KEY)] || 'auto'
  } catch {
    return 'auto'
  }
}

export function applyThemeMode(mode) {
  Dark.set(mode === 'auto' ? Boolean(window.matchMedia?.('(prefers-color-scheme: dark)').matches) : mode === 'dark')
}

export function saveThemeMode(mode) {
  try {
    if (mode === 'auto') localStorage.removeItem(STORAGE_KEY)
    else localStorage.setItem(STORAGE_KEY, String(mode === 'dark'))
  } catch {
    // The choice then lasts until the page is closed.
  }
  applyThemeMode(mode)
}

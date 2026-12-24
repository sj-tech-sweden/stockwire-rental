function trimTrailingSlash(value) {
  return String(value || '').replace(/\/$/, '')
}

const LAST_API_BASE_URL_KEY = 'sw_api_base_url'

// env-config.js can't be loaded when the app starts offline before the service worker has saved it.
// Then use the address from the last time it was loaded, not the address of the app itself.
function rememberApiBaseUrl(value) {
  try {
    const storage = window.localStorage
    if (!value) storage.removeItem(LAST_API_BASE_URL_KEY)
    else if (storage.getItem(LAST_API_BASE_URL_KEY) !== value) storage.setItem(LAST_API_BASE_URL_KEY, value)
  } catch {
    // Storage can be turned off in the browser.
  }
}

function lastApiBaseUrl() {
  try {
    return window.localStorage.getItem(LAST_API_BASE_URL_KEY) || ''
  } catch {
    return ''
  }
}

function getRuntimeApiBaseUrl() {
  const runtimeConfig = window.__APP_CONFIG__
  if (!runtimeConfig) return lastApiBaseUrl()

  const value = trimTrailingSlash(runtimeConfig.API_BASE_URL || runtimeConfig.apiBaseUrl)
  rememberApiBaseUrl(value)
  return value
}

export function getApiBaseUrl() {
  const runtimeValue = getRuntimeApiBaseUrl()
  if (runtimeValue) return runtimeValue

  const viteValue = trimTrailingSlash(import.meta.env.VITE_API_BASE_URL)
  if (viteValue) return viteValue

  return trimTrailingSlash(window.location.origin)
}

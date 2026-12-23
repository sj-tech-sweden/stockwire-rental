// True for a link that only opens on the computer it was made on.
export function isLocalLink(link) {
  try {
    const { hostname } = new URL(link)
    return hostname === 'localhost' || hostname.endsWith('.localhost') || hostname === '[::1]' || hostname.startsWith('127.')
  } catch {
    return false
  }
}

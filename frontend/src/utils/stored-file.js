import { api } from '../boot/axios'

// Opened files belong to the app's own address, so a page or drawing with a script in it could
// act as the signed-in person. Only kinds that cannot run anything are opened; the rest download.
const OPENS_IN_BROWSER = /^(application\/pdf|image\/(png|jpe?g|gif|webp|bmp|avif)|text\/plain)\s*(;|$)/i

export function opensInBrowser(contentType) {
  return OPENS_IN_BROWSER.test(String(contentType || ''))
}

export function saveBlobUrl(blobUrl, name) {
  const anchor = document.createElement('a')
  anchor.href = blobUrl
  anchor.download = String(name || 'download')
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
}

/**
 * Open a document by its saved address. A file in the app needs the sign-in that only `api`
 * sends, so a plain link to it is refused.
 */
export async function openDocument(url) {
  const address = String(url || '')
  if (/^https?:\/\//i.test(address)) {
    window.open(address, '_blank', 'noopener,noreferrer')
    return
  }
  const stored = address.match(/^(\/api\/v1\/storage\/files\/\d+)\/download$/)
  if (!stored) throw new Error('Not a document address')
  const { data: file } = await api.get(stored[1])
  const { data } = await api.get(address, { responseType: 'blob', timeout: 60000 })
  const blobUrl = URL.createObjectURL(data)
  if (opensInBrowser(data.type)) window.open(blobUrl, '_blank', 'noopener,noreferrer')
  else saveBlobUrl(blobUrl, file.original_filename)
  // The new tab needs a moment to read it.
  setTimeout(() => URL.revokeObjectURL(blobUrl), 60000)
}

/* Loaded by the generated service worker (importScripts in quasar.config.js). */

self.addEventListener('push', (event) => {
  let message = {}
  try {
    message = event.data?.json() || {}
  } catch {
    message = { body: event.data?.text() || '' }
  }
  // Browsers require that every push shows something.
  event.waitUntil(
    self.registration.showNotification(message.title || 'Stockwire Rental', {
      body: message.body || '',
      icon: '/icons/icon-192x192.png',
      data: { url: message.url || '/' },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL(event.notification.data?.url || '/', self.location.origin)
  if (target.origin !== self.location.origin) return
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (windows) => {
      // Only reuse a window that already shows the page: others may hold unsaved work.
      const open = windows.find((client) => new URL(client.url).pathname === target.pathname)
      return open ? open.focus() : self.clients.openWindow(target.href)
    }),
  )
})

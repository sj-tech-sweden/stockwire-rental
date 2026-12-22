function toBytes(base64Url) {
  const padding = '='.repeat((4 - (base64Url.length % 4)) % 4)
  const binary = window.atob((base64Url + padding).replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(binary, char => char.charCodeAt(0))
}

export function isWebPushSupported() {
  return typeof window !== 'undefined'
    && 'Notification' in window
    && 'PushManager' in window
    && 'serviceWorker' in navigator
}

/** The push subscription of this browser, or null. */
export async function currentPushSubscription() {
  if (!isWebPushSupported() || Notification.permission !== 'granted') return null
  const registration = await navigator.serviceWorker.getRegistration()
  return (await registration?.pushManager.getSubscription()) || null
}

function usesKey(subscription, publicKey) {
  const expected = toBytes(publicKey)
  const used = new Uint8Array(subscription.options?.applicationServerKey || [])
  return used.length === expected.length && used.every((byte, index) => byte === expected[index])
}

/** Whether the server can reach this browser for the signed-in user. */
export function isSubscribed(subscription, publicKey, serverSubscriptions) {
  return Boolean(subscription)
    && usesKey(subscription, publicKey)
    && serverSubscriptions.some(({ endpoint }) => endpoint === subscription.endpoint)
}

/** Stop messages for this browser, so that the next user does not see them. */
export async function unsubscribeFromPush() {
  const subscription = await currentPushSubscription()
  await subscription?.unsubscribe()
}

/** Subscribe this browser. Throws when the browser or its push service refuses. */
export async function subscribeToPush(publicKey) {
  const registration = await navigator.serviceWorker.getRegistration()
  // `ready` never settles when no service worker is registered.
  if (!registration) throw new Error('No service worker is registered')
  await navigator.serviceWorker.ready

  const existing = await registration.pushManager.getSubscription()
  if (existing) {
    if (usesKey(existing, publicKey)) return existing
    // Made with another server key, for example before a new installation.
    await existing.unsubscribe()
  }
  return registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: toBytes(publicKey) })
}

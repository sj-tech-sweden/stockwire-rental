import { afterEach, describe, expect, it, vi } from 'vitest'
import { isSubscribed, subscribeToPush, unsubscribeFromPush } from '../../src/utils/web-push'

const KEY = 'AQID' // 1, 2, 3
const subscription = (bytes) => ({
  endpoint: 'https://push.example.com/1',
  options: { applicationServerKey: new Uint8Array(bytes).buffer },
  unsubscribe: vi.fn(async () => true),
})

function stubBrowser(existing) {
  const pushManager = { getSubscription: vi.fn(async () => existing), subscribe: vi.fn(async () => 'new') }
  const registration = existing === undefined ? undefined : { pushManager }
  vi.stubGlobal('Notification', { permission: 'granted' })
  vi.stubGlobal('PushManager', class {})
  vi.stubGlobal('navigator', {
    serviceWorker: { getRegistration: async () => registration, ready: Promise.resolve(registration) },
  })
  return pushManager
}

describe('web push', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('counts a device as subscribed only for this user and this server key', () => {
    const device = subscription([1, 2, 3])
    expect(isSubscribed(device, KEY, [{ endpoint: device.endpoint }])).toBe(true)
    expect(isSubscribed(device, KEY, [])).toBe(false)
    expect(isSubscribed(subscription([9, 9, 9]), KEY, [{ endpoint: device.endpoint }])).toBe(false)
    expect(isSubscribed(null, KEY, [])).toBe(false)
  })

  it('subscribes again when the server key has changed', async () => {
    const old = subscription([9, 9, 9])
    const pushManager = stubBrowser(old)
    expect(await subscribeToPush(KEY)).toBe('new')
    expect(old.unsubscribe).toHaveBeenCalled()
    expect([...pushManager.subscribe.mock.calls[0][0].applicationServerKey]).toEqual([1, 2, 3])
  })

  it('keeps a subscription that still fits', async () => {
    const device = subscription([1, 2, 3])
    stubBrowser(device)
    expect(await subscribeToPush(KEY)).toBe(device)
  })

  it('fails instead of waiting forever without a service worker', async () => {
    stubBrowser(undefined)
    await expect(subscribeToPush(KEY)).rejects.toThrow('service worker')
  })

  it('stops messages for this device', async () => {
    const device = subscription([1, 2, 3])
    stubBrowser(device)
    await unsubscribeFromPush()
    expect(device.unsubscribe).toHaveBeenCalled()
  })
})

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { closeRealtime, reconnectRealtime, startRealtime } from '../../src/services/realtime/client'

class FakeSocket {
  static instances = []
  static OPEN = 1
  static CONNECTING = 0
  static CLOSED = 3
  constructor(url) {
    this.url = url
    this.readyState = FakeSocket.CONNECTING
    FakeSocket.instances.push(this)
  }
  send() {}
  close() {
    this.readyState = FakeSocket.CLOSED
    this.onclose?.({ code: 1000 })
  }
  open() {
    this.readyState = FakeSocket.OPEN
    this.onopen?.()
  }
  reject() {
    this.readyState = FakeSocket.CLOSED
    this.onclose?.({ code: 1008 })
  }
}

let token = ''

beforeEach(() => {
  vi.useFakeTimers()
  FakeSocket.instances = []
  vi.stubGlobal('WebSocket', FakeSocket)
  token = ''
  startRealtime({ apiBase: 'http://localhost:8000', tokenProvider: () => token })
})

afterEach(() => {
  closeRealtime()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('realtime client reconnect policy', () => {
  it('stays idle without a token and does not retry', async () => {
    expect(FakeSocket.instances).toHaveLength(0)
    await vi.advanceTimersByTimeAsync(120000)
    expect(FakeSocket.instances).toHaveLength(0)
  })

  it('connects as soon as a token is stored and reconnectRealtime is called', async () => {
    token = 'abc'
    reconnectRealtime()
    expect(FakeSocket.instances).toHaveLength(1)
    expect(FakeSocket.instances[0].url).toContain('token=abc')
  })

  it('stops retrying after the server rejects the token, until a new token arrives', async () => {
    token = 'expired'
    reconnectRealtime()
    FakeSocket.instances[0].reject()
    await vi.advanceTimersByTimeAsync(120000)
    expect(FakeSocket.instances).toHaveLength(1)

    token = 'fresh'
    reconnectRealtime()
    expect(FakeSocket.instances).toHaveLength(2)
    expect(FakeSocket.instances[1].url).toContain('token=fresh')
  })

  it('closes the socket when the token is removed (sign-out)', () => {
    token = 'abc'
    reconnectRealtime()
    const socket = FakeSocket.instances[0]
    token = ''
    reconnectRealtime()
    expect(socket.readyState).toBe(FakeSocket.CLOSED)
  })

  it('retries with backoff after a network drop while a token is present', async () => {
    token = 'abc'
    reconnectRealtime()
    FakeSocket.instances[0].close()
    await vi.advanceTimersByTimeAsync(2000)
    expect(FakeSocket.instances.length).toBeGreaterThan(1)
  })
})

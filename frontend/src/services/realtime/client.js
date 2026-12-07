const PING_INTERVAL_MS = 20000
const PONG_TIMEOUT_MS = 45000
const BACKOFF_BASE_MS = 1000
const BACKOFF_MAX_MS = 30000
// The server closes a socket with this code when its token is missing or rejected.
const AUTH_REJECTED_CODE = 1008
const TOKEN_KEYS = ['sw_token', 'sw_display_token']

const listeners = new Set()
const rooms = new Set()
let socket = null
let reconnectTimer = null
let pingTimer = null
let lastPongAt = 0
let attempt = 0
let hasConnected = false
let currentOptions = null
let onlineListenerInstalled = false

function emit(event) {
  for (const listener of listeners) {
    try {
      listener(event)
    } catch {
      // noop
    }
  }
}

function toWsUrl(apiBase, token) {
  const base = String(apiBase || window.location.origin)
  const url = new URL(base)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  url.pathname = '/api/v1/realtime/ws'
  url.search = token ? `token=${encodeURIComponent(token)}` : ''
  return url.toString()
}

// Exponential backoff with jitter, so a restarted server is not hit by every client at once.
export function backoffDelay(attemptNumber) {
  const exponential = Math.min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * 2 ** Math.max(0, attemptNumber))
  return Math.round(exponential * (0.5 + Math.random() * 0.5))
}

function send(message) {
  if (!socket || socket.readyState !== WebSocket.OPEN) return false
  try {
    socket.send(JSON.stringify(message))
    return true
  } catch {
    return false
  }
}

function startHeartbeat() {
  stopHeartbeat()
  lastPongAt = Date.now()
  pingTimer = setInterval(() => {
    if (Date.now() - lastPongAt > PONG_TIMEOUT_MS) {
      // No pong for too long: treat the socket as dead and reconnect.
      try {
        socket?.close()
      } catch {
        // noop
      }
      return
    }
    send({ type: 'ping' })
  }, PING_INTERVAL_MS)
}

function stopHeartbeat() {
  if (pingTimer) clearInterval(pingTimer)
  pingTimer = null
}

function scheduleReconnect() {
  if (reconnectTimer || !currentOptions) return
  const delay = backoffDelay(attempt)
  attempt += 1
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null
    connect()
  }, delay)
}

function handleProtocolMessage(parsed) {
  if (parsed.type === 'pong') {
    lastPongAt = Date.now()
    return true
  }
  if (parsed.type === 'subscribed' || parsed.type === 'unsubscribed') return true
  return false
}

function currentToken() {
  return currentOptions?.tokenProvider ? currentOptions.tokenProvider() : ''
}

function connect() {
  if (typeof window === 'undefined' || typeof WebSocket === 'undefined' || !currentOptions) return
  if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return

  // Without a token there is nothing to authenticate with. Stay idle instead of
  // retrying; reconnectRealtime() is called when a token is stored.
  const token = currentToken()
  if (!token) return
  socket = new WebSocket(toWsUrl(currentOptions.apiBase, token))
  const opened = socket

  opened.onopen = () => {
    attempt = 0
    startHeartbeat()
    for (const room of rooms) send({ type: 'subscribe', room })
    const reconnected = hasConnected
    hasConnected = true
    emit({ topic: 'realtime.connected', payload: { reconnected } })
  }

  opened.onmessage = (message) => {
    let parsed
    try {
      parsed = JSON.parse(String(message.data || '{}'))
    } catch {
      return
    }
    if (handleProtocolMessage(parsed)) return
    emit(parsed)
  }

  opened.onclose = (event) => {
    stopHeartbeat()
    if (socket === opened) socket = null
    emit({ topic: 'realtime.disconnected', payload: {} })
    // A rejected token will not succeed on retry. Wait for a new token instead.
    if (event?.code === AUTH_REJECTED_CODE) return
    if (navigator.onLine) scheduleReconnect()
  }

  opened.onerror = () => {
    try {
      opened.close()
    } catch {
      // noop
    }
  }
}

export function subscribeRealtime(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

// Join a room (for example `job:12`, `warehouse` or `display:3`). The room is
// re-joined automatically after every reconnect.
export function subscribeRoom(room) {
  rooms.add(room)
  send({ type: 'subscribe', room })
  return () => {
    rooms.delete(room)
    send({ type: 'unsubscribe', room })
  }
}

// Call after a token is stored or removed, and when a tab wakes up. Opens the socket
// when a token is present, closes it when the token is gone, and otherwise does nothing.
export function reconnectRealtime() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
  if (!currentToken()) {
    if (socket) {
      try {
        socket.close()
      } catch {
        // noop
      }
      socket = null
    }
    return
  }
  if (isRealtimeOpen()) return
  attempt = 0
  connect()
}

export function isRealtimeOpen() {
  return Boolean(socket && socket.readyState === WebSocket.OPEN)
}

export function closeRealtime() {
  if (reconnectTimer) {
    clearTimeout(reconnectTimer)
    reconnectTimer = null
  }
  stopHeartbeat()
  currentOptions = null
  attempt = 0
  if (socket) {
    try {
      socket.close()
    } catch {
      // noop
    }
    socket = null
  }
}

export function startRealtime({ apiBase, tokenProvider }) {
  currentOptions = { apiBase, tokenProvider }
  connect()

  if (!onlineListenerInstalled && typeof window !== 'undefined') {
    onlineListenerInstalled = true
    window.addEventListener('online', () => reconnectRealtime())
    // Another tab signed in or out, or a display was paired there.
    window.addEventListener('storage', (event) => {
      if (TOKEN_KEYS.includes(event.key)) reconnectRealtime()
    })
  }
}

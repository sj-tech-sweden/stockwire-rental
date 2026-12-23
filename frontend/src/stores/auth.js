import axios from 'axios'
import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api } from '../boot/axios'
import { unsubscribeFromPush } from '../utils/web-push'
import { getApiBaseUrl } from '../utils/runtime-config'
import { cacheSnapshot, isOnline, queueMutation, readSnapshot } from '../services/offline/orbitSync'
import { reconnectRealtime } from '../services/realtime/client'

const publicApi = axios.create({
  baseURL: getApiBaseUrl(),
  timeout: 30000,
})

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('sw_token') || null)
  let parsedUser = null
  try {
    const raw = localStorage.getItem('sw_user')
    parsedUser = raw ? JSON.parse(raw) : null
  } catch {
    localStorage.removeItem('sw_user')
  }
  const me = ref(parsedUser)
  let _refreshToken = localStorage.getItem('sw_refresh_token') || null

  const isAuthenticated = computed(() => !!token.value)
  const isAdmin = computed(() => me.value?.role === 'admin')
  const isManager = computed(() => me.value?.role === 'manager')
  const isWarehouse = computed(() => me.value?.role === 'warehouse')
  const isViewer = computed(() => me.value?.role === 'viewer')
  const canManageSettings = computed(() => isAdmin.value)
  const canEdit = computed(() => isAdmin.value || isManager.value)
  // Scanning, packing, receiving, counting and check-in (require_warehouse on the server).
  const canScan = computed(() => canEdit.value || isWarehouse.value)
  // Prices, costs and invoices (finance_access.py on the server).
  const canSeeFinances = computed(() => canEdit.value)

  // Restore Authorization header on page reload
  if (token.value) {
    api.defaults.headers.common['Authorization'] = `Bearer ${token.value}`
  }

  function _storeRefreshToken(refreshToken) {
    _refreshToken = refreshToken
    if (refreshToken) {
      localStorage.setItem('sw_refresh_token', refreshToken)
    } else {
      localStorage.removeItem('sw_refresh_token')
    }
  }

  function _setSession(data) {
    token.value = data.access_token
    me.value = data.user
    localStorage.setItem('sw_token', data.access_token)
    localStorage.setItem('sw_user', JSON.stringify(data.user))
    api.defaults.headers.common['Authorization'] = `Bearer ${data.access_token}`
    if (data.refresh_token) {
      _storeRefreshToken(data.refresh_token)
    }
    reconnectRealtime()
  }

  function _setToken(accessToken) {
    token.value = accessToken
    localStorage.setItem('sw_token', accessToken)
    api.defaults.headers.common['Authorization'] = `Bearer ${accessToken}`
    reconnectRealtime()
  }

  function _setUser(data) {
    if (data?.user) {
      me.value = data.user
      localStorage.setItem('sw_user', JSON.stringify(data.user))
    }
    if (data?.refresh_token) {
      _storeRefreshToken(data.refresh_token)
    }
  }

  // Tells the server which session is ours: logout ends it, and a password change keeps only it.
  // Read from storage, because boot/axios.js replaces the token there when it refreshes.
  function _sessionHeaders() {
    const refreshToken = localStorage.getItem('sw_refresh_token')
    return refreshToken ? { headers: { 'X-Refresh-Token': refreshToken } } : {}
  }

  function getRefreshToken() {
    return _refreshToken
  }

  function logout() {
    unsubscribeFromPush().catch(() => {})
    api.post('/api/v1/auth/logout', null, _sessionHeaders()).catch(() => {})
    token.value = null
    me.value = null
    _refreshToken = null
    localStorage.removeItem('sw_token')
    localStorage.removeItem('sw_user')
    localStorage.removeItem('sw_refresh_token')
    delete api.defaults.headers.common['Authorization']
    reconnectRealtime()
  }

  async function login(email, password) {
    const { data } = await api.post('/api/v1/auth/login', { email, password })
    _setSession(data)
  }

  async function setup(email, password, fullName) {
    const { data } = await api.post('/api/v1/auth/setup', {
      email,
      password,
      full_name: fullName,
      role: 'admin',
    })
    _setSession(data)
  }

  async function lookUpInvitation(invitationToken) {
    const { data } = await publicApi.post('/api/v1/auth/invitations/lookup', { token: invitationToken })
    return data
  }

  async function acceptInvitation(invitationToken, password) {
    const { data } = await api.post('/api/v1/auth/invitations/accept', { token: invitationToken, password })
    _setSession(data)
  }

  // Invitations always need a connection: the server makes the link and sends the e-mail.
  const invitations = ref([])

  async function fetchInvitations() {
    const { data } = await api.get('/api/v1/auth/invitations')
    invitations.value = Array.isArray(data) ? data : []
    return invitations.value
  }

  function _storeInvitation(invitation) {
    invitations.value = [...invitations.value.filter(item => item.id !== invitation.id), invitation]
      .sort((a, b) => a.id - b.id)
  }

  async function inviteUser(payload) {
    const { data } = await api.post('/api/v1/auth/invitations', { ...payload, app_url: window.location.origin })
    _storeInvitation(data.invitation)
    return data
  }

  async function resendInvitation(id, sendEmail = true) {
    const { data } = await api.post(`/api/v1/auth/invitations/${id}/resend`, {
      send_email: sendEmail,
      app_url: window.location.origin,
    })
    _storeInvitation(data.invitation)
    return data
  }

  async function withdrawInvitation(id) {
    await api.delete(`/api/v1/auth/invitations/${id}`)
    invitations.value = invitations.value.filter(item => item.id !== id)
  }

  // User list (admin-only)
  const users = ref([])
  const apiKeys = ref([])
  const ssoProviders = ref([])

  async function fetchUsers() {
    try {
      const { data } = await api.get('/api/v1/auth/users')
      users.value = data.users || data
      await cacheSnapshot('auth.users', users.value)
      return users.value
    } catch (error) {
      if (!isOnline()) {
        const cached = await readSnapshot('auth.users')
        if (Array.isArray(cached)) {
          users.value = cached
          return users.value
        }
      }
      throw error
    }
  }

  async function createUser(payload) {
    if (!isOnline()) {
      const optimistic = { id: -Date.now(), ...payload, _offline_queued: true }
      users.value = [...users.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/auth/users', data: payload, conflictPolicy: 'guarded', clientTempId: optimistic.id })
      return optimistic
    }
    const { data } = await api.post('/api/v1/auth/users', payload)
    users.value = [...users.value, data]
    return data
  }

  async function updateUser(id, payload) {
    if (!isOnline()) {
      users.value = users.value.map(u => u.id === id ? { ...u, ...payload, _offline_queued: true } : u)
      await queueMutation({ method: 'put', url: `/api/v1/auth/users/${id}`, data: payload, conflictPolicy: 'lww' })
      return users.value.find(u => u.id === id) || { id, ...payload, _offline_queued: true }
    }
    const { data } = await api.put(`/api/v1/auth/users/${id}`, payload, _sessionHeaders())
    users.value = users.value.map(u => u.id === id ? data : u)
    return data
  }

  async function deleteUser(id) {
    if (!isOnline()) {
      users.value = users.value.filter(u => u.id !== id)
      await cacheSnapshot('auth.users', users.value)
      await queueMutation({ method: 'delete', url: `/api/v1/auth/users/${id}`, conflictPolicy: 'lww' })
      return
    }
    await api.delete(`/api/v1/auth/users/${id}`)
    users.value = users.value.filter(u => u.id !== id)
    await cacheSnapshot('auth.users', users.value)
  }

  async function checkBootstrap() {
    const { data } = await publicApi.get('/api/v1/auth/bootstrap-status')
    return data.setup_needed
  }

  async function fetchMe() {
    const { data } = await api.get('/api/v1/auth/me')
    me.value = data || null
    localStorage.setItem('sw_user', JSON.stringify(me.value))
    return me.value
  }

  async function updateMyProfile(payload) {
    const body = {
      email: String(payload?.email || '').trim(),
      full_name: String(payload?.full_name || '').trim(),
      password: String(payload?.password || '').trim() || null,
      notification_channel: String(payload?.notification_channel || me.value?.notification_channel || 'both'),
    }
    const { data } = await api.put('/api/v1/auth/me', body, _sessionHeaders())
    me.value = data || null
    localStorage.setItem('sw_user', JSON.stringify(me.value))
    return me.value
  }

  async function fetchSsoProviders() {
    const { data } = await publicApi.get('/api/v1/auth/sso/providers')
    ssoProviders.value = Array.isArray(data) ? data : []
    return ssoProviders.value
  }

  async function getOidcAuthorizeUrl(provider, redirectUri) {
    const { data } = await publicApi.get(`/api/v1/auth/sso/oidc/authorize/${encodeURIComponent(provider)}`, {
      params: { redirect_uri: redirectUri },
    })
    // Store the state in sessionStorage so it survives the redirect
    if (data?.state) {
      sessionStorage.setItem('oidc_state', data.state)
    }
    return data?.authorize_url || ''
  }

  async function oidcExchange(provider, code, redirectUri, state) {
    // Use provided state, or fall back to stored state from sessionStorage
    const oidcState = state || sessionStorage.getItem('oidc_state') || undefined
    const { data } = await api.post('/api/v1/auth/sso/oidc/exchange', {
      provider,
      code,
      redirect_uri: redirectUri,
      state: oidcState,
    })
    sessionStorage.removeItem('oidc_state')
    _setSession(data)
  }

  async function samlLogin(provider, samlResponse) {
    const { data } = await api.post('/api/v1/auth/sso/saml/login', {
      provider,
      saml_response: samlResponse,
    })
    _setSession(data)
  }

  async function forgotPassword(email) {
    await api.post('/api/v1/auth/forgot-password', { email })
  }

  async function resetPassword(token, newPassword) {
    await api.post('/api/v1/auth/reset-password', { token, new_password: newPassword })
  }

  async function fetchApiKeys() {
    try {
      const { data } = await api.get('/api/v1/auth/api-keys')
      apiKeys.value = data
      await cacheSnapshot('auth.apiKeys', apiKeys.value)
      return apiKeys.value
    } catch (error) {
      if (!isOnline()) {
        const cached = await readSnapshot('auth.apiKeys')
        if (Array.isArray(cached)) {
          apiKeys.value = cached
          return apiKeys.value
        }
      }
      throw error
    }
  }

  async function createApiKey(payload) {
    if (!isOnline()) {
      const optimistic = {
        id: -Date.now(),
        name: payload?.name || 'offline-key',
        _offline_queued: true,
      }
      apiKeys.value = [...apiKeys.value, optimistic]
      await queueMutation({ method: 'post', url: '/api/v1/auth/api-keys', data: payload, conflictPolicy: 'guarded', clientTempId: optimistic.id })
      return optimistic
    }
    const { data } = await api.post('/api/v1/auth/api-keys', payload)
    apiKeys.value = [...apiKeys.value, data]
    return data
  }

  async function deleteApiKey(id) {
    if (!isOnline()) {
      apiKeys.value = apiKeys.value.filter(k => k.id !== id)
      await cacheSnapshot('auth.apiKeys', apiKeys.value)
      await queueMutation({ method: 'delete', url: `/api/v1/auth/api-keys/${id}`, conflictPolicy: 'lww' })
      return
    }
    await api.delete(`/api/v1/auth/api-keys/${id}`)
    apiKeys.value = apiKeys.value.filter(k => k.id !== id)
    await cacheSnapshot('auth.apiKeys', apiKeys.value)
  }

  return {
    me,
    token,
    isAuthenticated,
    isAdmin,
    isManager,
    isWarehouse,
    isViewer,
    canManageSettings,
    canEdit,
    canScan,
    canSeeFinances,
    _setToken,
    _setUser,
    getRefreshToken,
    login,
    setup,
    logout,
    checkBootstrap,
    fetchMe,
    updateMyProfile,
    ssoProviders,
    forgotPassword,
    resetPassword,
    fetchSsoProviders,
    getOidcAuthorizeUrl,
    oidcExchange,
    samlLogin,
    lookUpInvitation,
    acceptInvitation,
    invitations,
    fetchInvitations,
    inviteUser,
    resendInvitation,
    withdrawInvitation,
    users,
    fetchUsers,
    createUser,
    updateUser,
    deleteUser,
    apiKeys,
    fetchApiKeys,
    createApiKey,
    deleteApiKey,
  }
})

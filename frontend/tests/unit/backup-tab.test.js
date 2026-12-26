import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick, reactive } from 'vue'
import { createI18n } from 'vue-i18n'

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/realtime/client', () => ({ reconnectRealtime: vi.fn() }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: vi.fn(() => true), queueMutation: vi.fn(), cacheSnapshot: vi.fn(), readSnapshot: vi.fn(async () => null),
}))
vi.mock('../../src/services/restore', () => ({
  takeRestoreFailure: vi.fn(async () => null), rememberRestore: vi.fn(), fetchRestoreStatus: vi.fn(), checkRestore: vi.fn(),
}))

import { api } from '../../src/boot/axios'
import BackupRestoreDialog from '../../src/components/BackupRestoreDialog.vue'
import SettingsBackupTab from '../../src/components/settings/SettingsBackupTab.vue'
import { useBackupsStore } from '../../src/stores/backups'

const URL_ = '/api/v1/backups'
const NAME = 'stockwire-20261223-030000-1.0.0-scheduled'
const settings = {
  schedule: { enabled: false, frequency: 'daily', weekday: 0, time: '03:00', timezone: 'UTC', keep: 14 },
  server: { encrypt: false },
  s3: {
    enabled: false, endpoint_url: '', region: '', bucket: '', prefix: 'p', access_key_id: '',
    has_secret_access_key: false, encrypt: false,
  },
}
let app
const flush = async () => {
  for (let i = 0; i < 8; i += 1) {
    await Promise.resolve()
    await nextTick()
  }
}

async function mount(component, props = {}) {
  const el = document.body.appendChild(document.createElement('div'))
  app = createApp({ render: () => h(component, props) })
  const components = Object.fromEntries(Object.entries(QuasarClient).filter(([name]) => /^Q[A-Z]/.test(name)))
  const directives = { Ripple: QuasarClient.Ripple, ClosePopup: QuasarClient.ClosePopup }
  app.use(createPinia())
    .use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
    .use(QuasarClient.Quasar, { components, directives, plugins: { Notify: QuasarClient.Notify, Dialog: QuasarClient.Dialog } })
  app.mount(el)
  await flush()
}
const find = name => document.querySelector(`[data-test="${name}"]`)
const type = async (name, value) => {
  const input = find(name).matches('input') ? find(name) : find(name).querySelector('input')
  input.value = value
  input.dispatchEvent(new Event('input', { bubbles: true }))
  await flush()
}

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  api.get.mockImplementation(async url => ({
    data: {
      [URL_]: { backups: [{ name: NAME, created_at: '2026-12-23T03:00:00Z', version: '1.0.0', kind: 'scheduled', copies: [{ place: 'server', encrypted: false, size: 5_000_000 }] }], s3_error: null },
      [`${URL_}/overview`]: { task: null, last_success_at: '2026-12-23T03:00:00Z', last_error: null, paused: false, uploads_in_s3: false },
      [`${URL_}/settings`]: structuredClone(settings),
    }[url],
  }))
  api.put.mockImplementation(async (_, payload) => ({ data: { ...settings, server: { encrypt: payload.server?.encrypt } } }))
})

afterEach(() => {
  app?.unmount()
  app = null
  document.body.innerHTML = ''
})

describe('backup settings', () => {
  it('warns while there is no copy outside the server', async () => {
    await mount(SettingsBackupTab)
    expect(find('only-here')).not.toBeNull()
    expect(find('backup-row').textContent).toContain('5 MB')
  })

  it('turns encryption on only after the user has saved the key', async () => {
    api.post.mockResolvedValue({ data: { key: 'AAAAA-BBBBB' } })
    await mount(SettingsBackupTab)
    find('encrypt-server').click()
    await flush()
    expect(find('backup-key').value).toBe('AAAAA-BBBBB')
    expect(find('use-key').disabled || find('use-key').classList.contains('disabled')).toBe(true)
    find('use-key').click()
    await flush()
    expect(find('encrypt-server').getAttribute('aria-checked')).toBe('false')

    find('key-saved').click()
    await flush()
    find('use-key').click()
    await flush()
    expect(find('encrypt-server').getAttribute('aria-checked')).toBe('true')
    find('save').click()
    await flush()
    await vi.waitFor(() => expect(api.put).toHaveBeenCalled())
    const [, payload] = api.put.mock.calls[0]
    expect(payload.server).toEqual({ encrypt: true, key: 'AAAAA-BBBBB' })
    expect(payload.s3.encrypt).toBe(false)
  })

  it('saves a time that is typed in a short way, and nothing while it is not a time', async () => {
    await mount(SettingsBackupTab)
    find('schedule').click()
    await flush()
    await type('backup-time', '2560')
    find('save').click()
    await vi.waitFor(() => expect(document.body.textContent).toContain(en.common.invalidTime))
    expect(api.put).not.toHaveBeenCalled()
    await type('backup-time', '430')
    find('save').click()
    await vi.waitFor(() => expect(api.put).toHaveBeenCalled())
    expect(api.put.mock.calls[0][1].schedule).toMatchObject({ enabled: true, time: '04:30' })
  })
})

describe('restoring', () => {
  const content = { app_version: '1.0.0', created_at: '2026-12-23T03:00:00Z', postgres_version: 19, uploads: 'included', environment: [] }

  it('needs the password and the typed word', async () => {
    api.post.mockResolvedValueOnce({ data: content }).mockResolvedValue({ data: { id: 'r1' } })
    await mount(BackupRestoreDialog, { modelValue: true, name: NAME })
    await type('restore-confirm', 'yes')
    await type('restore-password', 'secret')
    expect(find('restore-start').disabled || find('restore-start').getAttribute('aria-disabled')).toBeTruthy()
    await type('restore-confirm', 'restore')
    document.querySelector('#restore-form').dispatchEvent(new Event('submit', { cancelable: true }))
    await vi.waitFor(() => expect(api.post).toHaveBeenLastCalledWith(
      `${URL_}/files/${NAME}/restore`, { key: null, password: 'secret' }, expect.anything(),
    ))
  })

  it('shows the backup it was opened for last, also when an earlier answer comes late', async () => {
    let answerFirst
    api.post.mockReturnValueOnce(new Promise(resolve => { answerFirst = resolve }))
      .mockResolvedValue({ data: { ...content, app_version: '2.0.0' } })
    const props = reactive({ modelValue: true, name: 'a' })
    await mount(BackupRestoreDialog, props)
    props.modelValue = false
    await flush()
    Object.assign(props, { modelValue: true, name: 'b' })
    await flush()
    answerFirst({ data: content })
    await flush()
    expect(document.body.textContent).toContain('version 2.0.0')
  })

  it('asks for the key, and shows the settings that this server lacks', async () => {
    const refuse = code => Object.assign(new Error(), { response: { status: 422, data: { detail: { code } } } })
    api.post.mockRejectedValueOnce(refuse('key_needed')).mockResolvedValue({ data: { ...content, environment: ['A=1', 'B=2'] } })
    await mount(BackupRestoreDialog, { modelValue: true, name: NAME, setup: true })
    expect(find('restore-error')).toBeNull()
    await type('restore-key', ' AAAAA ')
    find('restore-key').closest('form').dispatchEvent(new Event('submit', { cancelable: true }))
    await flush()
    expect(api.post).toHaveBeenLastCalledWith(`${URL_}/files/${NAME}/inspect`, { key: 'AAAAA' }, expect.anything())
    expect(find('environment').value).toBe('A=1\nB=2')
    // On a new server there is no data to lose.
    expect(find('restore-confirm')).toBeNull()
  })
})

describe('uploading a backup', () => {
  it('sends the file in pieces and tries a piece again', async () => {
    vi.useFakeTimers()
    api.post.mockImplementation(async url => ({ data: url.endsWith('/finish') ? { name: NAME } : { id: 'u1', piece_bytes: 4 } }))
    const pieces = []
    let failed = false
    api.put.mockImplementation(async (url, piece) => {
      if (url.endsWith('offset=4') && !failed) {
        failed = true
        throw new Error('Network Error')
      }
      pieces.push([url.split('=')[1], piece.size])
    })
    const progress = []
    const done = useBackupsStore().upload(new File(['0123456789'], 'b.tar'), value => progress.push(value))
    await vi.runAllTimersAsync()
    expect(await done).toBe(NAME)
    expect(pieces).toEqual([['0', 4], ['4', 4], ['8', 2]])
    expect(progress).toEqual([0.4, 0.8, 1])
    vi.useRealTimers()
  })

  it('frees the space again when it fails', async () => {
    api.post.mockResolvedValue({ data: { id: 'u1', piece_bytes: 4 } })
    api.put.mockRejectedValue(Object.assign(new Error(), { response: { status: 413 } }))
    api.delete.mockResolvedValue({})
    await expect(useBackupsStore().upload(new File(['0123'], 'b.tar'))).rejects.toThrow()
    expect(api.delete).toHaveBeenCalledWith(`${URL_}/uploads/u1`)
  })
})

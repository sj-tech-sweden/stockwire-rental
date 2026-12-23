import { createPinia, setActivePinia } from 'pinia'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() } }))
vi.mock('../../src/services/realtime/client', () => ({ reconnectRealtime: vi.fn() }))
vi.mock('../../src/services/offline/orbitSync', () => ({
  isOnline: vi.fn(() => true),
  queueMutation: vi.fn(),
  cacheSnapshot: vi.fn(),
  readSnapshot: vi.fn(async () => null),
}))

import { api } from '../../src/boot/axios'
import UserInvitations from '../../src/components/UserInvitations.vue'
import { isOnline, queueMutation } from '../../src/services/offline/orbitSync'
import { useFirstStartStore } from '../../src/stores/firstStart'
import { addPath, buildTree, flatten, parsePath, tick, toggle } from '../../src/utils/category-choice'
import { isLocalLink } from '../../src/utils/local-link'

const URL_ = '/api/v1/settings/first-start'
const steps = changes => ({ company: null, modules: null, categories: null, email: null, users: null, ...changes })
const translator = messages => key => key.split('.').reduce((value, part) => value[part], messages)

beforeEach(() => {
  vi.clearAllMocks()
  isOnline.mockReturnValue(true)
  setActivePinia(createPinia())
})

describe('first start guide progress', () => {
  it('continues at the first step that nobody has done or skipped', async () => {
    const store = useFirstStartStore()
    // Nothing is shown before the server has answered.
    expect(store.hidden).toBe(true)
    api.get.mockResolvedValue({ data: { steps: steps({ company: 'done', modules: 'skipped' }), hidden: false } })
    await store.fetch()
    expect(store.nextStep).toBe('categories')
    expect(store.stepsLeft).toBe(4)

    const all = Object.fromEntries(Object.keys(steps()).map(key => [key, 'skipped']))
    api.put.mockResolvedValue({ data: { steps: all, hidden: false } })
    await store.setStep('users', 'skipped')
    expect(api.put).toHaveBeenCalledWith(`${URL_}/steps/users`, { status: 'skipped' })
    expect(store.nextStep).toBe(null)
    expect(store.stepsLeft).toBe(5)
  })

  it('hides the reminder, also offline', async () => {
    const store = useFirstStartStore()
    api.get.mockResolvedValue({ data: { steps: steps(), hidden: false } })
    await store.fetch()
    isOnline.mockReturnValue(false)
    await store.hide()
    expect(store.hidden).toBe(true)
    expect(queueMutation).toHaveBeenCalledWith({ method: 'put', url: URL_, data: { hidden: true } })
  })
})

describe('category choice', () => {
  const t = translator(sv)

  it('puts a category written as it is shown under the one that is stored in English', () => {
    const tree = buildTree([['Audio', 'Speakers'], ['Audio', 'Cables', 'XLR']], [], t)
    const node = addPath(tree, parsePath(` ${t('settings.prefill.categories.audio').toLowerCase()} >  Megafoner > `), t)
    expect(node.path).toEqual(['Audio', 'Megafoner'])
    // Adding the same one twice doesn't double it.
    const count = flatten(tree).length
    addPath(tree, ['Audio', 'megafoner'], t)
    expect(flatten(tree)).toHaveLength(count)
  })

  it('shows existing categories next to the suggestions, also when they are named in Swedish', () => {
    const existing = [{ name: 'Ljud', children: [{ name: 'Speakers', children: [] }] }, { name: 'Tents' }]
    const tree = buildTree([['Audio', 'Speakers'], ['Audio', 'Mixers']], existing, t)
    expect(flatten(tree).map(node => [node.path.join('>'), !!node.existing])).toEqual([
      ['Ljud', true], ['Ljud>Speakers', true], ['Ljud>Mixers', false], ['Tents', true],
    ])
  })

  it('ticks what is above and below, and lets a category go without what is below it', () => {
    const tree = buildTree([['A', 'B', 'C'], ['A', 'D']], [], t)
    expect(toggle(tree, [], ['/a'])).toEqual(['/a', '/a/b', '/a/b/c', '/a/d'])
    expect(toggle(tree, [], ['/a/b/c'])).toEqual(['/a', '/a/b', '/a/b/c'])
    expect(toggle(tree, ['/a', '/a/b', '/a/b/c'], ['/a', '/a/b/c'])).toEqual(['/a'])
    expect(tick(tree, [], '/a/b', { below: false })).toEqual(['/a', '/a/b'])
  })

  it('keeps an existing category ticked and switches what is below it', () => {
    const tree = buildTree([['A', 'B'], ['A', 'C']], [{ name: 'A', children: [] }], t)
    expect(toggle(tree, ['/a'], [])).toEqual(['/a', '/a/b', '/a/c'])
    expect(toggle(tree, ['/a', '/a/b', '/a/c'], ['/a/b', '/a/c'])).toEqual(['/a'])
  })

  it('ignores empty input', () => {
    expect(parsePath(' > ')).toEqual([])
  })
})

it('knows which links only work on this computer', () => {
  for (const link of ['http://localhost:9000/invitation/x', 'http://127.0.0.1/x', 'http://[::1]:9000/x']) {
    expect(isLocalLink(link)).toBe(true)
  }
  for (const link of ['http://192.168.1.20:9000/x', 'https://localhost.example.com/x', '']) {
    expect(isLocalLink(link)).toBe(false)
  }
})

describe('inviting colleagues', () => {
  const components = Object.fromEntries(
    Object.entries(QuasarClient).filter(([name, value]) => /^Q[A-Z]/.test(name) && value?.name),
  )
  let app
  let component

  const flush = async () => {
    for (let i = 0; i < 20; i += 1) {
      await Promise.resolve()
      await nextTick()
    }
  }

  async function mount() {
    api.get.mockResolvedValue({ data: [] })
    const el = document.createElement('div')
    document.body.appendChild(el)
    app = createApp({ render: () => h(UserInvitations, { ref: (value) => { component = value } }) })
    app.use(createPinia())
      .use(createI18n({ legacy: false, locale: 'en', messages: { en, sv } }))
      .use(QuasarClient.Quasar, { components, plugins: { Notify: QuasarClient.Notify, Dialog: QuasarClient.Dialog } })
    app.mount(el)
    await flush()
    return el
  }

  async function fill(el, name, email) {
    const inputs = el.querySelectorAll('input')
    for (const [input, value] of [[inputs[0], name], [inputs[1], email]]) {
      input.value = value
      input.dispatchEvent(new Event('input', { bubbles: true }))
    }
    await flush()
  }

  const answer = email_status => ({
    data: {
      invitation: {
        id: 1, email: 'kim@example.com', full_name: 'Kim', role: 'warehouse', email_status,
        expires_at: new Date(Date.now() + 86400000).toISOString(),
      },
      link: 'https://rental.example.com/invitation/secret',
      email_error: null,
    },
  })

  afterEach(() => {
    app?.unmount()
    document.body.innerHTML = ''
  })

  it('counts as skipped when nobody was invited', async () => {
    await mount()
    expect(await component.saveStep()).toBe('skipped')
    expect(api.post).not.toHaveBeenCalled()
  })

  it('invites someone who was typed in, and stays while the link has to be copied', async () => {
    const el = await mount()
    await fill(el, 'Kim', 'kim@example.com')
    api.post.mockResolvedValue(answer('not_sent'))
    expect(await component.saveStep()).toBe(false)
    expect(api.post).toHaveBeenCalledWith('/api/v1/auth/invitations', {
      full_name: 'Kim', email: 'kim@example.com', role: 'warehouse', app_url: window.location.origin,
    })
    await flush()
    expect(document.querySelector('[data-test="invitation-link"]').value).toContain('/invitation/secret')
    // The invitation is made, so the next press moves on.
    expect(await component.saveStep()).toBe('done')
    expect(api.post).toHaveBeenCalledTimes(1)
  })

  it('moves on directly when the e-mail was sent, and not when it failed to save', async () => {
    const el = await mount()
    await fill(el, 'Kim', 'kim@example.com')
    api.post.mockRejectedValueOnce({ response: { status: 409, data: { detail: 'Already invited' } } })
    expect(await component.saveStep()).toBe(false)
    api.post.mockResolvedValue(answer('sent'))
    expect(await component.saveStep()).toBe('done')
  })
})

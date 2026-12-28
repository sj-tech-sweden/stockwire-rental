import { createPinia, setActivePinia } from 'pinia'
import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: { get: vi.fn(), put: vi.fn(), post: vi.fn() } }))

import { api } from '../../src/boot/axios'
import SettingsLlmTab from '../../src/components/settings/SettingsLlmTab.vue'
import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'
import { useSettingsStore } from '../../src/stores/settings'

const LLM = { base_url: 'https://api.openai.com/v1', model: 'gpt-4o', has_api_key: true }
let app
let el
let resource
const button = text => [...el.querySelectorAll('button')].find(item => item.textContent.trim().endsWith(text))
const dropped = () => el.querySelector('[data-test="key-dropped"]')

beforeEach(async () => {
  resource = 'https://stockwire.example/mcp'
  api.get.mockImplementation(async url => {
    if (url.startsWith('/.well-known')) {
      if (!resource) throw new Error('Not found')
      return { data: { resource } }
    }
    return { data: { llm: LLM } }
  })
  api.put.mockImplementation(async (url, data) => ({ data }))
})
async function mount() {
  el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(SettingsLlmTab) })
  const pinia = createPinia()
  setActivePinia(pinia)
  app.use(pinia)
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.use(QuasarClient.Quasar, {
    components: Object.fromEntries(Object.entries(QuasarClient).filter(([name]) => /^Q[A-Z]/.test(name))),
    plugins: { Notify: QuasarClient.Notify },
  })
  app.mount(el)
  await vi.waitFor(() => expect(el.querySelector('input[placeholder="http://localhost:11434/v1"]').value).toBe(LLM.base_url))
}
afterEach(() => {
  app?.unmount()
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

it('says that the saved key is not used for another provider', async () => {
  await mount()
  expect(dropped()).toBeNull()
  button('Google Gemini').click()
  await nextTick()
  expect(dropped()).not.toBeNull()
  button('OpenAI').click()
  await nextTick()
  expect(dropped()).toBeNull()
})

it('shows the address for the Claude app, and warns when the app cannot reach it', async () => {
  await mount()
  const card = () => el.querySelector('[data-test="mcp-card"]')
  await vi.waitFor(() => expect(card().querySelector('input').value).toBe(resource))
  expect(card().textContent).not.toContain('can only connect')
  app.unmount()
  el.remove()
  resource = 'http://localhost:9000/mcp'
  await mount()
  await vi.waitFor(() => expect(card().textContent).toContain('can only connect'))
})

it('links to the help article with the steps', async () => {
  await mount()
  await vi.waitFor(() => expect(el.querySelector('[data-test="mcp-card"]').textContent).toContain(en.settings.llm.mcp.guide))
  for (const { help } of [en, sv]) {
    const article = help.articles.claudeApp
    expect(help.articles[article.parent].group).toBe(article.group)
    expect(article.sections.flatMap(section => section.body).join(' ')).toContain('Customize > Connectors')
  }
})

it('does not show the address when there is no MCP server', async () => {
  resource = null
  await mount()
  await nextTick()
  expect(el.querySelector('[data-test="mcp-card"]')).toBeNull()
})

it('leaves the assistant out when other integrations are saved', async () => {
  await mount()
  await useSettingsStore().updateIntegrations({ stockwire_instances: [] })
  expect(api.put.mock.calls[0][1]).not.toHaveProperty('llm')
  button('Save').click()
  await vi.waitFor(() => expect(api.put).toHaveBeenCalledTimes(2))
  expect(api.put.mock.calls[1][1].llm).toMatchObject({ base_url: LLM.base_url, model: LLM.model, api_key: '' })
})

it('sets up Claude with only a key, and tries it before it is saved', async () => {
  await mount()
  button('Claude').click()
  await nextTick()
  expect(button('Claude').getAttribute('aria-pressed')).toBe('true')
  expect(el.querySelector('[data-test="claude-help"] a').href).toBe('https://platform.claude.com/keys/api-keys')
  const key = el.querySelector('input[type="password"]')
  key.value = 'KEY'
  key.dispatchEvent(new Event('input'))
  await nextTick()

  api.post.mockResolvedValueOnce({ data: { ok: true, models: [{ id: 'claude-opus-5-6', name: 'Claude Opus 5.6' }] } })
  button('Test Connection').click()
  await vi.waitFor(() => expect(el.querySelector('[data-test="test-result"]').textContent).toContain('It works'))
  const claude = { base_url: 'https://api.anthropic.com/v1/', api_key: 'KEY', model: 'claude-opus-5-6' }
  expect(api.post).toHaveBeenCalledWith('/api/v1/assistant/models', claude)
  expect(api.put).not.toHaveBeenCalled()

  button('Save').click()
  await vi.waitFor(() => expect(api.put).toHaveBeenCalled())
  expect(api.put.mock.calls[0][1].llm).toMatchObject(claude)
})

import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

vi.mock('quasar', async () => import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({ api: {} }))
vi.mock('../../src/services/offline/orbitSync', () => ({ isOnline: () => true }))

Element.prototype.scrollTo ??= () => {} // jsdom has none, and the open list uses it

let app
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })
const options = [{ value: '', label: 'Not chosen here' }, { value: 'box', label: 'Plain box' }, { value: 'fresnel', label: 'Fresnel' }, { value: 'speaker', label: 'Speaker' }]

async function mount(modelValue) {
  const { default: ModelSelect } = await import('../../src/components/ModelSelect.vue')
  const el = document.body.appendChild(document.createElement('div'))
  const chosen = vi.fn()
  app = createApp({ render: () => h(ModelSelect, { modelValue, options, 'onUpdate:modelValue': chosen }) })
  app.use(QuasarClient.Quasar).use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.mount(el)
  await nextTick()
  const input = el.querySelector('input')
  const type = async (text) => {
    input.focus()
    input.value = text
    input.dispatchEvent(new Event('input', { bubbles: true }))
    await vi.waitFor(() => expect(document.querySelectorAll('.q-menu .q-item').length).toBeGreaterThan(0))
    await nextTick()
    return [...document.querySelectorAll('.q-menu .q-item')]
  }
  return { input, chosen, type }
}

describe('ModelSelect', () => {
  it('names the choice of nothing, and gives it back as nothing', async () => {
    const { input, chosen, type } = await mount('')
    expect(input.value).toBe('Not chosen here')
    const [item] = await type('not chosen')
    item.click()
    await nextTick()
    expect(chosen.mock.calls.every(([value]) => value === '')).toBe(true)
  })

  it('finds a model by its group', async () => {
    const { chosen, type } = await mount('speaker')
    const items = await type('lighting')
    expect(items.map(item => item.textContent.trim())).toEqual(['FresnelLighting'])
    items[0].click()
    await nextTick()
    expect(chosen).toHaveBeenLastCalledWith('fresnel')
  })
})

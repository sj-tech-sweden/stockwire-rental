import { createApp, h, nextTick, reactive } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, describe, expect, it } from 'vitest'
import en from '../../src/i18n/locales/en'
import SelectionBar from '../../src/components/SelectionBar.vue'
import { currentRows } from '../../src/utils/current-rows'

let app
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })

function mount(start) {
  const state = reactive({ rows: [], selected: [], filtered: false, loading: false, ...start })
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({ render: () => h(SelectionBar, { ...state, 'onUpdate:selected': (value) => { state.selected = value } }, () => h('i', { class: 'action' })) })
  app.use(QuasarClient.Quasar, { components: { QBtn: QuasarClient.QBtn } }).use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.mount(el)
  return { state, el, button: () => el.querySelector('[data-test=select-matching]') }
}
const rows = (...ids) => ids.map(id => ({ id }))

describe('SelectionBar', () => {
  it('shows nothing until something is searched or selected', async () => {
    const { state, el, button } = mount({ rows: rows(1, 2) })
    expect(el.querySelector('[data-test=selection-bar]')).toBe(null)
    state.selected = rows(1)
    await nextTick()
    expect(button().textContent).toContain('Select all 2')
    expect(button().textContent).not.toContain('match')
  })

  it('selects every match and keeps what was selected before', async () => {
    const { state, el, button } = mount({ rows: rows(1, 2, 3), selected: rows(3, 9), filtered: true })
    expect(el.querySelector('[data-test=selection-hidden]').textContent).toContain('1')
    expect(button().textContent).toContain('Select all 3 that match')
    button().click()
    await nextTick()
    expect(state.selected.map(row => row.id)).toEqual([3, 9, 1, 2])
    expect(button()).toBe(null)
    expect(el.querySelector('.action')).toBeTruthy()
  })

  it('offers it for a search before anything is selected, but not while loading or without matches', async () => {
    const { state, el, button } = mount({ rows: rows(1), filtered: true, loading: true })
    expect(el.querySelector('.action')).toBe(null)
    expect(button().disabled).toBe(true)
    state.rows = []
    await nextTick()
    expect(button()).toBe(null)
  })

  it('keeps a selection to the rows that still exist, as they are now', () => {
    const now = [{ id: 1, name: 'new' }, { id: 3 }]
    expect(currentRows([{ id: 2 }, { id: 1, name: 'old' }], now)).toEqual([{ id: 1, name: 'new' }])
  })
})

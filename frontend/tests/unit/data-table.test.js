import { createApp, h, nextTick, reactive } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import DataTable from '../../src/components/DataTable.vue'
import en from '../../src/i18n/locales/en'
import { withSizes } from '../../src/utils/table-columns'

const auth = reactive({ me: { id: 7 } })
vi.mock('../../src/stores/auth', () => ({ useAuthStore: () => auth }))
vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))

const COLUMNS = [{ name: 'name', label: 'Name', field: 'name' }, { name: 'city', label: 'City', field: 'city' }]
let app
beforeEach(() => localStorage.clear())
afterEach(() => {
  app?.unmount()
  document.body.innerHTML = ''
})

function mount() {
  const el = document.createElement('div')
  document.body.appendChild(el)
  app = createApp({
    render: () => h(DataTable, { name: 'venues', columns: COLUMNS, rows: [{ id: 1, name: 'Globen', city: 'Stockholm' }], rowKey: 'id' }, {
      'body-cell-city': ({ value }) => h('td', { class: 'own-cell' }, value.toUpperCase()),
    }),
  })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.use(QuasarClient.Quasar)
  app.mount(el)
  return el
}
const names = el => [...el.querySelectorAll('thead th')].map(th => th.firstChild.textContent.trim())

it('shows the columns that this user chose, and passes the slots on', async () => {
  const el = mount()
  expect(names(el)).toEqual(['Name', 'City'])
  expect(el.querySelector('.own-cell').textContent).toBe('STOCKHOLM')

  ;[...el.querySelectorAll('button')].find(button => button.textContent.includes('Columns')).click()
  const city = await vi.waitFor(() => {
    const found = [...document.querySelectorAll('.ec-table__chooser .q-checkbox')][1]
    expect(found).toBeTruthy()
    return found
  })
  city.click()
  await nextTick()
  expect(names(el)).toEqual(['Name'])
  expect(Object.keys(localStorage)).toContain('stockwire.table.7.venues')

  // Someone else on the same computer
  auth.me = { id: 8 }
  await nextTick()
  expect(names(el)).toEqual(['Name', 'City'])
  auth.me = { id: 7 }
})

it('gives every column a width, and lets a page decide', () => {
  const [date, own, buttons] = withSizes([{ name: 'start_date' }, { name: 'id', width: 300 }, { name: 'actions', buttons: 3 }])
  expect(date).toMatchObject({ width: 120, grow: 0 })
  expect(own.width).toBe(300)
  expect(buttons).toEqual({ name: 'actions', width: 151, grow: 0 })
})

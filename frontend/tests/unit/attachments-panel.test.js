import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import en from '../../src/i18n/locales/en'

const file = (id, original_filename, content_type) => ({
  id, original_filename, content_type, size_bytes: 1, entity_type: 'job', entity_id: 1, category: 'other', download_url: `/files/${id}`,
})
const files = [
  file(1, 'plan.pdf', 'application/pdf'),
  file(2, 'invoice.pdf', 'text/html'),
  file(3, 'x.xml', 'application/pdf+xml'),
  file(4, 'logo.svg', 'image/svg+xml'),
  file(5, 'notes.txt', 'text/plain; charset=utf-8'),
]

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/axios', () => ({
  api: { get: async url => ({ data: new Blob(['x'], { type: files[url.slice(7) - 1].content_type }) }) },
}))
vi.mock('../../src/stores/auth', () => ({ useAuthStore: () => ({}) }))
vi.mock('../../src/stores/storage', () => ({ useStorageStore: () => ({ files, fetchFiles: async () => {} }) }))
import EntityAttachmentsPanel from '../../src/components/EntityAttachmentsPanel.vue'

globalThis.ResizeObserver ||= class { observe() {} unobserve() {} disconnect() {} }

let app
let blobs
beforeEach(() => {
  blobs = []
  URL.createObjectURL = vi.fn(blob => `blob:${blobs.push(blob)}`)
  URL.revokeObjectURL = vi.fn()
  window.open = vi.fn()
  HTMLAnchorElement.prototype.click = vi.fn()
})
afterEach(() => { app?.unmount(); document.body.innerHTML = '' })
async function flush() { for (let i = 0; i < 40; i += 1) { await Promise.resolve(); await nextTick() } }

it('never lets an uploaded file run as a page of the app', async () => {
  const el = document.body.appendChild(document.createElement('div'))
  app = createApp({ render: () => h(EntityAttachmentsPanel, { entityType: 'job', entityId: 1, defaultOpen: true }) })
  app.use(QuasarClient.Quasar, { components: QuasarClient, plugins: { Notify: QuasarClient.Notify, Dialog: QuasarClient.Dialog } })
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
  app.mount(el)
  await flush()

  // Shown in a frame on the page, so it is always read as a PDF.
  const frames = [...document.querySelectorAll('iframe')]
  expect(frames).toHaveLength(2)
  for (const frame of frames) {
    const number = Number(frame.getAttribute('src').match(/^blob:(\d+)/)[1])
    expect(blobs[number - 1].type).toBe('application/pdf')
  }

  const opened = []
  for (const [index, button] of [...document.querySelectorAll('[aria-label="Open"]')].entries()) {
    window.open.mockClear()
    button.click()
    await flush()
    if (window.open.mock.calls.length) opened.push(files[index].original_filename)
  }
  expect(opened).toEqual(['plan.pdf', 'notes.txt'])
})

import 'fake-indexeddb/auto'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, expect, it, vi } from 'vitest'
import { createApp } from 'vue'
import { createI18n } from 'vue-i18n'

import HeldChangesBanner from '../../src/components/HeldChangesBanner.vue'
import en from '../../src/i18n/locales/en'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))
vi.mock('../../src/boot/orbit-sync', () => ({ flushQueue: vi.fn() }))

import { flushQueue } from '../../src/boot/orbit-sync'
import { holdQueuedMutations, listQueuedMutations, queueMutation } from '../../src/services/offline/orbitSync'

let app
afterEach(() => app.unmount())

it('lets anyone look through their own changes and send the rest', async () => {
  await queueMutation({ method: 'post', url: '/api/v1/inventory/scan/process', data: { code: 'A-1' } })
  await queueMutation({ method: 'post', url: '/api/v1/inventory/scan/process', data: { code: 'A-2' } })
  await holdQueuedMutations()
  app = createApp(HeldChangesBanner)
  const components = Object.fromEntries(Object.entries(QuasarClient).filter(([name]) => /^Q[A-Z]/.test(name)))
  app.use(createI18n({ legacy: false, locale: 'en', messages: { en } }))
    .use(QuasarClient.Quasar, { components, directives: { Ripple: QuasarClient.Ripple, ClosePopup: QuasarClient.ClosePopup } })
    .mount(document.body.appendChild(document.createElement('div')))
  await vi.waitFor(() => expect(document.querySelector('[data-test="review-held"]')).not.toBeNull())
  document.querySelector('[data-test="review-held"]').click()
  await vi.waitFor(() => expect(document.body.textContent).toContain('A-2'))
  document.querySelector('[aria-label="Delete"]').click()
  await vi.waitFor(() => expect(document.body.textContent).not.toContain('A-1'))
  document.querySelector('[data-test="send-held"]').click()
  await vi.waitFor(() => expect(flushQueue).toHaveBeenCalledOnce())
  expect((await listQueuedMutations()).map(row => [row.data.code, row.held])).toEqual([['A-2', false]])
})

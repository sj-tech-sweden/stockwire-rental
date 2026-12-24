import { createApp, h, nextTick } from 'vue'
import * as QuasarClient from 'quasar/dist/quasar.client.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { confirm } from '../../src/utils/confirm'

vi.mock('quasar', async () => await import('quasar/dist/quasar.client.js'))

const t = key => key
let app
beforeEach(() => {
  app = createApp({ render: () => h('div') })
  app.use(QuasarClient.Quasar, { plugins: { Dialog: QuasarClient.Dialog } })
  app.mount(document.createElement('div'))
})
afterEach(() => { app.unmount(); document.body.innerHTML = '' })

async function ask(options) {
  const answers = []
  confirm(app.config.globalProperties.$q, t, { title: 'Delete job', message: 'Sure?', okLabel: 'Delete', ...options })
    .onOk(() => answers.push('ok'))
    .onCancel(() => answers.push('cancel'))
  await nextTick()
  await nextTick()
  const buttons = [...document.querySelectorAll('.q-dialog .q-btn')]
  return { answers, buttons, text: document.querySelector('.q-dialog').textContent }
}

describe('confirm', () => {
  it('asks with a translated cancel button, and gives the answer', async () => {
    const { answers, buttons, text } = await ask()
    expect(text).toContain('Delete job')
    expect(text).toContain('Sure?')
    expect(buttons.map(button => button.textContent)).toEqual(['app.actions.cancel', 'Delete'])
    buttons[1].click()
    await vi.waitFor(() => expect(answers).toEqual(['ok']))
  })
  it('does nothing when the answer is cancel, and marks what cannot be undone', async () => {
    const { answers, buttons } = await ask({ danger: true })
    expect(buttons[1].className).toContain('bg-negative')
    buttons[0].click()
    await vi.waitFor(() => expect(answers).toEqual(['cancel']))
  })
})

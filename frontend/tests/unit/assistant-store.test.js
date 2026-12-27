import { createPinia, setActivePinia } from 'pinia'
import { nextTick, watch } from 'vue'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

vi.mock('../../src/stores/auth', () => ({ useAuthStore: () => ({ token: 'token' }) }))

import { useAssistantStore } from '../../src/stores/assistantStore'

let store
// Answers with the events one at a time: each `next()` sends one more.
function stream() {
  let controller
  const body = new ReadableStream({ start: value => { controller = value } })
  fetch.mockResolvedValueOnce({ ok: true, body })
  return {
    send: event => controller.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`)),
    close: () => controller.close(),
  }
}
const sent = call => JSON.parse(fetch.mock.calls[call][1].body)

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn())
  setActivePinia(createPinia())
  store = useAssistantStore()
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('shows an answer while it is written', async () => {
  const shown = []
  watch(() => store.messages.at(-1)?.text, text => shown.push(text))
  const answer = stream()
  const done = store.sendMessage('Hi')
  for (const content of ['One', ' two']) {
    answer.send({ type: 'text', content })
    await vi.waitFor(() => expect(store.messages.at(-1).text).toContain(content))
    await nextTick()
  }
  expect(shown).toEqual(expect.arrayContaining(['One', 'One two']))
  answer.close()
  await done
})

it('sends what was looked up with the next question, and today in the time zone of the user', async () => {
  const first = stream()
  const done = store.sendMessage('Find lamps')
  for (const [query, count] of [['spot', 1], ['wash', 2]]) {
    first.send({ type: 'tool_call', tool: 'search_products', args: { query } })
    first.send({ type: 'tool_result', tool: 'search_products', result: { count } })
  }
  first.send({ type: 'text', content: 'Three' })
  first.close()
  await done

  vi.useFakeTimers({ now: new Date(2026, 11, 24, 0, 30), toFake: ['Date'] })
  const second = stream()
  second.close()
  await store.sendMessage('And?')
  expect(sent(1).today).toBe('2026-12-24')
  expect(sent(1).messages[1]).toEqual({
    role: 'assistant',
    content: 'Three',
    tool_calls: [
      { tool: 'search_products', args: { query: 'spot' }, result: { count: 1 } },
      { tool: 'search_products', args: { query: 'wash' }, result: { count: 2 } },
    ],
  })
})

it('keeps an error out of the conversation with the model', async () => {
  const first = stream()
  first.send({ type: 'error', content: 'No connection' })
  first.close()
  await store.sendMessage('Hi')
  expect(store.messages[1]).toMatchObject({ text: '', error: 'No connection' })
  stream().close()
  await store.sendMessage('Again')
  expect(JSON.stringify(sent(1).messages)).not.toContain('No connection')
})

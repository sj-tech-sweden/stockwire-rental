import { defineStore } from 'pinia'
import { ref, nextTick } from 'vue'
import { getApiBaseUrl } from '../utils/runtime-config'
import { useAuthStore } from './auth'

// The date where the user is, as YYYY-MM-DD: that is how Swedish writes it.
const localToday = () => new Date().toLocaleDateString('sv-SE')

export const useAssistantStore = defineStore('assistant', () => {
  const isOpen = ref(false)
  const messages = ref([])
  const isStreaming = ref(false)

  function toggle() {
    isOpen.value = !isOpen.value
  }

  function open() {
    isOpen.value = true
  }

  function close() {
    isOpen.value = false
  }

  // What the model gets to know of a tool: what it returned, or what the user chose for a change.
  const forModel = message => ({
    role: message.role,
    content: message.text,
    tool_calls: (message.toolCalls || [])
      .filter(call => call.result !== undefined || call.approved !== undefined)
      .map(({ tool, args, result, approved }) => ({ tool, args, result, approved })),
  })

  async function sendMessage(text) {
    if (!text.trim() || isStreaming.value) return

    // Going on with something else is a no to what was still asked.
    for (const call of messages.value.at(-1)?.toolCalls || []) {
      if (call.status === 'waiting') Object.assign(call, { status: 'declined', result: { error: 'The user did not allow it' } })
    }

    messages.value.push({
      id: Date.now(),
      role: 'user',
      text: text.trim(),
      timestamp: new Date(),
    })
    const conversation = messages.value.map(forModel)

    messages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      text: '',
      timestamp: new Date(),
      isStreaming: true,
      toolCalls: [],
      error: '',
    })
    // Not the object that was pushed: only changes through the list show on the screen.
    await getAnswer(messages.value.at(-1), conversation)
  }

  // The answer goes on when every change in it has a yes or a no.
  async function answerChanges(calls, approved) {
    const message = messages.value.at(-1)
    if (isStreaming.value) return
    for (const call of calls) {
      if (call.status === 'waiting') Object.assign(call, { approved, status: 'answered' })
    }
    if (message.toolCalls.some(call => call.status === 'waiting')) return

    const conversation = messages.value.map(forModel)
    for (const call of message.toolCalls) {
      if (call.status === 'answered') call.status = 'running'
    }
    message.isStreaming = true
    message.error = ''
    if (message.text) message.text += '\n\n'
    await getAnswer(message, conversation)
  }

  async function getAnswer(assistantMsg, conversation) {
    isStreaming.value = true

    await nextTick()
    scrollToBottom()

    try {
      const authStore = useAuthStore()
      const payload = { messages: conversation, today: localToday() }

      const response = await fetch(`${getApiBaseUrl()}/api/v1/assistant/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${authStore.token}`,
        },
        body: JSON.stringify(payload),
      })

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`)
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const data = line.slice(6).trim()
          if (data === '[DONE]') break

          try {
            const parsed = JSON.parse(data)
            if (parsed.type === 'text') {
              assistantMsg.text += parsed.content
              await nextTick()
              scrollToBottom()
            } else if (parsed.type === 'tool_call') {
              assistantMsg.toolCalls.push({
                tool: parsed.tool,
                args: parsed.args,
                status: 'running',
              })
            } else if (parsed.type === 'confirm') {
              assistantMsg.toolCalls.push({
                tool: parsed.tool,
                args: parsed.args,
                subject: parsed.subject,
                status: 'waiting',
              })
            } else if (parsed.type === 'tool_result') {
              const tc = assistantMsg.toolCalls.find(
                t => t.tool === parsed.tool && t.status === 'running'
              )
              if (tc) {
                tc.result = parsed.result
                tc.status = tc.approved === false ? 'declined' : 'done'
              }
            } else if (parsed.type === 'error') {
              assistantMsg.error = parsed.content
            }
          } catch {
            // Skip malformed JSON
          }
        }

        await nextTick()
        scrollToBottom()
      }
    } catch (err) {
      assistantMsg.error = err.message || 'Connection failed'
    } finally {
      for (const call of assistantMsg.toolCalls) {
        // The connection was lost before the answer came, so the change can be saved or not.
        if (call.status === 'running') Object.assign(call, { status: 'unknown', result: { error: 'Unknown. Check whether it was done.' } })
      }
      assistantMsg.isStreaming = false
      isStreaming.value = false
      await nextTick()
      scrollToBottom()
    }
  }

  function scrollToBottom() {
    nextTick(() => {
      const el = document.querySelector('.assistant-scroll-area')
      if (el) el.scrollTop = el.scrollHeight
    })
  }

  function clearChat() {
    messages.value = []
  }

  return {
    isOpen,
    messages,
    isStreaming,
    toggle,
    open,
    close,
    sendMessage,
    answerChanges,
    clearChat,
  }
})

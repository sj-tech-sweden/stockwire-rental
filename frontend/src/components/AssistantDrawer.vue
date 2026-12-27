<template>
  <div class="assistant-drawer">
    <div class="assistant-header row items-center q-pa-sm q-gutter-sm">
      <q-icon name="smart_toy" size="24px" color="primary" />
      <div class="col text-subtitle2">{{ t('assistant.title') }}</div>
      <EcStatusChip :label="isStreaming ? t('assistant.thinking') : t('assistant.online')" :tone="isStreaming ? 'warning' : 'success'" />
      <q-btn flat dense round icon="delete_sweep" size="sm" @click="clearChat" :aria-label="t('assistant.clearChat')" />
      <q-btn flat dense round icon="close" size="sm" @click="assistantStore.close()" :aria-label="t('app.actions.close')" />
    </div>

    <q-separator />

    <div ref="scrollAreaRef" class="assistant-scroll-area">
      <div v-if="!messages.length" class="assistant-empty">
        <q-icon name="smart_toy" size="48px" color="grey-5" class="q-mb-md" />
        <div class="text-subtitle2 text-grey-6 q-mb-xs">{{ t('assistant.welcome') }}</div>
        <div class="text-caption text-grey-5">{{ t('assistant.hint') }}</div>
      </div>

      <div v-for="msg in messages" :key="msg.id" class="assistant-message" :class="`assistant-message--${msg.role}`">
        <div class="row items-start no-wrap q-gutter-xs">
          <q-avatar :color="msg.role === 'user' ? 'primary' : 'info'" text-color="white" size="32px">
            <q-icon :name="msg.role === 'user' ? 'person' : 'smart_toy'" size="16px" />
          </q-avatar>
          <div class="col">
            <div class="text-caption text-grey-5 q-mb-xs">
              {{ msg.role === 'user' ? t('assistant.you') : t('assistant.assistant') }} · {{ formatTime(msg.timestamp) }}
            </div>
            <div v-if="msg.toolCalls?.length" class="q-mb-xs">
              <template v-for="(tc, idx) in msg.toolCalls" :key="idx">
                <div v-if="!isAsked(tc)" class="row items-center q-gutter-xs q-mb-xs">
                  <EcStatusChip icon="build" :label="toolLabel(tc)" :tone="toolTone(tc)" />
                </div>
              </template>
            </div>
            <div v-if="msg.text" class="assistant-text" v-html="formatText(msg.text)" />
            <template v-if="msg.toolCalls?.some(isAsked)">
              <template v-for="(tc, idx) in msg.toolCalls" :key="idx">
                <AssistantChange v-if="isAsked(tc)" :call="tc" class="q-mt-xs" @answer="approved => assistantStore.answerChanges([tc], approved)" />
              </template>
              <div v-if="msg.toolCalls.filter(tc => tc.status === 'waiting').length > 1" class="row justify-end">
                <q-btn flat dense no-caps color="primary" :label="t('assistant.allowAll')" @click="assistantStore.answerChanges(msg.toolCalls, true)" />
              </div>
            </template>
            <EcBanner v-if="msg.toolCalls?.some(tc => tc.approved && tc.status === 'unknown')" tone="warning" :text="t('assistant.maybeSaved')" class="q-mt-xs" />
            <EcBanner v-if="msg.error" tone="danger" :text="msg.error" class="q-mt-xs" />
            <q-spinner v-if="msg.isStreaming && !msg.text" size="16px" color="primary" class="q-mt-xs" />
          </div>
        </div>
      </div>
    </div>

    <q-separator />

    <div class="assistant-footer row items-center q-pa-sm q-gutter-xs">
      <q-input
        ref="inputRef"
        v-model="inputText"
        :placeholder="t('assistant.placeholder')"
        dense
        outlined
        class="col"
        @keyup.enter="send"
        :disable="isStreaming"
      />
      <q-btn
        color="primary"
        round
        icon="send" :aria-label="t('app.actions.send')"
        :disable="!inputText.trim() || isStreaming"
        :loading="isStreaming"
        @click="send"
      />
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import AssistantChange from './AssistantChange.vue'
import { changeTitle } from '../utils/assistant-changes'
import { displayLocale } from '../utils/display-locale'
import { useAssistantStore } from '../stores/assistantStore'

const { t } = useI18n()
const assistantStore = useAssistantStore()

const inputText = ref('')
const inputRef = ref(null)
const scrollAreaRef = ref(null)

const messages = computed(() => assistantStore.messages)
const isStreaming = computed(() => assistantStore.isStreaming)

function send() {
  if (!inputText.value.trim() || isStreaming.value) return
  assistantStore.sendMessage(inputText.value)
  inputText.value = ''
}

function clearChat() {
  assistantStore.clearChat()
}

function formatTime(date) {
  if (!date) return ''
  return new Date(date).toLocaleTimeString(displayLocale(), { hour: '2-digit', minute: '2-digit' })
}

function formatText(text) {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/\n/g, '<br>')
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/`(.*?)`/g, '<code>$1</code>')
}

const isAsked = call => ['waiting', 'answered'].includes(call.status)

function toolLabel(call) {
  const change = changeTitle(t, call)
  if (!change) return `${call.tool}(${formatToolArgs(call.args)})`
  const label = [change, call.subject?.join(', ')].filter(Boolean).join(': ')
  return call.status === 'declined' ? `${label} (${t('assistant.declined')})` : label
}

function toolTone(call) {
  if (call.status === 'done') return call.result?.error ? 'danger' : 'success'
  return call.status === 'declined' ? 'neutral' : 'warning'
}

function formatToolArgs(args) {
  if (!args || typeof args !== 'object') return ''
  return Object.entries(args).map(([k, v]) => `${k}=${v}`).join(', ')
}

watch(() => assistantStore.isOpen, (open) => {
  if (open) {
    setTimeout(() => inputRef.value?.focus(), 300)
  }
})
</script>

<style scoped>
.assistant-drawer {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--ec-surface);
}

.assistant-header {
  min-height: 48px;
  background: var(--ec-surface);
}

.assistant-scroll-area {
  flex: 1;
  overflow-y: auto;
  padding: 12px;
}

.assistant-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  text-align: center;
}

.assistant-message {
  margin-bottom: 12px;
}

.assistant-text {
  font-size: 14px;
  line-height: 1.5;
  word-break: break-word;
}

.assistant-text :deep(code) {
  background: var(--ec-tint-info);
  padding: 1px 4px;
  border-radius: 3px;
  font-size: 13px;
}

.assistant-footer {
  background: var(--ec-surface);
}
</style>

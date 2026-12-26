<template>
  <div>
    <div class="text-subtitle2 q-mb-sm">{{ t('maintenance.comments') }}</div>
    <div v-if="!comments.length" class="text-caption ec-text-muted q-mb-sm">{{ t('maintenance.noComments') }}</div>
    <div v-for="comment in comments" :key="comment.id" class="q-mb-xs">
      <div class="comment-bubble">{{ comment.comment }}</div>
    </div>
    <div class="row items-center no-wrap q-mt-sm">
      <q-input v-model="text" dense outlined type="textarea" autogrow :placeholder="t('maintenance.addComment')" class="col" />
      <q-btn dense flat icon="send" :aria-label="t('app.actions.send')" color="primary" :loading="saving" :disable="!text?.trim()" class="q-ml-xs" @click="emit('send')" />
    </div>
  </div>
</template>

<script setup>
// The comments on a defect with a field for a new one, for the table and for the card of a defect.
import { useI18n } from 'vue-i18n'

defineProps({
  comments: { type: Array, default: () => [] },
  saving: Boolean,
})
const emit = defineEmits(['send'])
const text = defineModel({ type: String, default: '' })
const { t } = useI18n()
</script>

<style scoped>
.comment-bubble {
  padding: 6px 10px;
  border-radius: var(--ec-radius-sm);
  background: rgba(128, 128, 128, 0.18);
  color: var(--ec-text-primary);
  font-size: var(--ec-size-sm);
  white-space: pre-wrap;
  word-break: break-word;
}
</style>

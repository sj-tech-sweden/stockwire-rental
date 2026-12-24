<template>
  <q-banner v-if="rows.length" class="bg-warning text-dark" dense data-test="held-changes">
    {{ t('settings.offlineQueue.heldText', { count: rows.length }) }}
    <template #action>
      <q-btn flat no-caps :label="t('settings.offlineQueue.reviewHeld')" data-test="review-held" @click="open = true" />
    </template>
    <q-dialog v-model="open">
      <q-card class="ec-card" style="width: 560px; max-width: 95vw">
        <q-card-section class="text-h6">{{ t('settings.offlineQueue.title') }}</q-card-section>
        <q-list separator>
          <q-item v-for="row in rows" :key="row.id">
            <q-item-section>
              <q-item-label style="overflow-wrap: anywhere">{{ row.method.toUpperCase() }} {{ row.url.replace('/api/v1', '') }}</q-item-label>
              <q-item-label caption style="overflow-wrap: anywhere">{{ new Date(row.createdAt).toLocaleString(displayLocale()) }} {{ summary(row) }}</q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-btn flat round dense color="negative" icon="delete" :aria-label="t('app.actions.delete')" @click="remove(row)" />
            </q-item-section>
          </q-item>
        </q-list>
        <q-card-actions align="right">
          <q-btn v-close-popup flat :label="t('app.actions.cancel')" />
          <q-btn color="primary" unelevated :label="t('settings.offlineQueue.sendHeld')" :loading="sending" data-test="send-held" @click="send" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-banner>
</template>

<script setup>
// Changes saved offline before a backup was restored. Everyone decides about their own.
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'

import { flushQueue } from '../boot/orbit-sync'
import { listQueuedMutations, releaseHeldMutations, removeQueuedMutation } from '../services/offline/orbitSync'

const { t } = useI18n()
const rows = ref([])
const open = ref(false)
const sending = ref(false)

async function load() {
  rows.value = (await listQueuedMutations()).filter(row => row.held)
}

// The names and numbers in the change, such as a scanned code, so that people recognise it.
function summary(row) {
  const values = Object.values(row.data || {}).filter(value => ['string', 'number'].includes(typeof value) && value !== '')
  return values.slice(0, 4).join(', ').slice(0, 120)
}

async function remove(row) {
  await removeQueuedMutation(row.id)
  await load()
}

async function send() {
  sending.value = true
  try {
    await releaseHeldMutations()
    await flushQueue()
  } finally {
    sending.value = false
    open.value = false
    await load()
  }
}

onMounted(() => load().catch(() => {}))
</script>

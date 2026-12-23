<template>
  <q-card v-if="visible" class="ec-card q-pa-md q-mb-md" data-test="first-start-card">
    <div class="row items-center q-col-gutter-sm">
      <div class="col-12 col-sm">
        <div class="ec-card-title">{{ t('firstStart.card.title') }}</div>
        <div class="text-body2">{{ t('firstStart.card.left', { count: store.stepsLeft, total: GUIDE_STEPS.length }) }}</div>
      </div>
      <div class="col-auto">
        <q-btn flat no-caps color="primary" :label="t('firstStart.card.hide')" @click="hide" />
      </div>
      <div class="col-auto">
        <q-btn unelevated no-caps color="primary" icon-right="arrow_forward" :label="t('app.actions.continue')" to="/first-start" />
      </div>
    </div>
  </q-card>
</template>

<script setup>
// Dashboard: reminds admins of the steps of the first start guide that are left.
import { computed, onMounted } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'

import { useAuthStore } from '../stores/auth'
import { useFirstStartStore } from '../stores/firstStart'
import { GUIDE_STEPS } from '../utils/first-start'

const $q = useQuasar()
const { t } = useI18n()
const authStore = useAuthStore()
const store = useFirstStartStore()

const visible = computed(() => authStore.isAdmin && store.loaded && !store.hidden && store.stepsLeft > 0)

async function hide() {
  try {
    await store.hide()
    $q.notify({ message: t('firstStart.card.hidden') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
  }
}

onMounted(() => {
  if (authStore.isAdmin) store.fetch().catch(() => {})
})
</script>

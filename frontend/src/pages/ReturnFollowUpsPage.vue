<template>
  <q-page class="q-pa-md ec-page">
    <div class="row items-center q-mb-md">
      <div class="col">
        <div class="text-h6">{{ t('app.nav.returnFollowUps') }}</div>
        <div class="text-caption text-grey-7">{{ t('returns.followUpsHint') }}</div>
      </div>
      <div class="col-auto">
        <q-btn flat round icon="refresh" :aria-label="t('returns.refresh')" :loading="loading" @click="load" />
      </div>
    </div>

    <q-banner v-if="returns.followUpsSource === 'snapshot'" dense rounded class="bg-grey-3 q-mb-md">
      {{ t('returns.offlineSnapshot') }}
    </q-banner>

    <q-card v-if="authStore.canManageSettings" class="ec-card q-pa-md q-mb-md">
      <div class="row items-center q-col-gutter-sm">
        <div class="col-12 col-sm">
          <div class="text-subtitle2">{{ t('returns.reminderTitle') }}</div>
          <div class="text-caption text-grey-7">{{ t('returns.reminderHint') }}</div>
        </div>
        <div class="col-auto">
          <CalcInput live integer
            v-model="followUpDays"
            dense
            outlined
            :min="0"
            :max="365"
            :suffix="t('inventory.unitDays')"
            :label="t('returns.reminderDays')"
            style="width: 160px"
            @commit="saveDays"
          />
        </div>
      </div>
    </q-card>

    <q-card class="ec-card">
      <q-list v-if="returns.followUps.length" separator>
        <q-item v-for="row in returns.followUps" :key="row.id">
          <q-item-section avatar>
            <q-icon :name="row.kind === 'missing' ? 'help' : 'schedule'" :color="row.kind === 'missing' ? 'negative' : 'warning'" />
          </q-item-section>
          <q-item-section>
            <q-item-label>
              <span v-if="row.quantity > 1 || !row.device_label">{{ row.quantity }} × </span>{{ row.product_name }}<span v-if="row.device_label"> · {{ row.device_label }}</span>
            </q-item-label>
            <q-item-label caption>
              {{ t(`returns.followUpKind.${row.kind}`) }} ·
              <router-link :to="`/jobs/${row.job_id}`">{{ row.job_code }}</router-link> ·
              {{ t('returns.daysOpen', { count: row.days_open }, row.days_open) }}
              <span v-if="row.notes"> · {{ row.notes }}</span>
              <span v-if="row.charge_amount && row.charge_status !== 'cancelled'"> · {{ t('returns.chargedAmount', { amount: formatMoney(row.charge_amount, row.charge_currency || 'SEK') }) }}</span>
            </q-item-label>
          </q-item-section>
          <q-item-section side>
            <div class="row q-gutter-xs no-wrap">
              <q-btn flat dense no-caps color="primary" icon="assignment_return" :label="t('returns.openCheckIn')" :to="`/check-in/${row.job_id}`" />
              <q-btn
                v-if="authStore.canEdit && row.kind === 'missing' && !row.device_id"
                flat dense no-caps color="positive" icon="search"
                :label="t('returns.markFound')"
                @click="askFound(row)"
              />
              <q-btn
                v-if="authStore.canEdit && row.kind === 'missing' && (!row.charge_transaction_id || row.charge_status === 'cancelled')"
                flat dense no-caps color="primary" icon="request_quote"
                :label="t('returns.chargeBack')"
                @click="askChargeBack(row)"
              />
              <q-btn v-if="authStore.canEdit" flat dense no-caps color="negative" icon="delete_sweep" :label="t('returns.writeOff')" @click="confirmWriteOff(row)" />
            </div>
          </q-item-section>
        </q-item>
      </q-list>
      <div v-else class="ec-empty-state q-pa-lg">
        <q-icon name="task_alt" size="32px" class="ec-empty-state__icon" />
        <div class="ec-empty-state__title">{{ t('returns.noFollowUps') }}</div>
      </div>
    </q-card>
  </q-page>
</template>

<script setup>
import CalcInput from '../components/CalcInput.vue'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useChargeBackPrompt } from '../composables/useChargeBackPrompt'
import { subscribeRealtime } from '../services/realtime/client'
import { useAuthStore } from '../stores/auth'
import { useReturnsStore } from '../stores/returns'
import { formatMoney } from '../utils/inventory-helpers'
import { translateScanError } from '../utils/scan-messages'

const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const returns = useReturnsStore()
const loading = ref(false)
const { askChargeBack } = useChargeBackPrompt()
const followUpDays = ref(7)

async function loadSettings() {
  try {
    followUpDays.value = (await returns.fetchSettings()).follow_up_days
  } catch {
    // Keep the default shown; saving still works.
  }
}

async function saveDays() {
  const days = Math.max(0, Math.min(365, Math.round(Number(followUpDays.value) || 0)))
  followUpDays.value = days
  try {
    const result = await returns.saveSettings({ follow_up_days: days })
    $q.notify({ type: result.queued ? 'info' : 'positive', message: result.queued ? t('warehouse.packing.savedOffline') : t('returns.reminderSaved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, error.message) })
  }
}

let unsubscribe = null
let timer = null

async function load() {
  loading.value = true
  try {
    await returns.fetchFollowUps()
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('returns.loadFailed')) })
  } finally {
    loading.value = false
  }
}

function askFound(row) {
  $q.dialog({
    title: t('returns.markFound'),
    message: t('returns.foundQuestion', { product: row.product_name }),
    prompt: {
      model: String(row.quantity),
      type: 'number',
      label: t('returns.quantity'),
      outlined: true,
      dense: true,
      isValid: value => Number(value) >= 1 && Number(value) <= row.quantity,
    },
    cancel: t('app.actions.cancel'),
    persistent: true,
  }).onOk(async (value) => {
    try {
      const result = await returns.markFound(row.id, Number(value))
      $q.notify({ type: result.queued ? 'info' : 'positive', message: result.queued ? t('warehouse.packing.savedOffline') : t('returns.foundBack') })
    } catch (error) {
      $q.notify({ type: 'negative', message: translateScanError(t, error, error.message) })
    }
  })
}

function confirmWriteOff(row) {
  $q.dialog({
    title: t('returns.writeOff'),
    message: row.kind === 'missing' ? t('returns.writeOffMissingConfirm') : t('returns.writeOffLaterConfirm'),
    cancel: t('app.actions.cancel'),
    ok: { label: t('returns.writeOff'), color: 'negative' },
    persistent: true,
  }).onOk(async () => {
    try {
      const result = await returns.writeOff(row.id)
      $q.notify({ type: result.queued ? 'info' : 'positive', message: result.queued ? t('warehouse.packing.savedOffline') : t('returns.writtenOff') })
    } catch (error) {
      $q.notify({ type: 'negative', message: translateScanError(t, error, error.message) })
    }
  })
}

onMounted(() => {
  void load()
  if (authStore.canManageSettings) void loadSettings()
  unsubscribe = subscribeRealtime((event) => {
    if (event.topic !== 'jobs.updated' && event.topic !== 'inventory.updated') return
    clearTimeout(timer)
    timer = setTimeout(() => { void load() }, 500)
  })
})

onBeforeUnmount(() => {
  if (unsubscribe) unsubscribe()
  clearTimeout(timer)
})
</script>

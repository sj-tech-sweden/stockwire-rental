<template>
  <q-card class="ec-card q-pa-md">
    <div class="row items-center q-mb-sm">
      <div class="text-subtitle1 col">{{ t('settings.calendarFeeds.title') }}</div>
      <q-btn color="primary" icon="add" :label="t('settings.calendarFeeds.newFeed')" unelevated @click="openCreate" />
    </div>
    <div class="text-caption ec-text-muted q-mb-md">{{ t('settings.calendarFeeds.description') }}</div>

    <DataTable
      name="calendar-feeds"
      :rows="calendarFeedsStore.feeds"
      :columns="columns"
      row-key="id"
      flat
      bordered
      :loading="loading"
      :pagination="{ rowsPerPage: 50 }"
      :rows-per-page-options="[25, 50, 100, 0]"
    >
      <template #body-cell-feed_type="props">
        <q-td :props="props">
          <EcStatusChip :label="props.value" :tone="props.value === 'jobs' ? 'info' : 'neutral'" />
        </q-td>
      </template>
      <template #body-cell-is_active="props">
        <q-td :props="props">
          <q-icon :name="props.value ? 'check_circle' : 'cancel'" :color="props.value ? 'positive' : 'negative'" />
        </q-td>
      </template>
      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn flat dense round icon="content_copy" :aria-label="t('app.actions.copy')" color="primary" class="q-mr-xs" @click="copyUrl(props.row)" />
          <q-btn flat dense round icon="open_in_new" :aria-label="t('app.actions.open')" color="secondary" class="q-mr-xs" @click="openFeed(props.row)" />
          <q-btn flat dense round icon="vpn_key" :aria-label="t('settings.calendarFeeds.regenerateToken')" color="warning" class="q-mr-xs" @click="confirmRegenerateToken(props.row)" />
          <q-btn flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" class="q-mr-xs" @click="openEdit(props.row)" />
          <q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="confirmDelete(props.row)" />
        </q-td>
      </template>
      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered>
            <q-card-section class="q-pb-sm">
              <div class="row items-center justify-between">
                <div class="text-subtitle2">{{ props.row.name }}</div>
                <EcStatusChip :label="props.row.feed_type" :tone="props.row.feed_type === 'jobs' ? 'info' : 'neutral'" />
              </div>
              <div class="text-caption ec-text-muted">{{ props.row.token }}</div>
            </q-card-section>
            <q-card-actions align="right">
              <q-btn flat dense icon="content_copy" :aria-label="t('app.actions.copy')" color="primary" @click="copyUrl(props.row)" />
              <q-btn flat dense icon="open_in_new" :aria-label="t('app.actions.open')" color="secondary" @click="openFeed(props.row)" />
              <q-btn flat dense icon="vpn_key" :aria-label="t('settings.calendarFeeds.regenerateToken')" color="warning" @click="confirmRegenerateToken(props.row)" />
              <q-btn flat dense icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="openEdit(props.row)" />
              <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="confirmDelete(props.row)" />
            </q-card-actions>
          </q-card>
        </div>
      </template>
    </DataTable>

    <EcDialog v-model="dialogOpen" persistent :title="editingFeed ? t('settings.calendarFeeds.editFeed') : t('settings.calendarFeeds.newFeed')" size="sm">
      <q-input v-model="form.name" :label="t('settings.calendarFeeds.feedName')" outlined dense class="q-mb-sm" :rules="[v => !!String(v || '').trim() || t('login.required')]" />
      <q-select
        v-model="form.feed_type"
        :options="feedTypeOptions"
        emit-value
        map-options
        outlined
        dense
        :label="t('settings.calendarFeeds.feedType')"
        :rules="[v => !!v || t('login.required')]"
      />
      <template #actions>
        <q-btn flat :label="t('app.actions.cancel')" @click="dialogOpen = false" />
        <q-btn color="primary" unelevated :label="t('app.actions.save')" :loading="saving" @click="saveFeed" />
      </template>
    </EcDialog>
  </q-card>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { copyToClipboard, useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { getApiBaseUrl } from '../utils/runtime-config'
import { useCalendarFeedsStore } from '../stores/calendarFeeds'
import { confirm } from '../utils/confirm'
import DataTable from './DataTable.vue'

const $q = useQuasar()
const { t } = useI18n()
const apiBaseUrl = getApiBaseUrl()

const calendarFeedsStore = useCalendarFeedsStore()
const loading = ref(false)
const saving = ref(false)
const dialogOpen = ref(false)
const editingFeed = ref(null)
const form = ref({ name: '', feed_type: 'jobs' })

const feedTypeOptions = [
  { label: 'Jobs', value: 'jobs' },
  { label: 'Crew', value: 'crew' },
]

const columns = [
  { name: 'name', label: t('settings.calendarFeeds.feedName'), field: 'name', sortable: true, align: 'left' },
  { name: 'feed_type', label: t('settings.calendarFeeds.feedType'), field: 'feed_type', sortable: true, align: 'left' },
  { name: 'is_active', label: t('settings.calendarFeeds.active'), field: 'is_active', sortable: true, align: 'center' },
  { name: 'token', label: t('settings.calendarFeeds.token'), field: 'token', sortable: false, align: 'left' },
  { name: 'actions', buttons: 5, label: '', field: 'actions', align: 'right' },
]

function feedUrl(feed) {
  return `${apiBaseUrl}/api/v1/calendar/${feed.token}/feed.ics`
}

function copyUrl(feed) {
  const url = feedUrl(feed)
  copyToClipboard(url).then(() => {
    $q.notify({ type: 'positive', message: t('settings.calendarFeeds.urlCopied') })
  }).catch(() => {
    $q.notify({ type: 'negative', message: t('settings.calendarFeeds.copyFailed') })
  })
}

function openFeed(feed) {
  window.open(feedUrl(feed), '_blank')
}

function openCreate() {
  editingFeed.value = null
  form.value = { name: '', feed_type: 'jobs' }
  dialogOpen.value = true
}

function openEdit(feed) {
  editingFeed.value = feed
  form.value = { name: feed.name, feed_type: feed.feed_type }
  dialogOpen.value = true
}

async function saveFeed() {
  if (!form.value.name || !form.value.feed_type) return
  saving.value = true
  try {
    if (editingFeed.value) {
      await calendarFeedsStore.updateFeed(editingFeed.value.id, form.value)
    } else {
      await calendarFeedsStore.createFeed(form.value)
    }
    dialogOpen.value = false
    await fetchFeeds()
    $q.notify({ type: 'positive', message: t('settings.calendarFeeds.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.calendarFeeds.saveFailed') })
  } finally {
    saving.value = false
  }
}

function confirmDelete(feed) {
  confirm($q, t, {
    title: t('settings.calendarFeeds.deleteFeed'),
    message: t('settings.calendarFeeds.deleteConfirm', { name: feed.name }),
    okLabel: t('app.actions.delete'),
    danger: true,
  }).onOk(async () => {
    try {
      await calendarFeedsStore.deleteFeed(feed.id)
      await fetchFeeds()
      $q.notify({ type: 'positive', message: t('settings.calendarFeeds.deleted') })
    } catch (error) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.calendarFeeds.deleteFailed') })
    }
  })
}

function confirmRegenerateToken(feed) {
  confirm($q, t, {
    title: t('settings.calendarFeeds.regenerateToken'),
    message: t('settings.calendarFeeds.regenerateConfirm'),
    okLabel: t('settings.calendarFeeds.regenerate'),
  }).onOk(async () => {
    try {
      await calendarFeedsStore.regenerateToken(feed.id)
      await fetchFeeds()
      $q.notify({ type: 'positive', message: t('settings.calendarFeeds.tokenRegenerated') })
    } catch (error) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.calendarFeeds.regenerateFailed') })
    }
  })
}

async function fetchFeeds() {
  loading.value = true
  try {
    await calendarFeedsStore.fetchFeeds()
  } catch {
    // store keeps cached/empty feeds on failure
  } finally {
    loading.value = false
  }
}

onMounted(fetchFeeds)
</script>

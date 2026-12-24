<template>
  <div v-if="records.length" class="job-linked-records" data-testid="job-linked-records">
    <div class="text-caption text-grey-7 q-mb-xs">{{ t('jobs.externalLinksTitle') }}</div>
    <q-list dense bordered separator class="rounded-borders">
      <q-item v-for="record in rows" :key="record.key" dense>
        <q-item-section avatar>
          <q-icon :name="record.origin === 'app' ? 'apps' : 'link'" size="sm" />
        </q-item-section>
        <q-item-section>
          <q-item-label>
            {{ record.systemLabel }}<span v-if="record.instanceLabel"> · {{ record.instanceLabel }}</span>
            <EcStatusChip v-if="record.origin === 'app'" :label="t('jobs.linkedRecords.fromApp')" class="q-ml-xs" />
          </q-item-label>
          <q-item-label caption class="ellipsis" :title="record.external_id">{{ record.external_id }}</q-item-label>
          <q-item-label v-if="record.lastSynced" caption>
            {{ t('jobs.linkedRecords.lastSynced', { time: record.lastSynced }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <div class="row no-wrap items-center">
            <q-btn
              v-if="record.url"
              flat
              dense
              round
              size="sm"
              icon="open_in_new"
              :href="record.url"
              target="_blank"
              rel="noopener noreferrer"
              :aria-label="t('jobs.linkedRecords.open')"
            >
              <q-tooltip>{{ t('jobs.linkedRecords.open') }}</q-tooltip>
            </q-btn>
            <q-btn
              flat
              dense
              round
              size="sm"
              icon="content_copy"
              :aria-label="t('jobs.linkedRecords.copyId')"
              @click="copyId(record.external_id)"
            >
              <q-tooltip>{{ t('jobs.linkedRecords.copyId') }}</q-tooltip>
            </q-btn>
          </div>
        </q-item-section>
      </q-item>
    </q-list>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { copyToClipboard, useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import { displayLocale } from '../utils/display-locale'

import { useJobsStore } from '../stores/jobs'
import { getTwentyRecordUrl } from '../utils/twenty-links'

const props = defineProps({
  // job.linked_records: { system, instance_id, external_id, last_synced_at, origin }
  records: { type: Array, default: () => [] },
  twentyBaseUrl: { type: String, default: '' },
  // Eventory instance id -> display name
  instanceLabels: { type: Object, default: () => ({}) },
})

const $q = useQuasar()
const { t, te } = useI18n()
const jobsStore = useJobsStore()

function systemLabel(system) {
  const key = `jobs.linkedRecords.systems.${system}`
  return te(key) ? t(key) : system
}

function instanceLabel(record) {
  if (!record.instance_id) return ''
  if (record.system === 'twenty' && record.instance_id === 'rental') return t('jobs.linkedRecords.instanceRental')
  return props.instanceLabels[record.instance_id] || record.instance_id
}

// Only the records that have a page to open get a link; the rest are shown for reference.
function urlFor(record) {
  if (record.system === 'twenty' && !record.instance_id) {
    // Without the configured base URL the link would fall back to the Twenty cloud host,
    // which is wrong for a self-hosted instance: show the id without a link instead.
    if (!props.twentyBaseUrl) return null
    return getTwentyRecordUrl('opportunities', record.external_id, props.twentyBaseUrl)
  }
  if (record.system === 'productionplanner' && !record.instance_id) {
    return jobsStore.getProductionPlannerUrl(record.external_id)
  }
  return null
}

function formatTime(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString(displayLocale())
}

const rows = computed(() =>
  props.records.map((record) => ({
    ...record,
    key: `${record.origin}:${record.system}:${record.instance_id}:${record.external_id}`,
    systemLabel: systemLabel(record.system),
    instanceLabel: instanceLabel(record),
    url: urlFor(record),
    lastSynced: formatTime(record.last_synced_at),
  })),
)

async function copyId(value) {
  try {
    await copyToClipboard(value)
    $q.notify({ type: 'positive', message: t('jobs.linkedRecords.idCopied'), timeout: 1500 })
  } catch {
    $q.notify({ type: 'negative', message: t('common.errorOccurred') })
  }
}
</script>

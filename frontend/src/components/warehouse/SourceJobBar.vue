<template>
  <div class="source-job-bar">
    <div v-if="source" class="source-job-bar__open" role="status">
      <q-icon name="sync_alt" size="32px" color="primary" />
      <div class="source-job-bar__text">
        <div class="text-caption">{{ t('jobMoves.comesFrom') }}</div>
        <div class="source-job-bar__name">{{ sourceName }}</div>
        <div class="text-caption">{{ t('jobMoves.sourceHint', { job: source.code }) }}</div>
      </div>
      <div class="source-job-bar__buttons">
        <q-btn
          v-if="sourceJob"
          flat no-caps color="primary"
          :icon="listOpen ? 'expand_less' : 'expand_more'"
          :label="t('jobMoves.whatIsLeft')"
          :aria-expanded="listOpen ? 'true' : 'false'"
          @click="listOpen = !listOpen"
        />
        <q-btn unelevated no-caps color="primary" icon="check" :label="t('warehouse.packing.done')" @click="emit('choose', null)" />
      </div>
    </div>
    <q-btn
      v-else
      outline
      no-caps
      color="primary"
      icon="sync_alt"
      :label="t('jobMoves.choose')"
      :disable="disable"
      @click="openDialog"
    />
    <EcBanner v-if="source && overlaps" tone="warning" class="q-mt-sm">{{ t('jobMoves.overlap', { job: source.code }) }}</EcBanner>
    <div v-if="source && sourceJob && listOpen" class="source-job-bar__list q-mt-sm">
      <ReturnCheckInPanel :job-id="sourceJob.id" :refresh-key="refreshKey" :move-to="job?.job_code || ''" :disable="disable" @move="code => emit('move', code)" />
    </div>

    <EcDialog v-model="dialogOpen" :title="t('jobMoves.choose')" size="sm">
      <p class="q-mt-none">{{ t('jobMoves.chooseHint') }}</p>
      <SearchSelect v-model="chosen" :options="options" :label="t('jobMoves.job')" :hint="options.length ? '' : t('jobMoves.noJobs')" />
      <template #actions>
        <q-btn v-close-popup flat :label="t('app.actions.cancel')" />
        <q-btn unelevated color="primary" :label="t('jobMoves.useJob')" :disable="!chosen" @click="confirmChoice" />
      </template>
    </EcDialog>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'

import ReturnCheckInPanel from './ReturnCheckInPanel.vue'
import SearchSelect from '../SearchSelect.vue'
import { useJobsStore } from '../../stores/jobs'
import { sourceJobs } from '../../utils/job-moves'
import { jobDateRange } from '../../utils/scan-jobs'

// Which job the gear comes straight from, with the buttons to choose one and to stop. See useSourceJob.
const props = defineProps({
  jobId: { type: Number, default: null },
  // The chosen job: { id, code }
  source: { type: Object, default: null },
  overlaps: { type: Boolean, default: false },
  refreshKey: { type: Number, default: 0 },
  disable: { type: Boolean, default: false },
})
// `move` asks the page to scan a code of something on the list.
const emit = defineEmits(['choose', 'move'])

const { t } = useI18n()
const jobsStore = useJobsStore()
const dialogOpen = ref(false)
const listOpen = ref(false)
const chosen = ref(null)

const job = computed(() => jobsStore.jobs.find(item => item.id === props.jobId) || null)
const sourceJob = computed(() => jobsStore.jobs.find(item => item.job_code === props.source?.code) || null)
const sourceName = computed(() => [props.source?.code, sourceJob.value?.description].filter(Boolean).join(' · '))
const options = computed(() => sourceJobs(jobsStore.jobs, jobsStore.requirements, job.value).map(({ job: item, units }) => ({
  label: [item.job_code, item.description].filter(Boolean).join(' · '),
  caption: [jobDateRange(item), t('returns.outstandingCount', { count: units })].filter(Boolean).join(' · '),
  value: item.id,
})))

// Packing mode doesn't need the jobs for anything else, so they may not be here yet.
if (!jobsStore.jobs.length) void jobsStore.fetchAll().catch(() => {})
watch(() => props.source?.code, () => { listOpen.value = false })

function openDialog() {
  chosen.value = null
  dialogOpen.value = true
}

function confirmChoice() {
  emit('choose', jobsStore.jobs.find(item => item.id === chosen.value) || null)
  dialogOpen.value = false
}
</script>

<style scoped>
.source-job-bar__open {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 14px;
  border: 2px solid var(--q-primary);
  border-radius: 10px;
}
.source-job-bar__text {
  flex: 1 1 200px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.source-job-bar__name {
  font-size: 1.3rem;
  font-weight: 700;
}
.source-job-bar__buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.source-job-bar__list {
  max-height: 50vh;
  overflow-y: auto;
}
</style>

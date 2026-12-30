<template>
  <div v-if="rows.length" class="q-mt-sm" data-test="job-owners-out">
    <div class="text-caption text-grey-7 q-mb-xs">{{ t('jobs.ownersOut') }}</div>
    <div class="row q-gutter-xs">
      <EcStatusChip v-for="row in rows" :key="row.owner_crew_id ?? 'none'" :label="label(row)" :tone="row.still_out ? 'info' : 'neutral'" />
    </div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useInventoryStore } from '../stores/inventory'
import { subscribeRealtime } from '../services/realtime/client'

// Whose gear was scanned out to the job, and how much of it came back.
const props = defineProps({
  jobId: { type: Number, required: true },
})

const { t } = useI18n()
const store = useInventoryStore()
const rows = ref([])
let unsubscribe = null

const label = row => t('jobs.ownerOut', {
  owner: row.owner_name || t('inventory.noOwner'), out: row.went_out, back: row.came_back,
})

async function load() {
  const jobId = props.jobId
  try {
    const loaded = await store.fetchJobOwners(jobId)
    if (jobId === props.jobId) rows.value = loaded
  } catch {
    // Kept as it was; the next event or visit loads it again.
  }
}

watch(() => props.jobId, () => {
  rows.value = []
  void load()
})

onMounted(() => {
  void load()
  unsubscribe = subscribeRealtime(event => {
    const payload = event.payload || {}
    if (event.topic === 'jobs.updated' && Number(payload.id) === props.jobId) void load()
    else if (event.topic === 'inventory.scan' && Number(payload.job_id) === props.jobId) void load()
  })
})

onBeforeUnmount(() => unsubscribe?.())
</script>

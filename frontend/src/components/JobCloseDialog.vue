<template>
  <EcDialog
    :model-value="modelValue"
    persistent
    @update:model-value="value => emit('update:modelValue', value)"
    :title="t('returns.closeTitle', { status: statusLabel })"
  >
    <template v-if="outstandingCount || !prepackedLines.length">
    <div class="q-mb-sm">{{ t('returns.closeIntro', { count: outstandingCount }) }}</div>
    <q-inner-loading :showing="loading" />
    <q-list dense bordered separator class="rounded-borders return-close__list">
      <q-item v-for="line in outstandingDevices" :key="`d${line.device_id}`">
        <q-item-section>{{ line.product_name }} · {{ line.label }}</q-item-section>
        <q-item-section v-if="line.expected_later" side>
          <EcStatusChip :label="t('returns.expectedLater')" tone="info" />
        </q-item-section>
      </q-item>
      <q-item v-for="line in outstandingProducts" :key="`p${line.product_id}`">
        <q-item-section>{{ line.outstanding_quantity }} × {{ line.product_name }}</q-item-section>
        <q-item-section v-if="line.expected_later" side>
          <EcStatusChip :label="t('returns.expectedLater')" tone="info" />
        </q-item-section>
      </q-item>
    </q-list>
    <div class="text-caption text-grey-7 q-mt-sm">{{ t('returns.closeConsumablesHint') }}</div>
    </template>
    <template v-if="prepackedLines.length">
      <div class="q-mb-sm" :class="{ 'q-mt-md': outstandingCount }">{{ t('warehouse.prepack.closeIntro', { count: prepackedUnits }, prepackedUnits) }}</div>
      <q-list dense bordered separator class="rounded-borders return-close__list">
        <q-item v-for="group in prepackedGroups" :key="group.key">
          <q-item-section>
            <q-item-label>{{ group.label }}</q-item-label>
            <q-item-label caption>{{ summarizeLines(group.lines) || t('warehouse.packing.caseEmpty') }}</q-item-label>
          </q-item-section>
        </q-item>
      </q-list>
      <div class="text-caption text-grey-7 q-mt-sm">{{ t('warehouse.prepack.closeHint') }}</div>
    </template>
    <template v-if="!outstandingCount && prepackedLines.length" #actions>
      <q-btn flat no-caps :label="t('returns.closeKeepOpen')" @click="emit('update:modelValue', false)" />
      <q-btn unelevated no-caps :color="status === 'cancelled' ? 'negative' : 'primary'" :label="t('returns.closeTitle', { status: statusLabel })" :disable="loading" @click="confirmClose" />
    </template>
    <template v-else #actions>
      <q-btn class="full-width" unelevated color="primary" no-caps icon="schedule" :label="t('returns.closeReturnLater')" :loading="saving === 'return_later'" :disable="!!saving" @click="choose('return_later')" />
      <q-btn class="full-width" outline color="negative" no-caps icon="help_outline" :label="t('returns.closeMarkMissing')" :loading="saving === 'mark_missing'" :disable="!!saving" @click="choose('mark_missing')" />
      <q-btn class="full-width" flat no-caps :label="t('returns.closeKeepOpen')" :disable="!!saving" @click="emit('update:modelValue', false)" />
    </template>
  </EcDialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { usePrepackingStore } from '../stores/prepacking'
import { useReturnsStore } from '../stores/returns'
import { caseLabel, caseTree, countUnits, summarizeLines } from '../utils/job-cases'
import { prepackedTree } from '../utils/prepacking'
import { translateScanError } from '../utils/scan-messages'

// Completing or cancelling a job with gear still out: show what is out and
// make the person choose: keep the job open, mark it missing, or expect it later.
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: Number, required: true },
  status: { type: String, default: 'completed' },
  statusLabel: { type: String, default: '' },
})
// `closed`: gear was out, and the server closed the job. `confirmed`: nothing was out, so the page saves
// the status as usual.
const emit = defineEmits(['update:modelValue', 'closed', 'confirmed'])

const { t } = useI18n()
const $q = useQuasar()
const returns = useReturnsStore()
const prepacking = usePrepackingStore()
const loading = ref(false)
const saving = ref('')

const view = computed(() => returns.checkIns[props.jobId] || null)
const outstandingDevices = computed(() => (view.value?.groups || [])
  .flatMap(group => group.lines)
  .filter(line => line.state === 'out'))
const outstandingProducts = computed(() => (view.value?.product_lines || []).filter(line => line.outstanding_quantity > 0))
const outstandingCount = computed(() => outstandingDevices.value.length
  + outstandingProducts.value.reduce((sum, line) => sum + line.outstanding_quantity, 0))

const prepackedLines = computed(() => prepacking.prepacked[props.jobId]?.lines || [])
const prepackedUnits = computed(() => countUnits(prepackedLines.value))
const prepackedGroups = computed(() => {
  const tree = prepackedTree(prepacking.prepacked[props.jobId])
  const groups = caseTree(tree).map(item => ({ key: item.id, label: caseLabel(item), lines: item.lines }))
  const loose = tree.loose.filter(line => !line.is_case)
  return loose.length ? [...groups, { key: 'loose', label: t('returns.looseItems'), lines: loose }] : groups
})

function confirmClose() {
  emit('confirmed')
  emit('update:modelValue', false)
}

watch(() => props.modelValue, async (open) => {
  if (!open) return
  loading.value = true
  try {
    await Promise.all([returns.fetchCheckIn(props.jobId), prepacking.refresh('prepacked', props.jobId)])
  } catch {
    // The list is a help; the choice still works without it.
  } finally {
    loading.value = false
  }
})

async function choose(outstanding) {
  saving.value = outstanding
  try {
    const result = await returns.closeJob(props.jobId, { status: props.status, outstanding })
    if (result.queued) $q.notify({ type: 'info', message: t('warehouse.packing.savedOffline') })
    emit('closed', { job: result.job, queued: result.queued, outstanding })
    emit('update:modelValue', false)
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, error.message) })
  } finally {
    saving.value = ''
  }
}
</script>

<style scoped>
.return-close__list {
  max-height: 40vh;
  overflow-y: auto;
}
</style>

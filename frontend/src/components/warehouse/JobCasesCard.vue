<template>
  <q-card v-if="rows.length" class="ec-card">
    <q-card-section>
      <div class="text-h6">{{ t('warehouse.packing.jobCasesTitle') }}</div>
      <div class="text-caption text-grey-7">{{ t('warehouse.packing.jobCasesHint') }}</div>
    </q-card-section>
    <q-card-section class="q-pt-none">
      <q-list bordered separator class="rounded-borders">
        <q-expansion-item
          v-for="row in rows"
          :key="row.key"
          :style="{ paddingLeft: `${Math.min(row.depth, 4) * 20}px` }"
          expand-separator
        >
          <template #header>
            <q-item-section avatar>
              <q-icon :name="row.icon" :color="row.isOpen ? 'primary' : undefined" />
            </q-item-section>
            <q-item-section>
              <q-item-label class="text-weight-medium">{{ row.label }}</q-item-label>
              <q-item-label caption>{{ summarizeLines(row.lines) || t('warehouse.packing.caseEmpty') }}</q-item-label>
            </q-item-section>
            <q-item-section side>
              <div class="row items-center q-gutter-xs">
                <EcStatusChip v-if="row.isOpen" :label="t('warehouse.packing.caseIsOpen')" tone="info" />
                <EcStatusChip v-if="stateLabel(row)" :label="stateLabel(row)" :tone="stateTone(row.state)" />
                <EcStatusChip :label="String(countUnits(row.lines))" />
              </div>
            </q-item-section>
          </template>
          <q-list dense separator>
            <q-item v-for="(line, index) in row.lines" :key="line.device_id || `${line.product_id}-${index}`">
              <q-item-section avatar>
                <q-icon :name="line.is_case ? 'inventory_2' : 'subdirectory_arrow_right'" size="xs" />
              </q-item-section>
              <q-item-section>
                <q-item-label><span v-if="line.quantity > 1">{{ line.quantity }} × </span>{{ caseLabel(line) }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <div class="row items-center no-wrap q-gutter-xs">
                  <EcStatusChip v-if="stateLabel(line)" :label="stateLabel(line)" :tone="stateTone(line.state)" />
                  <q-btn
                    v-if="canMove(line) && targets(line, row).length"
                    flat dense round
                    icon="drive_file_move"
                    :aria-label="t('warehouse.packing.moveLine', { item: caseLabel(line) })"
                  >
                    <q-tooltip>{{ t('warehouse.packing.moveToCase') }}</q-tooltip>
                    <q-menu>
                      <q-list dense style="min-width: 220px">
                        <q-item-label header>{{ t('warehouse.packing.moveToCase') }}</q-item-label>
                        <q-item v-for="target in targets(line, row)" :key="target.id ?? 'loose'" v-close-popup clickable @click="move(line, row, target)">
                          <q-item-section>{{ target.label }}</q-item-section>
                        </q-item>
                      </q-list>
                    </q-menu>
                  </q-btn>
                </div>
              </q-item-section>
            </q-item>
          </q-list>
        </q-expansion-item>
      </q-list>
    </q-card-section>
  </q-card>
</template>

<script setup>
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useAuthStore } from '../../stores/auth'
import { usePackingStore } from '../../stores/packing'
import { ask } from '../../utils/ask'
import { caseLabel, caseTree, countUnits, isInside, summarizeLines } from '../../utils/job-cases'
import { translateScanError } from '../../utils/scan-messages'

// What is in which case on a job. Nothing is shown for a job without cases.
const props = defineProps({
  jobId: { type: Number, required: true },
})

const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const packing = usePackingStore()

const view = computed(() => packing.jobCases[props.jobId] || null)
const openCode = computed(() => packing.openCases[props.jobId]?.at(-1)?.code)
const rows = computed(() => {
  const cases = caseTree(view.value).map(item => ({
    ...item,
    key: item.case_device_id,
    label: caseLabel(item),
    icon: 'inventory_2',
    isOpen: item.asset_tag === openCode.value,
  }))
  if (!cases.length) return []
  const loose = (view.value.loose || []).filter(line => !line.is_case)
  if (loose.length) {
    cases.push({ key: 'loose', case_device_id: null, label: t('returns.looseItems'), icon: 'category', depth: 0, lines: loose })
  }
  return cases
})

let release = null
watch(() => props.jobId, jobId => {
  release?.()
  release = packing.followJobCases(jobId)
}, { immediate: true })
onBeforeUnmount(() => release?.())

// "Still out" is what everything is, so only the other states are worth a word.
function stateLabel({ state, moved_to_job_code: next }) {
  if (state === 'returned' && next) return t('jobMoves.wentOnTo', { job: next })
  if (state === 'returned' || state === 'missing') return t(`returns.state.${state}`)
  if (state === 'not_out') return t('warehouse.packing.caseNotOut')
  if (state === 'queued') return t('warehouse.packing.waitingToSync')
  return ''
}

function stateTone(state) {
  return { returned: 'success', missing: 'danger', not_out: 'warning', queued: 'info' }[state]
}

function canMove(line) {
  return authStore.canScan && line.state === 'out'
}

function targets(line, row) {
  const cases = caseTree(view.value)
    .filter(item => item.state === 'out' && item.case_device_id !== row.case_device_id)
    .filter(item => !line.is_case || !isInside(view.value, item.case_device_id, line.device_id))
    .map(item => ({ id: item.case_device_id, label: caseLabel(item) }))
  return row.case_device_id === null ? cases : [{ id: null, label: t('returns.looseItems') }, ...cases]
}

function move(line, row, target) {
  if (line.device_id) return send({ device_id: line.device_id, to_case_id: target.id })
  const payload = { product_id: line.product_id, from_case_id: row.case_device_id, to_case_id: target.id }
  if (line.quantity === 1) return send({ ...payload, quantity: 1 })
  ask($q, t, {
    title: line.product_name,
    message: t('warehouse.packing.moveUnitsQuestion', { case: target.label }),
    label: t('bulkStock.quantity'),
    okLabel: t('bulkStock.move'),
    type: 'number',
    initial: line.quantity,
    field: { min: 1, max: line.quantity, integer: true },
  }).onOk(quantity => send({ ...payload, quantity: Number(quantity) }))
}

async function send(payload) {
  try {
    const { queued } = await packing.moveBetweenCases(props.jobId, payload)
    if (queued) $q.notify({ type: 'info', message: t('warehouse.packing.savedOffline'), position: 'top' })
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('common.saveFailed')), position: 'top' })
  }
}
</script>

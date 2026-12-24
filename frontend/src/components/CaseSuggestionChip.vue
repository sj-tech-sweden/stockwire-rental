<template>
  <EcStatusChip v-if="suggestion" tone="info" class="q-ml-xs cursor-help">
    <q-icon name="inventory_2" size="13px" class="q-mr-xs" />
    {{ label }}
    <q-tooltip max-width="360px">
      <div class="text-weight-bold">
        {{ suggestion.case_product_name }}
        <span v-if="suggestion.case_asset_tag"> · {{ suggestion.case_asset_tag }}</span>
      </div>
      <div v-for="(line, index) in localizedReasons" :key="index">{{ line }}</div>
      <div v-if="excess" class="q-mt-xs">{{ t('cases.reasonExcess', { count: excess }) }}</div>
    </q-tooltip>
  </EcStatusChip>
</template>

<script setup>
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useCaseSuggestionsStore } from '../stores/caseSuggestions'
import { useJobsStore } from '../stores/jobs'
import { bestSuggestionForProduct, totalCovered, totalExcess, totalNeeded } from '../utils/case-suggestions'

const props = defineProps({
  jobId: { type: Number, default: null },
  productId: { type: Number, default: null },
})

const { t } = useI18n()
const store = useCaseSuggestionsStore()
const jobsStore = useJobsStore()
const suggestions = computed(() => store.suggestionsByJob[props.jobId]?.suggestions || [])
const suggestion = computed(() => bestSuggestionForProduct(suggestions.value, props.productId))
const excess = computed(() => totalExcess(suggestion.value))

// The `covered/needed` badge is derived from the server-computed suggestion
// snapshot, which can lag behind a requirement quantity edit. Read the live
// required quantity and refetch whenever it drifts from what the snapshot
// reflects so the denominator never goes stale.
const liveQuantity = computed(() => {
  if (!props.jobId || props.productId == null) return null
  const req = jobsStore.requirements.find(
    (r) => r.job_id === props.jobId && r.product_id === props.productId,
  )
  return req ? Number(req.quantity_required) : null
})

const coverageForProduct = computed(
  () => (suggestion.value?.coverage || []).find((c) => c.product_id === props.productId) || null,
)

watch(liveQuantity, (next) => {
  if (next == null) return
  const snapshotNeeded = coverageForProduct.value ? Number(coverageForProduct.value.needed) : null
  if (snapshotNeeded == null || snapshotNeeded === next) return
  void store.fetchSuggestions(props.jobId)
}, { immediate: true })
const label = computed(() => {
  if (!suggestion.value) return ''
  const name = suggestion.value.case_asset_tag || suggestion.value.case_product_name
  return `${name} · ${totalCovered(suggestion.value)}/${totalNeeded(suggestion.value)}`
})

const localizedReasons = computed(() => {
  const item = suggestion.value
  if (!item) return []
  if (item.reason_code === 'explicit_rule') return [item.reason]
  return (item.coverage || []).map((coverage) => t('cases.reasonGrouping', {
    covered: coverage.covered,
    needed: coverage.needed,
    product: coverage.product_name,
    caseUnits: coverage.case_units,
    caseName: item.case_product_name,
  }))
})
</script>

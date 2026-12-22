<template>
  <q-dialog :model-value="modelValue" @update:model-value="$emit('update:modelValue', $event)">
    <q-card style="min-width: 420px; max-width: 90vw">
      <q-card-section class="row items-center">
        <div class="text-h6">{{ t('cases.reclaimableTitle') }}</div>
        <q-space />
        <q-btn flat round dense icon="close" :aria-label="t('app.actions.close')" v-close-popup />
      </q-card-section>
      <q-separator />
      <q-card-section>
        <div class="text-caption text-grey q-mb-md">{{ t('cases.reclaimableHelp') }}</div>
        <div v-if="!rows.length" class="text-grey">{{ t('cases.noReclaimable') }}</div>
        <q-list v-else separator>
          <q-item v-for="row in rows" :key="row.product_id">
            <q-item-section>
              <q-item-label>{{ row.product_name }}</q-item-label>
              <q-item-label caption>
                {{ t('cases.overBy') }}: {{ row.excess_units }} ·
                {{ t('cases.carried') }}: {{ row.carried_units }}
              </q-item-label>
              <div v-for="job in row.overlapping_jobs" :key="job.job_id" class="text-caption q-mt-xs">
                {{ job.job_code }} — {{ t('cases.shortfall') }}: {{ job.shortfall }},
                {{ t('cases.reclaimable') }}: {{ job.reclaimable_units }}
              </div>
            </q-item-section>
          </q-item>
        </q-list>
      </q-card-section>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useCaseSuggestionsStore } from '../stores/caseSuggestions'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  jobId: { type: Number, default: null },
})
defineEmits(['update:modelValue'])

const { t } = useI18n()
const store = useCaseSuggestionsStore()
const rows = computed(() => store.excessByJob[props.jobId] || [])
</script>

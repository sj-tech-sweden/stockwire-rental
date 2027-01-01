<template>
  <div class="open-case-bar">
    <div v-if="current" class="open-case-bar__open" role="status">
      <q-icon name="inventory_2" size="32px" color="primary" />
      <div class="open-case-bar__text">
        <div class="text-caption">{{ t('warehouse.packing.packingInCase') }}</div>
        <div class="open-case-bar__name">{{ name(current) }}</div>
        <div v-if="stack.length > 1" class="text-caption">{{ t('warehouse.packing.caseInside', { case: name(stack.at(-2)) }) }}</div>
        <div v-if="contents.length" class="text-caption">{{ summarizeLines(contents) }}</div>
        <div v-else class="text-caption">{{ t('warehouse.packing.caseOpenHint') }}</div>
      </div>
      <div class="open-case-bar__buttons">
        <q-btn flat no-caps color="primary" icon="add_box" :label="t('warehouse.packing.openCaseInside')" :loading="opening" :disable="disable" @click="captureOpen = true" />
        <q-btn unelevated no-caps color="primary" icon="check" :label="t('warehouse.packing.closeCase')" @click="emit('close')" />
      </div>
    </div>
    <q-btn
      v-else
      outline
      no-caps
      color="primary"
      icon="inventory_2"
      :label="t('warehouse.packing.openCase')"
      :loading="opening"
      :disable="disable"
      @click="captureOpen = true"
    />
    <EcBanner v-if="offered" tone="info" class="q-mt-sm">
      {{ t('warehouse.packing.casePackedOffer', { case: caseLabel(offered) }) }}
      <template #action>
        <q-btn flat dense no-caps color="primary" :label="t('warehouse.packing.packInThisCase')" :loading="opening" :disable="disable" @click="emit('open', offered.asset_tag)" />
      </template>
    </EcBanner>
    <FieldScanDialog v-model="captureOpen" :field-label="t('warehouse.packing.caseCode')" @captured="code => emit('open', code)" />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'

import FieldScanDialog from '../FieldScanDialog.vue'
import { usePackingStore } from '../../stores/packing'
import { usePrepackingStore } from '../../stores/prepacking'
import { caseLabel, summarizeLines } from '../../utils/job-cases'
import { prepackedTree } from '../../utils/prepacking'

// Which case is being packed, with the buttons to open and close one. See useOpenCase.
const props = defineProps({
  jobId: { type: Number, default: null },
  // The mode of the packing session.
  mode: { type: String, default: 'pack' },
  // The open cases, each inside the one before it: [{ code, name }]
  stack: { type: Array, default: () => [] },
  // The case that was just packed: { asset_tag, product_name }
  offered: { type: Object, default: null },
  opening: { type: Boolean, default: false },
  disable: { type: Boolean, default: false },
})
const emit = defineEmits(['open', 'close'])

const { t } = useI18n()
const packing = usePackingStore()
const prepacking = usePrepackingStore()
const captureOpen = ref(false)
const current = computed(() => props.stack.at(-1) || null)
// While prepacking, the case is not out yet, so what is in it is in another view.
const cases = computed(() => (
  props.mode === 'prepack' ? prepackedTree(prepacking.prepacked[props.jobId]).cases : packing.jobCases[props.jobId]?.cases || []
))
const contents = computed(() => cases.value.find(item => item.asset_tag === current.value?.code)?.lines || [])

function name(item) {
  return caseLabel({ product_name: item.name, asset_tag: item.code })
}
</script>

<style scoped>
.open-case-bar__open {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 14px;
  border: 2px solid var(--q-primary);
  border-radius: 10px;
}
.open-case-bar__text {
  flex: 1 1 200px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.open-case-bar__name {
  font-size: 1.3rem;
  font-weight: 700;
}
.open-case-bar__buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>

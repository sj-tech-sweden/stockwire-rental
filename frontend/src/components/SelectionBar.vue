<template>
  <div v-if="selected.length || offer" class="row items-center q-gutter-sm q-mb-sm" data-test="selection-bar">
    <template v-if="selected.length">
      <EcStatusChip :label="t('inventory.selectedCount', { count: selected.length })" tone="info" />
      <span v-if="hidden" class="text-caption ec-text-muted" data-test="selection-hidden">{{ t('inventory.selectedHidden', { count: hidden }) }}</span>
    </template>
    <q-btn
      v-if="offer" flat color="primary" icon="done_all" :disable="loading" data-test="select-matching"
      :label="t(filtered ? 'inventory.selectAllMatching' : 'inventory.selectAllRows', { count: rows.length })" @click="selectAll"
    />
    <template v-if="selected.length">
      <slot />
      <q-btn flat :label="t('scan.clear')" @click="selected = []" />
    </template>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

// What is selected in a list, with the buttons for it in the slot, and a button that selects every
// row the search and filters leave, on all pages. What was selected before stays selected, so
// several searches can be added together.
const props = defineProps({
  rows: { type: Array, required: true }, // every row that matches, not only the page that shows
  filtered: Boolean, // a search or a filter is in use
  loading: Boolean, // the rows are not all there yet
})
const selected = defineModel('selected', { type: Array, required: true })
const { t } = useI18n()

const selectedIds = computed(() => new Set(selected.value.map(row => row.id)))
const missing = computed(() => props.rows.filter(row => !selectedIds.value.has(row.id)))
const offer = computed(() => (props.filtered || selected.value.length > 0) && missing.value.length > 0)
// Selected, but left out by the search or filters.
const hidden = computed(() => selected.value.length - (props.rows.length - missing.value.length))

function selectAll() {
  selected.value = [...selected.value, ...missing.value]
}
</script>

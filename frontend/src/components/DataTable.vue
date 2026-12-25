<template>
  <EcTable :columns="sized" :storage-key="storageKey" :labels="labels" :cards="cards">
    <template v-for="(_, slot) in $slots" :key="slot" #[slot]="scope">
      <slot :name="slot" v-bind="scope || {}" />
    </template>
  </EcTable>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcTable from '@sj-tech-sweden/ui/vue/EcTable.vue'
import { useAuthStore } from '../stores/auth'
import { withSizes } from '../utils/table-columns'

// The table of the app for a list: the shared table from @sj-tech-sweden/ui with the texts of this app. Users choose
// which columns show and how wide they are, and the browser keeps that for each user and each `name`. All q-table props
// and slots pass through. A small table inside a form or a dialog can stay a q-table.
const props = defineProps({
  columns: { type: Array, required: true },
  // Different for each table
  name: { type: String, required: true },
  // Rows become cards on a screen that is narrower than this, in pixels. 0 is never. A table with its own `item`
  // slot or `grid` keeps its own cards.
  cards: { type: Number, default: 600 },
})
const { t } = useI18n()
const authStore = useAuthStore()

const sized = computed(() => withSizes(props.columns))
const storageKey = computed(() => `stockwire.table.${authStore.me?.id ?? 0}.${props.name}`)
const labels = computed(() => ({
  columns: t('common.columns'),
  hint: t('common.columnsHint'),
  reset: t('common.columnsReset'),
  resize: column => t('common.resizeColumn', { column }),
  actions: t('users.actions'),
  sort: t('inventory.sort'),
}))
</script>

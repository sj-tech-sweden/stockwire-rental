<template>
  <q-select
    v-if="levels.length" :model-value="level?.key ?? ''" :options="options" :label="t('inventory.floors.floor')"
    outlined dense emit-value map-options data-test="floor-select" @update:model-value="key => emit('show', key || null)"
  />
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { levelName } from '../utils/building-floors'

// Chooses the floor a map shows, the top one first. Nothing to choose, nothing shown.
const props = defineProps({
  levels: { type: Array, required: true }, // from levelsOf()
  level: { type: Object, default: null },
  all: Boolean, // all floors at once is a choice too
})
const emit = defineEmits(['show'])
const { t } = useI18n()
const options = computed(() => [
  ...(props.all ? [{ value: '', label: t('inventory.floors.all') }] : []),
  ...[...props.levels].reverse().map(level => ({ value: level.key, label: levelName(level, t) })),
])
</script>

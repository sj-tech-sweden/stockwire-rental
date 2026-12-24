<template>
  <q-item class="category-model q-px-none">
    <q-item-section :style="{ paddingLeft: `${Math.min(depth, 4) * 16}px` }">
      <q-item-label>{{ name }}</q-item-label>
      <q-item-label v-if="own?.source === 'file'" caption>{{ own.file_name }}</q-item-label>
    </q-item-section>
    <q-item-section class="category-model__choice">
      <ModelSelect
        :model-value="choice" :options="options" :aria-label="`${t('inventory.models.title')}: ${path}`"
        :disable="!canEdit || busy" :loading="busy" data-test="category-model-select" @update:model-value="choose"
      />
    </q-item-section>
  </q-item>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import ModelSelect from '../ModelSelect.vue'
import { useModelChoice } from '../../composables/useModelChoice'

const props = defineProps({
  scope: { type: String, default: 'category' },
  refId: { type: Number, required: true },
  name: { type: String, required: true },
  path: { type: String, required: true }, // the name with the categories above it
  depth: { type: Number, default: 0 },
})
const { t } = useI18n()
const { canEdit, busy, own, choice, options, choose } = useModelChoice(props)
</script>

<style scoped>
.category-model__choice { flex: 0 0 320px; }
@media (max-width: 599px) {
  .category-model { flex-direction: column; gap: 4px; }
  .category-model__choice { flex: none; margin-left: 0; padding-left: 0; }
}
</style>

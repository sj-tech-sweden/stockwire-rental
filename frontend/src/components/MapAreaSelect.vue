<template>
  <q-select
    v-if="areas.length > 1" :model-value="area?.roots[0]?.id ?? null" :options="options" :label="t('venues.address')"
    outlined dense emit-value map-options data-test="map-area" @update:model-value="id => emit('show', id)"
  >
    <template #option="{ itemProps, opt }">
      <q-item v-bind="itemProps">
        <q-item-section>
          <q-item-label>{{ opt.label }}</q-item-label>
          <q-item-label caption>{{ opt.names }}</q-item-label>
        </q-item-section>
      </q-item>
    </template>
  </q-select>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

// Chooses the address a map shows. Nothing to choose, nothing shown.
const props = defineProps({
  areas: { type: Array, required: true },
  area: { type: Object, default: null },
})
const emit = defineEmits(['show'])
const { t } = useI18n()
const options = computed(() => props.areas.map(area => ({
  value: area.roots[0].id, label: area.label || t('inventory.noAddress'), names: area.roots.map(zone => zone.name || zone.code).join(', '),
})))
</script>

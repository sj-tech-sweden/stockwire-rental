<template>
  <EcDialog
    :model-value="modelValue"
    @update:model-value="$emit('update:modelValue', $event)"
    :title="t('routePlanner.suggestVehicle')"
    :close-label="t('app.actions.close')"
    size="lg"
  >
    <div class="q-mb-md text-body2">
      {{ t('routePlanner.totalWeight') }}: {{ totalWeight }} kg ·
      {{ t('routePlanner.totalVolume') }}: {{ totalVolume }} m³
    </div>

    <EcBanner v-if="unmeasured.length" tone="warning" class="q-mb-md" :text="t('routePlanner.uncertainSuggestion', { products: unmeasured.join(', ') })" />
    <VehicleSuggestionList :suggestions="suggestions" @select="onSelect" />
  </EcDialog>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import VehicleSuggestionList from './VehicleSuggestionList.vue'
import { useRoutePlannerStore } from '../stores/routePlanner'

const { t } = useI18n()
const store = useRoutePlannerStore()

const props = defineProps({
  modelValue: Boolean,
  jobIds: { type: Array, default: () => [] },
  routeId: { type: Number, default: null },
})

const emit = defineEmits(['update:modelValue', 'selected'])

const suggestions = ref([])

const unmeasured = computed(() => suggestions.value[0]?.unmeasured || [])
const totalWeight = computed(() => suggestions.value[0]?.total_weight_kg || '0')
const totalVolume = computed(() => suggestions.value[0]?.total_volume_m3 || '0')

watch(
  () => props.modelValue,
  async (val) => {
    if (val && props.jobIds.length > 0) {
      try {
        suggestions.value = await store.suggestVehicles(props.jobIds, { routeId: props.routeId })
      } catch (err) {
        console.error(err)
      }
    }
  },
)

function onSelect(suggestion) {
  emit('selected', suggestion)
  emit('update:modelValue', false)
}
</script>

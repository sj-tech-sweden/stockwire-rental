<template>
  <q-card class="ec-card q-pa-md">
    <div class="ec-card-title q-mb-sm">{{ t('firstStart.categories.title') }}</div>
    <div class="text-body2 q-mb-md">{{ t('firstStart.categories.intro') }}</div>
    <CategoryChoice ref="choice" />
  </q-card>
</template>

<script setup>
// First start guide: which categories to begin with.
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import CategoryChoice from './CategoryChoice.vue'

const { t } = useI18n()
const choice = ref(null)

defineExpose({ saveStep: () => choice.value?.save() ?? false })
</script>

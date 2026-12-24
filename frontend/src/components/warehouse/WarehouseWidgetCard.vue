<template>
  <q-card class="ec-card q-pa-md full-height">
    <div class="row items-center q-mb-sm">
      <div class="text-subtitle1 col">{{ title }}</div>
      <EcStatusChip v-if="count !== null" :label="String(count)" />
    </div>
    <slot />
  </q-card>
</template>

<script setup>
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
defineProps({
  title: { type: String, required: true },
  count: { type: Number, default: null },
})
</script>

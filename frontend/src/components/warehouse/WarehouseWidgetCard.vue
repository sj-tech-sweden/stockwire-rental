<template>
  <q-card class="ec-card q-pa-md full-height">
    <div class="row items-center q-mb-sm">
      <div class="text-subtitle1 col">{{ title }}</div>
      <q-badge v-if="count !== null" color="grey-7" text-color="white" :label="String(count)" />
    </div>
    <slot />
  </q-card>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  count: { type: Number, default: null },
})
</script>

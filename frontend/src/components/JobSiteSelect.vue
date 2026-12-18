<template>
  <q-select
    v-if="sitesStore.multiSite"
    :model-value="modelValue"
    :options="options"
    :label="t('sites.site')"
    :hint="t('sites.jobSiteHint')"
    outlined
    dense
    emit-value
    map-options
    :disable="disable"
    data-test="job-site"
    @update:model-value="value => emit('update:modelValue', value)"
  />
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useSitesStore } from '../stores/sites'

// The site whose stock supplies a job. Empty means the default site. Hidden until there is
// more than one site.
defineProps({
  modelValue: { type: Number, default: null },
  disable: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const sitesStore = useSitesStore()
const options = computed(() => [
  { label: t('sites.useDefault'), value: null },
  ...sitesStore.activeSites.map(site => ({ label: site.name, value: site.id })),
])
</script>

<template>
  <EcCopyField :labels="labels" />
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcCopyField from '@sj-tech-sweden/ui/vue/EcCopyField.vue'
import { copyLabels } from '../utils/field-labels'

// A link, a key or another text to copy: the shared field from @sj-tech-sweden/ui with the texts of this app. Give the
// text as `value`. For a long text add type="textarea" autogrow.
const { t } = useI18n()

const labels = computed(() => copyLabels(t))
</script>

<template>
  <EcSelect :empty-label="t('common.noMatches')" :new-label="allowNew ? newLabel : undefined" :allow-new="allowNew">
    <template v-for="(_, name) in $slots" :key="name" #[name]><slot :name="name" /></template>
  </EcSelect>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import EcSelect from '@sj-tech-sweden/ui/vue/EcSelect.vue'

// The search list of the app: the shared field from @sj-tech-sweden/ui with the texts of this app. Give it every
// option; it searches them itself, the caption too. With `allow-new` a text that isn't in the list can be used.
// Other props and events pass through, such as `multiple`, `clearable`, and `remote` with `@search`.
defineProps({
  allowNew: Boolean,
})
const { t } = useI18n()

const newLabel = value => t('common.useValue', { value })
</script>

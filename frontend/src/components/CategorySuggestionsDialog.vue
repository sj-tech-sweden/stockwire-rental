<template>
  <EcDialog
    :model-value="modelValue" persistent :title="t('inventory.categoryTools.addSuggested')" :subtitle="t('inventory.categoryTools.addSuggestedHint')"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <CategoryChoice ref="choice" />
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" @click="$emit('update:modelValue', false)" />
      <q-btn color="primary" unelevated :label="t('inventory.categoryTools.addCount', { count })" :disable="!count" :loading="saving" @click="save" />
    </template>
  </EcDialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import CategoryChoice from './CategoryChoice.vue'

defineProps({ modelValue: { type: Boolean, required: true } })
const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()
const $q = useQuasar()
const choice = ref(null)
const saving = ref(false)
const count = computed(() => choice.value?.count || 0)

async function save() {
  const added = count.value
  saving.value = true
  try {
    if (await choice.value.save() !== 'done') return
    $q.notify({ type: 'positive', message: t('inventory.categoryTools.added', { count: added }) })
    emit('update:modelValue', false)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <EcDialog :model-value="modelValue" persistent @update:model-value="$emit('update:modelValue', $event)" :title="t('inventory.bulkDelete')" size="sm">
    {{ t('inventory.bulkDeleteConfirm', { count: deleteTarget?.count || 0 }) }}
    <EcBanner v-if="error" tone="danger" :text="error" class="q-mt-sm" />
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" @click="$emit('update:modelValue', false)" />
      <q-btn color="negative" unelevated :label="t('inventory.bulkDelete')" :loading="saving" @click="confirm" />
    </template>
  </EcDialog>
</template>

<script setup>
import { ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import { useInventoryStore } from '../stores/inventory'

const props = defineProps({
  modelValue: { type: Boolean, required: true },
  deleteTarget: { type: Object, default: () => ({}) },
})

const emit = defineEmits(['update:modelValue', 'deleted'])

const $q = useQuasar()
const { t } = useI18n()
const store = useInventoryStore()
const saving = ref(false)
const error = ref('')

async function confirm() {
  const ids = props.deleteTarget?.ids || []
  if (!ids.length) return
  saving.value = true
  error.value = ''
  try {
    const res = await store.deleteZonesBulk(ids)
    $q.notify({ type: 'positive', message: `${res.deleted} location(s) deleted` })
    emit('deleted', res)
    emit('update:modelValue', false)
  } catch (err) {
    error.value = err?.response?.data?.detail || err?.message || 'Failed to delete locations'
  } finally {
    saving.value = false
  }
}
</script>

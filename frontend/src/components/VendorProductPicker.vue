<template>
  <EcDialog
    :model-value="modelValue"
    persistent
    size="full"
    :title="title || t('vendorCatalog.selectVendorItem')"
    :close-label="t('app.actions.close')"
    @update:model-value="(v) => emit('update:modelValue', v)"
  >
    <div class="picker">
      <VendorProductTable :vendor-id="vendorId" :selectable="true" @select="select" />
    </div>
  </EcDialog>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import VendorProductTable from './VendorProductTable.vue'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'

defineProps({
  modelValue: { type: Boolean, default: false },
  vendorId: { type: [Number, null], default: null },
  title: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'select'])

const { t } = useI18n()

function select(row) {
  emit('select', row)
  emit('update:modelValue', false)
}
</script>

<style scoped>
/* Keeps its height while the rows change. */
.picker {
  min-height: 540px;
}
</style>

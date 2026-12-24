<template>
  <EcScanDialog
    :model-value="modelValue"
    :title="t('inventory.captureField', { field: fieldLabel })"
    :labels="labels"
    :initial="initialValue"
    :read-text="readText"
    @update:model-value="$emit('update:modelValue', $event)"
    @captured="$emit('captured', $event)"
  />
</template>

<script setup>
// The shared scanner (typed, camera, NFC, printed text) with this app's texts.
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EcScanDialog from '@sj-tech-sweden/ui/vue/EcScanDialog.vue'
import { readText } from '../utils/read-text'

defineProps({
  modelValue: { type: Boolean, required: true },
  fieldLabel: { type: String, default: '' },
  initialValue: { type: String, default: '' },
})
defineEmits(['update:modelValue', 'captured'])

const { t } = useI18n()
const labels = computed(() => ({
  type: t('inventory.deviceDialog.keyboard'),
  camera: t('inventory.deviceDialog.camera'),
  nfc: t('inventory.deviceDialog.nfc'),
  text: t('inventory.deviceDialog.ocr'),
  input: t('inventory.scannerKeyboardInput'),
  hint: t('inventory.captureModeHelpText'),
  apply: t('app.actions.apply'),
  close: t('app.actions.close'),
  aim: t('inventory.pointCameraToBarcode'),
  aimText: t('inventory.pointCameraToText'),
  read: t('inventory.captureText'),
  tap: t('inventory.nfcReadyHoldTag'),
  again: t('inventory.scanAgain'),
  cameraFailed: t('inventory.cameraFailed'),
  nfcFailed: t('inventory.nfcFailed'),
  nfcEmpty: t('inventory.nfcEmpty'),
  textFailed: t('inventory.textFailed'),
  textNone: t('inventory.textNone'),
}))
</script>

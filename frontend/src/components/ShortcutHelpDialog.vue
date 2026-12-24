<template>
  <EcDialog :model-value="modelValue" @update:model-value="$emit('update:modelValue', $event)" :title="t('scan.scannerShortcuts')" :close-label="t('app.actions.close')">
    <q-list dense>
      <q-item>
        <q-item-section>
          <q-item-label><strong>Alt+1..6</strong> {{ t('scan.shortcutSwitchPrimaryMode') }}</q-item-label>
        </q-item-section>
      </q-item>
      <q-item>
        <q-item-section>
          <q-item-label><strong>Alt+Shift+Left/Right</strong> {{ t('scan.shortcutCycleSubmode') }}</q-item-label>
        </q-item-section>
      </q-item>
      <q-item>
        <q-item-section>
          <q-item-label><strong>?</strong> {{ t('scan.shortcutOpenHelp') }}</q-item-label>
        </q-item-section>
      </q-item>
    </q-list>
  </EcDialog>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'

defineProps({
  modelValue: Boolean,
})

defineEmits([
  'update:modelValue',
])

const { t } = useI18n()
</script>

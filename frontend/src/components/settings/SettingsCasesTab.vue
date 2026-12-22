<template>
  <q-card class="ec-card q-pa-md">
    <div class="ec-card-title q-mb-sm">{{ t('cases.title') }}</div>
    <div class="text-caption text-grey q-mb-md">{{ t('cases.settingsHelp') }}</div>

    <div class="text-subtitle2 q-mb-sm">{{ t('cases.buffersTitle') }}</div>
    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-12 col-md-3">
        <CalcInput live integer v-model="caseSettingsDraft.dateBuffers.pre_days" :min="0" :max="30"
                 :label="t('cases.preDays')" outlined dense />
      </div>
      <div class="col-12 col-md-3">
        <CalcInput live integer v-model="caseSettingsDraft.dateBuffers.post_days" :min="0" :max="30"
                 :label="t('cases.postDays')" outlined dense />
      </div>
    </div>

    <div class="text-subtitle2 q-mb-sm">{{ t('cases.rulesTitle') }}</div>
    <CaseRulesEditor v-model="caseSettingsDraft.rules" :products="inventoryStore.products" />
  </q-card>
  <div class="row justify-end q-mt-md">
    <q-btn color="positive" icon="save" :label="t('app.actions.save')" unelevated
           :loading="caseSettingsSaving" @click="saveCaseSettings" />
  </div>
</template>

<script setup>
// Settings > Cases: case suggestion rules and date buffers.
import CalcInput from '../CalcInput.vue'
import { onActivated, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../../stores/inventory'
import CaseRulesEditor from '../CaseRulesEditor.vue'
import { useCaseSuggestionsStore } from '../../stores/caseSuggestions'

const caseSuggestionsStore = useCaseSuggestionsStore()
const caseSettingsDraft = ref({ dateBuffers: { pre_days: 1, post_days: 1 }, rules: [] })
const caseSettingsSaving = ref(false)

// Reload each time the tab is opened (the tab panels are kept alive).
onActivated(() => {
  void loadCaseSettings()
})

async function loadCaseSettings() {
  if (!inventoryStore.products?.length) {
    try { await inventoryStore.fetchAll() } catch { /* suggestions still work without the picker */ }
  }
  await caseSuggestionsStore.fetchSettings()
  const current = caseSuggestionsStore.settings || {}
  caseSettingsDraft.value = {
    dateBuffers: { ...current.dateBuffers },
    rules: JSON.parse(JSON.stringify(current.rules || [])),
  }
}

async function saveCaseSettings() {
  caseSettingsSaving.value = true
  try {
    const result = await caseSuggestionsStore.saveSettings({
      dateBuffers: {
        pre_days: Number(caseSettingsDraft.value.dateBuffers?.pre_days ?? 1),
        post_days: Number(caseSettingsDraft.value.dateBuffers?.post_days ?? 1),
      },
      rules: caseSettingsDraft.value.rules || [],
    })
    if (!result.ok) throw new Error(result.error)
    await caseSuggestionsStore.fetchSettings()
    $q.notify({ type: 'positive', message: t('cases.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.message || t('common.errorOccurred') })
  } finally {
    caseSettingsSaving.value = false
  }
}

const $q = useQuasar()
const { t } = useI18n()

const inventoryStore = useInventoryStore()
</script>

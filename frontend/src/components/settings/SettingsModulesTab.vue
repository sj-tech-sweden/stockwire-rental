<template>
  <q-card class="ec-card q-pa-md">
    <div class="ec-card-title q-mb-sm">{{ t('settings.modules.title') }}</div>
    <div class="text-caption text-grey q-mb-md">{{ t('settings.modules.intro') }}</div>

    <q-list separator>
      <q-item v-for="module in MODULES" :key="module.key" tag="label" :disable="!authStore.isAdmin">
        <q-item-section avatar>
          <q-icon :name="module.icon" color="primary" />
        </q-item-section>
        <q-item-section>
          <q-item-label>{{ t(`settings.modules.${module.key}.name`) }}</q-item-label>
          <q-item-label caption>{{ t(`settings.modules.${module.key}.hint`) }}</q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-toggle
            :model-value="modulesStore.isOn(module.key)"
            :disable="!authStore.isAdmin || saving"
            :aria-label="t(`settings.modules.${module.key}.name`)"
            :data-test="`module-${module.key}`"
            @update:model-value="toggle(module.key, $event)"
          />
        </q-item-section>
      </q-item>
    </q-list>
  </q-card>
</template>

<script setup>
// Settings > Modules: which optional parts of the app are shown.
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useAuthStore } from '../../stores/auth'
import { useModulesStore } from '../../stores/modules'
import { MODULES } from '../../utils/modules'

const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const modulesStore = useModulesStore()
const saving = ref(false)

// One save at a time, so a failed save puts back the right list.
async function toggle(key, on) {
  saving.value = true
  try {
    await modulesStore.setModule(key, on)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
  } finally {
    saving.value = false
  }
}
</script>

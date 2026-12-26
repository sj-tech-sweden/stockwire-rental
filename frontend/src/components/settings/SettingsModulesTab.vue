<template>
  <q-card class="ec-card q-pa-md">
    <div class="ec-card-title q-mb-sm">{{ t('settings.modules.title') }}</div>
    <div class="text-caption text-grey q-mb-md">{{ t('settings.modules.intro') }}</div>

    <template v-if="!guide">
      <div class="row q-col-gutter-sm items-center q-mb-sm">
        <div class="col-12 col-sm-auto">
          <q-btn-toggle
            v-model="scope"
            no-caps
            unelevated
            toggle-color="primary"
            :options="scopes"
            data-test="module-scope"
          />
        </div>
        <div v-if="scope === 'role'" class="col-12 col-sm-5 col-md-4">
          <q-select v-model="role" outlined dense emit-value map-options :options="roleOptions" :label="t('settings.auth.role')" data-test="module-role" />
        </div>
        <div v-else-if="scope === 'user'" class="col-12 col-sm-5 col-md-4">
          <SearchSelect v-model="userId" :options="userOptions" :label="t('settings.modules.user')" data-test="module-user" />
        </div>
      </div>
      <div class="text-caption text-grey q-mb-md">{{ t(`settings.modules.scopeHint.${scope}`) }}</div>
    </template>

    <EcBanner v-if="failed" tone="danger" :text="t('settings.modules.loadFailed')">
      <template #action>
        <q-btn flat no-caps :label="t('autosave.retry')" @click="load" />
      </template>
    </EcBanner>

    <q-list v-else-if="rules && hasTarget" separator>
      <q-item v-for="module in MODULES" :key="module.key" :tag="scope === 'everyone' ? 'label' : 'div'" class="ec-module">
        <q-item-section avatar>
          <q-icon :name="module.icon" color="primary" />
        </q-item-section>
        <q-item-section>
          <q-item-label>{{ t(`settings.modules.${module.key}.name`) }}</q-item-label>
          <q-item-label caption>{{ t(`settings.modules.${module.key}.hint`) }}</q-item-label>
          <q-item-label v-for="text in exceptions(module.key)" :key="text" caption>{{ text }}</q-item-label>
        </q-item-section>
        <q-item-section side class="ec-module__choice">
          <q-toggle
            v-if="scope === 'everyone'"
            :model-value="isModuleOn(rules, module.key)"
            :disable="!authStore.isAdmin || saving"
            :aria-label="t(`settings.modules.${module.key}.name`)"
            :data-test="`module-${module.key}`"
            @update:model-value="save(module.key, $event)"
          />
          <q-btn-toggle
            v-else
            :model-value="ownSetting(module.key)"
            dense
            no-caps
            unelevated
            padding="xs sm"
            toggle-color="primary"
            role="group"
            :disable="!authStore.isAdmin || saving"
            :aria-label="t(`settings.modules.${module.key}.name`)"
            :options="choices(module.key)"
            :data-test="`module-${module.key}`"
            @update:model-value="save(module.key, $event)"
          />
        </q-item-section>
      </q-item>
    </q-list>
  </q-card>
</template>

<script setup>
// Settings > Modules: which optional parts of the app are shown, for everyone, a role or a user.
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'

import SearchSelect from '../SearchSelect.vue'
import { useAuthStore } from '../../stores/auth'
import { useModulesStore } from '../../stores/modules'
import { MODULES, isModuleOn } from '../../utils/modules'

defineProps({
  // In the first start guide there is only the choice for everyone.
  guide: Boolean,
})

const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const modulesStore = useModulesStore()
const saving = ref(false)
const failed = ref(false)
const scope = ref('everyone')
const role = ref('warehouse')
const userId = ref(null)

const rules = computed(() => modulesStore.rules)

const scopes = computed(() => [
  { label: t('settings.modules.everyone'), value: 'everyone' },
  { label: t('settings.auth.role'), value: 'role' },
  { label: t('settings.modules.user'), value: 'user' },
])
const roleOptions = computed(() => [
  { label: t('settings.auth.roleAdmin'), value: 'admin' },
  { label: t('settings.auth.roleManager'), value: 'manager' },
  { label: t('settings.auth.roleWarehouse'), value: 'warehouse' },
  { label: t('settings.auth.roleViewer'), value: 'viewer' },
])
const roleName = value => roleOptions.value.find(option => option.value === value)?.label ?? value
const userOptions = computed(() => authStore.users.map(user => ({
  label: user.full_name || user.email,
  caption: roleName(user.role),
  value: user.id,
})))
const user = computed(() => authStore.users.find(item => item.id === userId.value))
const hasTarget = computed(() => scope.value !== 'user' || Boolean(user.value))

const target = computed(() => {
  if (scope.value === 'role') return { role: role.value }
  return scope.value === 'user' ? { userId: userId.value } : {}
})

function ownSetting(key) {
  const own = scope.value === 'role' ? rules.value.roles[role.value] : rules.value.users[userId.value]
  return own?.[key] ?? null
}

// What counts without an own setting: for a role the setting for everyone, for a user the role's.
function choices(key) {
  const inherited = isModuleOn(rules.value, key, scope.value === 'user' ? { role: user.value.role } : {})
  return [
    { label: t(inherited ? 'settings.modules.standardOn' : 'settings.modules.standardOff'), value: null },
    { label: t('settings.modules.on'), value: true },
    { label: t('settings.modules.off'), value: false },
  ]
}

// Which roles and users differ, so an admin sees that the switch is not the whole story. A user is
// compared with the role, since that is what counts without an own setting.
function exceptions(key) {
  if (scope.value !== 'everyone') return []
  const names = { on: [], off: [] }
  const add = (own, inherited, name) => {
    if (own?.[key] != null && own[key] !== inherited) names[own[key] ? 'on' : 'off'].push(name)
  }
  for (const { value, label } of roleOptions.value) add(rules.value.roles[value], isModuleOn(rules.value, key), label)
  for (const item of authStore.users) {
    add(rules.value.users[item.id], isModuleOn(rules.value, key, { role: item.role }), item.full_name || item.email)
  }
  return [
    ...(names.off.length ? [t('settings.modules.offFor', { names: names.off.join(', ') })] : []),
    ...(names.on.length ? [t('settings.modules.onFor', { names: names.on.join(', ') })] : []),
  ]
}

async function load() {
  failed.value = false
  try {
    await modulesStore.fetchRules()
  } catch {
    failed.value = !rules.value
  }
}

onMounted(() => {
  load()
  authStore.fetchUsers().catch(() => {})
})

// One save at a time, so a failed save puts back the right settings.
async function save(key, enabled) {
  saving.value = true
  try {
    await modulesStore.setModule(key, enabled, target.value)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('app.actions.saveFailed') })
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
/* The three choices don't fit next to the text on a phone. */
@media (max-width: 599px) {
  div.ec-module {
    flex-wrap: wrap;
  }

  div.ec-module .ec-module__choice {
    flex-basis: 100%;
    align-items: flex-start;
    padding: 8px 0 0 56px;
  }
}
</style>

<template>
  <div>
    <SearchSelect
      :model-value="selectedIds"
      :options="options"
      :label="label || t('crew.skills')"
      :empty-label="t('crew.noSkillsFound')"
      multiple
      clearable
      :loading="loading"
      @update:model-value="onUpdate"
    >
      <template #after>
        <q-btn flat dense icon="add" color="primary" @click="showCreateDialog = true" :title="t('crew.createSkill')" />
      </template>
    </SearchSelect>

    <EcDialog v-model="showCreateDialog" persistent :title="t('crew.createSkill')" size="sm">
      <q-input v-model="newSkillName" :label="t('crew.skillName')" outlined dense class="q-mb-sm" autofocus @keyup.enter="createSkill" :rules="[v => !!v || t('common.required')]" />
      <q-input v-model="newSkillCategory" :label="t('crew.skillCategory')" outlined dense :placeholder="t('crew.skillCategoryPlaceholder')" @keyup.enter="createSkill" />
      <template #actions>
        <q-btn flat :label="t('app.actions.cancel')" @click="cancelCreate" />
        <q-btn color="primary" unelevated :label="t('app.actions.create')" :loading="creating" @click="createSkill" />
      </template>
    </EcDialog>
  </div>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import { api } from '../boot/axios'
import SearchSelect from './SearchSelect.vue'

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  label: { type: String, default: '' },
})

const emit = defineEmits(['update:modelValue'])

const { t } = useI18n()

const selected = ref([...props.modelValue])
const allOptions = ref([])
const loading = ref(false)
const showCreateDialog = ref(false)
const newSkillName = ref('')
const newSkillCategory = ref('')
const creating = ref(false)

const idOf = skill => (typeof skill === 'object' ? skill.id : skill)
const selectedIds = computed(() => selected.value.map(idOf))
// A chosen skill can be missing from the list, so its own name is used then.
const options = computed(() => {
  const listed = new Set(allOptions.value.map(o => o.id))
  const missing = selected.value.filter(s => typeof s === 'object' && !listed.has(s.id))
  return [...missing, ...allOptions.value].map(o => ({ label: o.label || o.name, caption: o.category || '', value: o.id }))
})

watch(() => props.modelValue, (val) => {
  selected.value = [...val]
})

async function fetchSkills() {
  loading.value = true
  try {
    const { data } = await api.get('/api/v1/crew/skills')
    allOptions.value = data.map(s => ({ label: s.name, value: s.id, id: s.id, name: s.name, category: s.category }))
  } catch {
    allOptions.value = []
  } finally {
    loading.value = false
  }
}

function onUpdate(ids) {
  const known = new Map([...selected.value, ...allOptions.value].map(s => [idOf(s), s]))
  selected.value = (ids || []).map(id => known.get(id))
  emit('update:modelValue', [...selected.value])
}

async function createSkill() {
  if (!newSkillName.value.trim()) return
  creating.value = true
  try {
    const { data } = await api.post('/api/v1/crew/skills', {
      name: newSkillName.value.trim(),
      category: newSkillCategory.value.trim() || null,
    })
    const newOpt = { label: data.name, value: data.id, id: data.id, name: data.name, category: data.category }
    allOptions.value = [newOpt, ...allOptions.value.filter(o => o.id !== data.id)]
    selected.value = [...selected.value, newOpt]
    emit('update:modelValue', [...selected.value])
    cancelCreate()
  } finally {
    creating.value = false
  }
}

function cancelCreate() {
  showCreateDialog.value = false
  newSkillName.value = ''
  newSkillCategory.value = ''
}

fetchSkills()
</script>

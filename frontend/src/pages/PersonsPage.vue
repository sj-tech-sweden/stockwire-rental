<template>
  <q-page class="q-pa-md ec-page">
    <EcPageHeader :title="t('persons.title')">
      <q-btn v-if="authStore.canEdit" color="primary" icon="person_add" :label="t('persons.newPerson')" data-tour="persons-new" unelevated @click="openCreate" />
    </EcPageHeader>

    <div class="row q-col-gutter-md q-mb-md">
      <div class="col-6 col-md-4">
        <q-card flat bordered class="ec-card q-pa-md">
          <div class="ec-metric-label">{{ t('persons.totalPersons') }}</div>
          <div class="ec-metric-value">{{ store.persons.length }}</div>
        </q-card>
      </div>
      <div class="col-6 col-md-4">
        <q-card flat bordered class="ec-card q-pa-md">
          <div class="ec-metric-label">{{ t('persons.withCompany') }}</div>
          <div class="ec-metric-value">{{ personsWithCompany }}</div>
        </q-card>
      </div>
      <div class="col-6 col-md-4">
        <q-card flat bordered class="ec-card q-pa-md">
          <div class="ec-metric-label">{{ t('persons.standaloneCount') }}</div>
          <div class="ec-metric-value">{{ personsStandalone }}</div>
        </q-card>
      </div>
    </div>

    <DataTable
      name="persons"
      :rows="filteredPersons"
      :columns="columns"
      row-key="id"
      data-tour="persons-list"
      :grid="compactGrid"
      :hide-header="compactGrid"
      flat
      bordered
      :loading="store.loading"
      :filter="search"
      :pagination="{ rowsPerPage: 50 }"
      :rows-per-page-options="[25, 50, 100, 0]"
      class="ec-card"
      :no-data-label="t('persons.noPersons')"
      @row-dblclick="(evt, row) => openDetail(row)"
    >
      <template #top-right>
        <q-input v-model="search" dense outlined clearable :placeholder="t('persons.search')">
          <template #prepend>
            <q-icon name="search" />
          </template>
        </q-input>
      </template>

      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn flat round dense :icon="authStore.canEdit ? 'edit' : 'info'" :aria-label="t(authStore.canEdit ? 'app.actions.edit' : 'app.actions.info')" color="primary" @click="openDetail(props.row)" />
          <q-btn v-if="authStore.canEdit" flat round dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" class="q-ml-xs" data-tour="person-delete" @click="confirmDelete(props.row)" />
        </q-td>
      </template>

      <template #body-cell-name="props">
        <q-td :props="props">
          {{ props.row.first_name }} {{ props.row.last_name }}
        </q-td>
      </template>

      <template #body-cell-company="props">
        <q-td :props="props" auto-width>
          <EcStatusChip v-if="props.row.company_name" :label="props.row.company_name" tone="info" />
          <span v-else class="text-caption text-grey-7">{{ t('persons.standalone') }}</span>
        </q-td>
      </template>

      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered class="ec-card" @dblclick="openDetail(props.row)">
            <q-card-section class="q-pb-sm">
              <div class="text-subtitle2">{{ props.row.first_name }} {{ props.row.last_name }}</div>
              <div class="text-caption text-grey-7">{{ props.row.email || t('persons.noEmail') }}</div>
              <div class="q-mt-xs">
                <EcStatusChip v-if="props.row.company_name" :label="props.row.company_name" tone="info" />
                <span v-else class="text-caption text-grey-7">{{ t('persons.standalone') }}</span>
              </div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <div class="text-caption">{{ t('persons.phone') }}: {{ props.row.phone || '-' }}</div>
              <div class="text-caption">{{ t('persons.created') }}: {{ props.row.created_at ? new Date(props.row.created_at).toLocaleDateString(displayLocale()) : '—' }}</div>
            </q-card-section>
            <q-card-actions align="right">
              <q-btn flat dense :icon="authStore.canEdit ? 'edit' : 'info'" :aria-label="t(authStore.canEdit ? 'app.actions.edit' : 'app.actions.info')" color="primary" @click="openDetail(props.row)" />
              <q-btn v-if="authStore.canEdit" flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" class="q-ml-xs" @click="confirmDelete(props.row)" />
            </q-card-actions>
          </q-card>
        </div>
      </template>
    </DataTable>

    <PersonDeleteDialog
      v-model="deleteDialogOpen"
      :person="deleteTarget"
      @deleted="onPersonDeleted"
    />
  </q-page>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { usePersonsStore } from '../stores/persons'
import { useAuthStore } from '../stores/auth'
import { useCompactGrid } from '../composables/useCompactGrid'
import PersonDeleteDialog from '../components/PersonDeleteDialog.vue'
import DataTable from '../components/DataTable.vue'

const compactGrid = useCompactGrid(1024)
const router = useRouter()
const store = usePersonsStore()
const authStore = useAuthStore()
const { t } = useI18n()

const search = ref('')

const columns = [
  { name: 'name', label: t('persons.name'), field: row => `${row.first_name} ${row.last_name}`, sortable: true, align: 'left' },
  { name: 'email', label: t('profile.email'), field: 'email', sortable: true, align: 'left' },
  { name: 'phone', label: t('persons.phone'), field: 'phone', sortable: true, align: 'left' },
  { name: 'company', label: t('persons.company'), field: 'company_name', sortable: true, align: 'left' },
  {
    name: 'created_at',
    label: t('persons.created'),
    field: 'created_at',
    sortable: true,
    align: 'left',
    format: v => (v ? new Date(v).toLocaleDateString(displayLocale()) : '—'),
  },
  { name: 'actions', buttons: 2, label: '', field: 'actions', align: 'right' },
]

const personsWithCompany = computed(() => store.persons.filter(p => !!p.company_name).length)
const personsStandalone = computed(() => store.persons.filter(p => !p.company_name).length)

const filteredPersons = computed(() => {
  let list = store.persons

  const term = search.value.trim().toLowerCase()
  if (!term) return list
  return list.filter((person) =>
    [person.first_name, person.last_name, person.email, person.phone, person.company_name]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(term))
  )
})

onMounted(async () => {
  await store.fetchAll()
})

function openCreate() {
  router.push('/persons/new')
}

function openDetail(person) {
  router.push(`/persons/${person.id}`)
}

const deleteDialogOpen = ref(false)
const deleteTarget = ref(null)

function confirmDelete(person) {
  deleteTarget.value = person
  deleteDialogOpen.value = true
}

function onPersonDeleted() {
  deleteDialogOpen.value = false
  deleteTarget.value = null
}
</script>

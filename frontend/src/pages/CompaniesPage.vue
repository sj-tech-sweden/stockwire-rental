<template>
  <q-page class="q-pa-md ec-page">
    <EcPageHeader :title="t('customers.title')">
      <q-btn v-if="authStore.canEdit" color="primary" icon="person_add" :label="t('customers.newCustomer')" unelevated @click="openCreate" />
    </EcPageHeader>

    <div class="row q-col-gutter-md q-mb-md">
      <div class="col-6 col-md-4">
        <q-card flat bordered class="ec-card q-pa-md">
          <div class="ec-metric-label">{{ t('customers.totalCompanies') }}</div>
          <div class="ec-metric-value">{{ store.companies.length }}</div>
        </q-card>
      </div>
      <div class="col-6 col-md-4">
        <q-card flat bordered class="ec-card q-pa-md">
          <div class="ec-metric-label">{{ t('customers.customerCount') }}</div>
          <div class="ec-metric-value">{{ customerCount }}</div>
        </q-card>
      </div>
      <div class="col-6 col-md-4">
        <q-card flat bordered class="ec-card q-pa-md">
          <div class="ec-metric-label">{{ t('customers.supplierCount') }}</div>
          <div class="ec-metric-value">{{ supplierCount }}</div>
        </q-card>
      </div>
    </div>

    <q-tabs v-model="filterType" inline-label align="left" class="q-mb-md">
      <q-tab name="all" :label="t('common.all')" />
      <q-tab name="customer" :label="t('customers.isCustomer')" />
      <q-tab name="product_supplier" :label="t('customers.isProductSupplier')" />
      <q-tab name="rental_supplier" :label="t('customers.isRentalSupplier')" />
      <q-tab name="crew_supplier" :label="t('customers.isCrewSupplier')" />
    </q-tabs>

    <DataTable
      name="companies"
      :rows="filteredCustomers"
      :columns="columns"
      row-key="id"
      :grid="compactGrid"
      :hide-header="compactGrid"
      flat
      bordered
      :loading="store.loading"
      :filter="search"
      :pagination="{ rowsPerPage: 50 }"
      :rows-per-page-options="[25, 50, 100, 0]"
      class="ec-card"
      :no-data-label="t('customers.noCompanies')"
      @row-dblclick="(evt, row) => openDetail(row)"
    >
      <template #top-right>
        <q-input v-model="search" dense outlined clearable :placeholder="t('customers.search')">
          <template #prepend>
            <q-icon name="search" />
          </template>
        </q-input>
      </template>

      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn flat round dense :icon="authStore.canEdit ? 'edit' : 'info'" :aria-label="t(authStore.canEdit ? 'app.actions.edit' : 'app.actions.info')" color="primary" @click="openDetail(props.row)" />
          <q-btn v-if="authStore.canEdit" flat round dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" class="q-ml-xs" @click="confirmDelete(props.row)" />
        </q-td>
      </template>

      <template #body-cell-supplier_types="props">
        <q-td :props="props" auto-width>
          <EcStatusChip v-if="props.row.is_product_supplier" :label="t('customers.isProductSupplier')" class="q-mr-xs" />
          <EcStatusChip v-if="props.row.is_rental_supplier" :label="t('customers.isRentalSupplier')" class="q-mr-xs" />
          <EcStatusChip v-if="props.row.is_crew_supplier" :label="t('customers.isCrewSupplier')" />
        </q-td>
      </template>

      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered class="ec-card" @dblclick="openDetail(props.row)">
            <q-card-section class="q-pb-sm">
              <div class="text-subtitle2">{{ props.row.name }}</div>
              <div class="text-caption text-grey-7">{{ props.row.email || t('customers.noEmail') }}</div>
              <div class="q-mt-xs">
                <EcStatusChip v-if="props.row.is_product_supplier" :label="t('customers.isProductSupplier')" class="q-mr-xs" />
                <EcStatusChip v-if="props.row.is_rental_supplier" :label="t('customers.isRentalSupplier')" class="q-mr-xs" />
                <EcStatusChip v-if="props.row.is_crew_supplier" :label="t('customers.isCrewSupplier')" />
              </div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <div class="text-caption">{{ t('customers.phone') }}: {{ props.row.phone || '-' }}</div>
              <div class="text-caption" v-if="props.row.address || props.row.city">{{ [props.row.address, props.row.city, props.row.postal_code].filter(Boolean).join(', ') }}</div>
              <div class="text-caption" v-if="props.row.country">{{ props.row.country }}</div>
              <div class="text-caption">{{ t('customers.created') }}: {{ props.row.created_at ? new Date(props.row.created_at).toLocaleDateString(displayLocale()) : '—' }}</div>
              <div class="text-caption">{{ props.row.notes || t('customers.noNotes') }}</div>
            </q-card-section>
            <q-card-actions align="right">
              <q-btn flat dense :icon="authStore.canEdit ? 'edit' : 'info'" :aria-label="t(authStore.canEdit ? 'app.actions.edit' : 'app.actions.info')" color="primary" @click="openDetail(props.row)" />
              <q-btn v-if="authStore.canEdit" flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" class="q-ml-xs" @click="confirmDelete(props.row)" />
            </q-card-actions>
          </q-card>
        </div>
      </template>
    </DataTable>

    <CompanyDeleteDialog
      v-model="deleteDialogOpen"
      :company="deleteTarget"
      @deleted="onCompanyDeleted"
    />
  </q-page>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { useCompaniesStore } from '../stores/companies'
import { useAuthStore } from '../stores/auth'
import { useCompactGrid } from '../composables/useCompactGrid'
import CompanyDeleteDialog from '../components/CompanyDeleteDialog.vue'
import DataTable from '../components/DataTable.vue'

const compactGrid = useCompactGrid(1024)
const route = useRoute()
const router = useRouter()
const store = useCompaniesStore()
const authStore = useAuthStore()
const { t } = useI18n()

const search = ref('')
const filterType = ref(route.query.tab || 'all')

const columns = [
  { name: 'name', label: t('customers.name'), field: 'name', sortable: true, align: 'left' },
  { name: 'email', label: t('profile.email'), field: 'email', sortable: true, align: 'left' },
  { name: 'phone', label: t('customers.phone'), field: 'phone', sortable: true, align: 'left' },
  { name: 'city', label: t('customers.city'), field: 'city', sortable: true, align: 'left' },
  { name: 'supplier_types', label: t('customers.supplierTypes'), field: 'supplier_types', align: 'left' },
  { name: 'notes', label: t('customers.notes'), field: 'notes', sortable: false, align: 'left' },
  {
    name: 'created_at',
    label: t('customers.created'),
    field: 'created_at',
    sortable: true,
    align: 'left',
    format: v => (v ? new Date(v).toLocaleDateString(displayLocale()) : '—'),
  },
  { name: 'actions', buttons: 2, label: '', field: 'actions', align: 'right' },
]

const customerCount = computed(() => store.companies.filter(c => c.is_customer).length)
const supplierCount = computed(() => store.companies.filter(c => c.is_product_supplier || c.is_rental_supplier || c.is_crew_supplier).length)

const filteredCustomers = computed(() => {
  let list = store.companies

  if (filterType.value === 'customer') {
    list = list.filter(c => c.is_customer)
  } else if (filterType.value === 'product_supplier') {
    list = list.filter(c => c.is_product_supplier)
  } else if (filterType.value === 'rental_supplier') {
    list = list.filter(c => c.is_rental_supplier)
  } else if (filterType.value === 'crew_supplier') {
    list = list.filter(c => c.is_crew_supplier)
  }

  const term = search.value.trim().toLowerCase()
  if (!term) return list
  return list.filter((customer) =>
    [customer.name, customer.email, customer.phone, customer.address, customer.city, customer.postal_code, customer.country, customer.notes]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(term))
  )
})

async function focusCustomerFromQuery() {
  const focusId = Number(route.query.focusCompanyId || 0)
  if (!focusId) return
  const company = store.companies.find(item => item.id === focusId)
  if (company) {
    openDetail(company)
  }

  const nextQuery = { ...route.query }
  delete nextQuery.focusCompanyId
  await router.replace({ path: '/companies', query: nextQuery })
}

onMounted(async () => {
  await store.fetchAll()
  await focusCustomerFromQuery()
})

const deleteDialogOpen = ref(false)
const deleteTarget = ref(null)

function openCreate() {
  // Started from the tab of a supplier type, the new company gets that type.
  router.push({ path: '/companies/new', query: filterType.value.endsWith('_supplier') ? { type: filterType.value } : {} })
}

function openDetail(customer) {
  router.push(`/companies/${customer.id}`)
}

function confirmDelete(customer) {
  deleteTarget.value = customer
  deleteDialogOpen.value = true
}

function onCompanyDeleted() {
  deleteDialogOpen.value = false
  deleteTarget.value = null
}
</script>

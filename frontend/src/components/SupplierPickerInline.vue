<template>
  <div>
    <div class="row q-col-gutter-sm items-end">
      <div class="col">
        <SearchSelect
          :model-value="modelValue"
          :options="options"
          :label="label"
          clearable
          remote
          @search="value => { needle = value }"
          @update:model-value="emit('update:modelValue', $event)"
        />
      </div>
      <div class="col-auto">
        <q-btn flat dense icon="add" :aria-label="t('customers.newSupplier')" color="primary" @click="showCreate = true">
          <q-tooltip>{{ t('customers.newSupplier') }}</q-tooltip>
        </q-btn>
      </div>
    </div>

    <EcDialog v-model="showCreate" persistent :title="t('customers.newSupplier')" size="sm">
      <q-input v-model="newName" :label="t('customers.name')" outlined dense class="q-mb-sm" :rules="[v => !!v || t('login.required')]" />
      <q-input v-model="newEmail" :label="t('profile.email')" type="email" outlined dense class="q-mb-sm" />
      <q-input v-model="newPhone" :label="t('customers.phone')" outlined dense class="q-mb-sm" />
      <q-checkbox v-model="newIsProductSupplier" :label="t('customers.isProductSupplier')" />
      <q-checkbox v-model="newIsRentalSupplier" :label="t('customers.isRentalSupplier')" />
      <q-checkbox v-model="newIsCrewSupplier" :label="t('customers.isCrewSupplier')" />
      <template #actions>
        <q-btn flat :label="t('app.actions.cancel')" @click="showCreate = false" />
        <q-btn color="primary" unelevated :label="t('customers.create')" :loading="creating" @click="createSupplier" />
      </template>
    </EcDialog>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import SearchSelect from './SearchSelect.vue'
import { useCompaniesStore } from '../stores/companies'

const props = defineProps({
  modelValue: { type: Number, default: null },
  label: { type: String, default: 'Supplier' },
  supplierType: { type: String, default: 'product' },
  productSupplierIds: { type: Array, default: null },
})

const emit = defineEmits(['update:modelValue', 'created'])

const { t } = useI18n()
const $q = useQuasar()
const companiesStore = useCompaniesStore()

const showCreate = ref(false)
const creating = ref(false)
const newName = ref('')
const newEmail = ref('')
const newPhone = ref('')
const newIsProductSupplier = ref(props.supplierType === 'product')
const newIsRentalSupplier = ref(props.supplierType === 'rental')
const newIsCrewSupplier = ref(props.supplierType === 'crew')
const needle = ref('')

watch(() => props.supplierType, (val) => {
  newIsProductSupplier.value = val === 'product'
  newIsRentalSupplier.value = val === 'rental'
  newIsCrewSupplier.value = val === 'crew'
})

const FLAGS = { product: 'is_product_supplier', rental: 'is_rental_supplier', crew: 'is_crew_supplier' }

// The suppliers of the product are listed; a search finds every supplier of this kind.
const options = computed(() => {
  const flag = FLAGS[props.supplierType]
  const term = needle.value.toLowerCase()
  const own = props.productSupplierIds?.length ? new Set(props.productSupplierIds) : null
  return companiesStore.companies
    .filter(c => !flag || c[flag])
    .filter(c => (term ? c.name.toLowerCase().includes(term) : !own || own.has(c.id) || c.id === props.modelValue))
    .map(c => ({ label: c.name, value: c.id }))
})

async function createSupplier() {
  if (!newName.value.trim()) return
  creating.value = true
  try {
    const payload = {
      name: newName.value.trim(),
      email: newEmail.value.trim() || null,
      phone: newPhone.value.trim() || null,
      is_customer: false,
      is_product_supplier: newIsProductSupplier.value,
      is_rental_supplier: newIsRentalSupplier.value,
      is_crew_supplier: newIsCrewSupplier.value,
    }
    const created = await companiesStore.createCompany(payload)
    emit('update:modelValue', created.id)
    emit('created', created)
    showCreate.value = false
    newName.value = ''
    newEmail.value = ''
    newPhone.value = ''
    newIsProductSupplier.value = props.supplierType === 'product'
    newIsRentalSupplier.value = props.supplierType === 'rental'
    newIsCrewSupplier.value = props.supplierType === 'crew'
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || 'Failed to create supplier' })
  } finally {
    creating.value = false
  }
}
</script>

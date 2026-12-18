<template>
  <div>
    <div class="row items-center q-mb-sm">
      <div class="text-caption text-grey-7 col">{{ t('sites.intro') }}</div>
      <q-btn color="primary" icon="add" unelevated :label="t('sites.new')" data-test="site-new" @click="openCreate" />
    </div>

    <q-banner v-if="error" dense class="bg-negative text-white rounded-borders q-mb-sm">{{ error }}</q-banner>

    <q-table
      flat
      bordered
      :rows="sitesStore.sites"
      :columns="columns"
      row-key="id"
      :loading="sitesStore.loading"
      hide-pagination
      :pagination="{ rowsPerPage: 0 }"
    >
      <template #body-cell-name="props">
        <q-td :props="props">
          {{ props.row.name }}
          <q-badge v-if="props.row.is_default" color="primary" class="q-ml-xs" :label="t('sites.default')" />
          <q-badge v-if="props.row.is_active === false" color="grey" class="q-ml-xs" :label="t('sites.inactive')" />
        </q-td>
      </template>
      <template #body-cell-actions="props">
        <q-td :props="props" class="text-right">
          <q-btn flat dense round icon="edit" :title="t('app.actions.edit')" data-test="site-edit" @click="openEdit(props.row)" />
          <q-btn
            flat
            dense
            round
            icon="delete"
            color="negative"
            :title="t('app.actions.delete')"
            :disable="props.row.is_default"
            data-test="site-delete"
            @click="confirmDelete(props.row)"
          />
        </q-td>
      </template>
      <template #no-data>
        <div class="text-grey-7 q-pa-md">{{ t('sites.empty') }}</div>
      </template>
    </q-table>

    <q-dialog v-model="dialogOpen" persistent>
      <q-card style="width: 480px; max-width: 95vw" class="ec-card">
        <q-card-section>
          <div class="text-h6">{{ editingId ? t('sites.edit') : t('sites.new') }}</div>
        </q-card-section>
        <q-card-section class="q-pt-none">
          <q-form ref="formRef" @submit.prevent="save">
            <q-input v-model="form.name" :label="t('users.name')" outlined dense class="q-mb-sm" :rules="[required]" />
            <q-input v-model="form.code" :label="t('inventory.code')" outlined dense class="q-mb-sm" :rules="[required]" />
            <q-input
              v-model="form.mqtt_warehouse_id"
              :label="t('sites.ledWarehouseId')"
              :hint="t('sites.ledWarehouseHint')"
              outlined
              dense
              class="q-mb-md"
            />
            <q-toggle
              v-model="form.is_default"
              :label="t('sites.makeDefault')"
              :disable="editingDefault"
              color="primary"
              class="q-mb-xs"
            />
            <q-toggle
              v-model="form.is_active"
              :label="t('sites.active')"
              :disable="editingDefault || form.is_default"
              color="primary"
            />
          </q-form>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('app.actions.cancel')" @click="dialogOpen = false" />
          <q-btn color="primary" unelevated :label="t('app.actions.save')" :loading="saving" data-test="site-save" @click="save" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="deleteOpen">
      <q-card style="width: 420px; max-width: 95vw" class="ec-card">
        <q-card-section>
          <div class="text-h6">{{ t('app.actions.delete') }}</div>
          <div class="q-mt-sm">{{ t('sites.deleteConfirm', { name: deleting?.name || '' }) }}</div>
          <div v-if="deleting?.zone_count" class="text-caption text-negative q-mt-xs">
            {{ t('sites.deleteHasZones', { count: deleting.zone_count }) }}
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('app.actions.cancel')" @click="deleteOpen = false" />
          <q-btn color="negative" unelevated :label="t('app.actions.delete')" data-test="site-delete-confirm" @click="remove" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useSitesStore } from '../stores/sites'

const { t } = useI18n()
const $q = useQuasar()
const sitesStore = useSitesStore()

const error = ref('')
const dialogOpen = ref(false)
const deleteOpen = ref(false)
const saving = ref(false)
const editingId = ref(null)
const deleting = ref(null)
const formRef = ref(null)
const form = ref(emptyForm())

const required = value => !!String(value || '').trim() || t('login.required')

const columns = computed(() => [
  { name: 'name', label: t('users.name'), field: 'name', align: 'left' },
  { name: 'code', label: t('inventory.code'), field: 'code', align: 'left' },
  { name: 'led', label: t('sites.ledWarehouseId'), field: row => row.mqtt_warehouse_id || '', align: 'left' },
  { name: 'zones', label: t('sites.zones'), field: 'zone_count', align: 'right' },
  { name: 'actions', label: '', field: 'id', align: 'right' },
])

const editingDefault = computed(() => !!sitesStore.sites.find(site => site.id === editingId.value)?.is_default)

function emptyForm() {
  return { name: '', code: '', mqtt_warehouse_id: '', is_default: false, is_active: true }
}

function message(err) {
  return err?.response?.data?.detail || err?.message || t('common.errorOccurred')
}

async function load() {
  error.value = ''
  try {
    await sitesStore.fetchAll()
  } catch (err) {
    error.value = message(err)
  }
}

function openCreate() {
  editingId.value = null
  form.value = emptyForm()
  dialogOpen.value = true
}

function openEdit(site) {
  editingId.value = site.id
  form.value = {
    name: site.name,
    code: site.code,
    mqtt_warehouse_id: site.mqtt_warehouse_id || '',
    is_default: !!site.is_default,
    is_active: site.is_active !== false,
  }
  dialogOpen.value = true
}

async function save() {
  if (formRef.value && !(await formRef.value.validate())) return
  saving.value = true
  try {
    const payload = {
      name: form.value.name.trim(),
      code: form.value.code.trim(),
      mqtt_warehouse_id: form.value.mqtt_warehouse_id.trim() || null,
      is_active: form.value.is_active,
    }
    if (editingId.value) {
      if (!editingDefault.value) payload.is_default = form.value.is_default
      await sitesStore.updateSite(editingId.value, payload)
    } else {
      await sitesStore.createSite({ ...payload, is_default: form.value.is_default })
    }
    dialogOpen.value = false
  } catch (err) {
    $q.notify({ type: 'negative', message: message(err) })
  } finally {
    saving.value = false
  }
}

function confirmDelete(site) {
  deleting.value = site
  deleteOpen.value = true
}

async function remove() {
  try {
    await sitesStore.deleteSite(deleting.value.id)
    deleteOpen.value = false
  } catch (err) {
    deleteOpen.value = false
    $q.notify({ type: 'negative', message: message(err) })
  }
}

onMounted(load)
</script>

<template>
  <q-dialog :model-value="modelValue" persistent @update:model-value="$emit('update:modelValue', $event)">
    <q-card style="width: 640px; max-width: 95vw" class="ec-card">
      <q-card-section>
        <div class="text-h6">{{ transfer ? t('transfers.edit') : t('transfers.new') }}</div>
      </q-card-section>
      <q-card-section class="q-pt-none">
        <div class="row q-col-gutter-sm q-mb-sm">
          <div class="col-12 col-sm-6">
            <q-select
              v-model="form.from_site_id"
              :options="fromOptions"
              :label="t('transfers.from')"
              outlined
              dense
              emit-value
              map-options
              :disable="!!transfer"
              data-test="transfer-from"
            />
          </div>
          <div class="col-12 col-sm-6">
            <q-select
              v-model="form.to_site_id"
              :options="toOptions"
              :label="t('transfers.to')"
              outlined
              dense
              emit-value
              map-options
              :disable="!!transfer"
              data-test="transfer-to"
            />
          </div>
        </div>
        <q-input v-model="form.notes" :label="t('transfers.notes')" outlined dense autogrow class="q-mb-md" />

        <div class="text-subtitle2 q-mb-xs">{{ t('transfers.lines') }}</div>
        <div v-for="(line, index) in form.lines" :key="index" class="row q-col-gutter-sm items-center q-mb-xs">
          <div class="col">
            <q-select
              v-model="line.product_id"
              :options="productChoices(line)"
              :label="t('transfers.product')"
              outlined
              dense
              use-input
              input-debounce="0"
              emit-value
              map-options
              :disable="lockedProduct(line)"
              data-test="transfer-line-product"
              @filter="filterProducts"
            />
          </div>
          <div class="col-4 col-sm-3">
            <q-input
              v-model.number="line.quantity"
              type="number"
              :min="Math.max(1, line.packed || 0)"
              :label="t('transfers.quantity')"
              outlined
              dense
              data-test="transfer-line-quantity"
            />
          </div>
          <div class="col-auto">
            <q-btn flat round dense icon="close" :disable="lockedProduct(line)" :title="t('app.actions.delete')" @click="removeLine(index)" />
          </div>
        </div>
        <q-btn flat dense no-caps color="primary" icon="add" :label="t('transfers.addLine')" data-test="transfer-add-line" @click="addLine" />
        <q-banner v-if="error" dense class="bg-negative text-white rounded-borders q-mt-sm">{{ error }}</q-banner>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn flat :label="t('app.actions.cancel')" @click="$emit('update:modelValue', false)" />
        <q-btn color="primary" unelevated :label="t('app.actions.save')" :loading="saving" data-test="transfer-save" @click="save" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { useTransfersStore } from '../stores/transfers'
import { translateScanError } from '../utils/scan-messages'

const props = defineProps({
  modelValue: { type: Boolean, required: true },
  transfer: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const { t } = useI18n()
const $q = useQuasar()
const inventory = useInventoryStore()
const sites = useSitesStore()
const transfers = useTransfersStore()

const saving = ref(false)
const error = ref('')
const filter = ref('')
const form = ref(emptyForm())

function emptyForm() {
  return { from_site_id: null, to_site_id: null, notes: '', lines: [{ product_id: null, quantity: 1, packed: 0 }] }
}

const siteOptions = computed(() => sites.activeSites.map(site => ({ label: site.name, value: site.id })))
const fromOptions = computed(() => siteOptions.value.filter(option => option.value !== form.value.to_site_id))
const toOptions = computed(() => siteOptions.value.filter(option => option.value !== form.value.from_site_id))

// Equipment you own: sub-rentals cannot be transferred.
const allProducts = computed(() => (inventory.products || [])
  .filter(product => product.product_type !== 'rental' && !product.is_rental_product)
  .map(product => ({ label: `${product.sku} · ${product.name}`, value: product.id })))

function productChoices(line) {
  const taken = new Set(form.value.lines.filter(other => other !== line).map(other => other.product_id))
  const needle = filter.value.trim().toLowerCase()
  return allProducts.value
    .filter(option => !taken.has(option.value))
    .filter(option => !needle || option.label.toLowerCase().includes(needle))
    .slice(0, 80)
}

function filterProducts(value, update) {
  update(() => { filter.value = value })
}

// A line that already has units packed keeps its product; only its quantity can go up.
const lockedProduct = line => (line.packed || 0) > 0

function addLine() {
  form.value.lines.push({ product_id: null, quantity: 1, packed: 0 })
}

function removeLine(index) {
  form.value.lines.splice(index, 1)
  if (!form.value.lines.length) addLine()
}

watch(() => props.modelValue, (open) => {
  if (!open) return
  error.value = ''
  filter.value = ''
  if (!inventory.products?.length) inventory.fetchAll().catch(() => {})
  if (props.transfer) {
    form.value = {
      from_site_id: props.transfer.from_site_id,
      to_site_id: props.transfer.to_site_id,
      notes: props.transfer.notes || '',
      lines: props.transfer.lines.map(line => ({
        product_id: line.product_id,
        quantity: line.quantity,
        packed: line.packed_quantity,
        product_name: line.product_name,
        sku: line.sku,
      })),
    }
  } else {
    const from = sites.currentSiteId
    form.value = {
      ...emptyForm(),
      from_site_id: from,
      to_site_id: sites.activeSites.find(site => site.id !== from)?.id ?? null,
    }
  }
})

async function save() {
  error.value = ''
  const lines = form.value.lines.filter(line => line.product_id != null)
  if (!form.value.from_site_id || !form.value.to_site_id || form.value.from_site_id === form.value.to_site_id) {
    error.value = t('transfers.errors.transferSameSite')
    return
  }
  if (!lines.length || lines.some(line => !(Number(line.quantity) >= 1))) {
    error.value = t('transfers.errors.transferQuantityInvalid')
    return
  }
  const named = lines.map(line => {
    const product = (inventory.products || []).find(item => item.id === line.product_id)
    return {
      product_id: line.product_id,
      quantity: Number(line.quantity),
      product_name: product?.name || line.product_name || '',
      sku: product?.sku || line.sku || null,
    }
  })
  saving.value = true
  try {
    const saved = props.transfer
      ? await transfers.updateTransfer(props.transfer.id, { notes: form.value.notes || null, lines: named })
      : await transfers.createTransfer({
        from_site_id: form.value.from_site_id,
        to_site_id: form.value.to_site_id,
        notes: form.value.notes || null,
        lines: named,
      })
    emit('saved', saved)
    emit('update:modelValue', false)
  } catch (err) {
    error.value = translateScanError(t, err, err?.response?.data?.detail || t('common.errorOccurred'))
    $q.notify({ type: 'negative', message: error.value })
  } finally {
    saving.value = false
  }
}
</script>

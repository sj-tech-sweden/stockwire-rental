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
        <div v-for="line in chosenLines" :key="line.product_id" class="row q-col-gutter-sm items-center q-mb-xs" data-test="transfer-line-row">
          <div class="col">
            {{ productLabel(line) }}
            <q-badge v-if="devicesFor(line.product_id)" color="blue-grey" class="q-ml-xs" :label="t('transfers.pick.devicesPicked', { count: devicesFor(line.product_id) })" />
          </div>
          <div class="col-4 col-sm-3">
            <CalcInput live integer
              v-model="line.quantity"
              :min="Math.max(1, line.packed || 0, devicesFor(line.product_id))"
              :label="t('transfers.quantity')"
              outlined
              dense
              data-test="transfer-line-quantity"
            />
          </div>
          <div class="col-auto">
            <q-btn flat round dense icon="close" :disable="lockedProduct(line)" :title="t('app.actions.delete')" @click="removeLine(line)" />
          </div>
        </div>
        <div v-if="!chosenLines.length" class="text-caption text-grey-7 q-mb-xs">{{ t('transfers.pick.empty') }}</div>

        <q-btn
          outline
          dense
          no-caps
          color="primary"
          icon="inventory_2"
          class="q-mt-xs"
          :label="t('transfers.pick.addProducts')"
          :disable="!form.from_site_id"
          data-test="transfer-add-products"
          @click="productsOpen = true"
        />

        <template v-if="!transfer">
          <div class="text-subtitle2 q-mt-md q-mb-xs">{{ t('transfers.pick.devicesTitle') }}</div>
          <div class="text-caption text-grey-7 q-mb-xs">{{ t('transfers.pick.devicesHint') }}</div>
          <TransferItemPicker v-model:lines="form.lines" v-model:device-ids="form.device_ids" :from-site-id="form.from_site_id" />
        </template>
        <q-banner v-if="error" dense class="bg-negative text-white rounded-borders q-mt-sm">{{ error }}</q-banner>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn flat :label="t('app.actions.cancel')" @click="$emit('update:modelValue', false)" />
        <q-btn color="primary" unelevated :label="t('app.actions.save')" :loading="saving" data-test="transfer-save" @click="save" />
      </q-card-actions>
    </q-card>

    <JobProductRequirementDialog
      v-model="productsOpen"
      v-model:requirement-rows="requirementRows"
      :products="inventory.products"
      :site-id="form.from_site_id"
      :title="t('transfers.pick.addProducts')"
    />
  </q-dialog>
</template>

<script setup>
import CalcInput from './CalcInput.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { useTransfersStore } from '../stores/transfers'
import { translateScanError } from '../utils/scan-messages'
import { siteOfDevice } from '../utils/transfers'
import JobProductRequirementDialog from './JobProductRequirementDialog.vue'
import TransferItemPicker from './TransferItemPicker.vue'

const props = defineProps({
  modelValue: { type: Boolean, required: true },
  transfer: { type: Object, default: null },
  // Start a new transfer from a product or a device: `{ product_id }` or `{ device_id }`.
  preset: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const { t } = useI18n()
const $q = useQuasar()
const inventory = useInventoryStore()
const sites = useSitesStore()
const transfers = useTransfersStore()

const saving = ref(false)
const productsOpen = ref(false)
const error = ref('')
const form = ref(emptyForm())

function emptyForm() {
  return { from_site_id: null, to_site_id: null, notes: '', lines: [], device_ids: [] }
}

const siteOptions = computed(() => sites.activeSites.map(site => ({ label: site.name, value: site.id })))
const fromOptions = computed(() => siteOptions.value.filter(option => option.value !== form.value.to_site_id))
const toOptions = computed(() => siteOptions.value.filter(option => option.value !== form.value.from_site_id))

// The product picker works on requirement rows; a transfer line is the same pair of product and quantity.
const requirementRows = computed({
  get: () => form.value.lines
    .filter(line => line.product_id != null)
    .map(line => ({ product_id: line.product_id, quantity_required: line.quantity, quantity_picked: 0, is_scannable: true })),
  set: (rows) => {
    const wanted = rows.filter(row => row.product_id != null && Number(row.quantity_required) > 0)
    // A line with units already packed stays, whatever the picker says.
    const kept = form.value.lines.filter(line => line.product_id != null && ((line.packed || 0) > 0 || wanted.some(row => row.product_id === line.product_id)))
    form.value.lines = [
      ...kept.map((line) => {
        const row = wanted.find(item => item.product_id === line.product_id)
        // A line cannot go below what is already packed or picked as devices.
        return { ...line, quantity: Math.max(Number(row?.quantity_required || 0), line.packed || 0, devicesFor(line.product_id)) }
      }),
      ...wanted
        .filter(row => !kept.some(line => line.product_id === row.product_id))
        .map(row => ({ product_id: row.product_id, quantity: Number(row.quantity_required), packed: 0 })),
    ]
  },
})

const chosenLines = computed(() => form.value.lines.filter(line => line.product_id != null))
const productLabel = (line) => {
  const product = (inventory.products || []).find(item => item.id === line.product_id)
  return product ? `${product.sku} · ${product.name}` : `${line.sku || ''} · ${line.product_name || ''}`
}
const devicesFor = productId => form.value.device_ids
  .filter(id => (inventory.devices || []).find(device => device.id === id)?.product_id === productId).length

// A line that already has units packed keeps its product; only its quantity can go up.
const lockedProduct = line => (line.packed || 0) > 0

function removeLine(line) {
  form.value.lines = form.value.lines.filter(other => other !== line)
  form.value.device_ids = form.value.device_ids
    .filter(id => (inventory.devices || []).find(device => device.id === id)?.product_id !== line.product_id)
}

// A new transfer, filled in from a device (it is packed with the transfer) or a product.
function presetForm() {
  const form = emptyForm()
  const preset = props.preset || {}
  const defaultSiteId = sites.defaultSite?.id ?? null
  let from = sites.currentSiteId
  const device = preset.device_id != null ? (inventory.devices || []).find(item => item.id === preset.device_id) : null
  if (device) {
    from = siteOfDevice(device, inventory.zones, defaultSiteId) ?? from
    form.device_ids = [device.id]
    form.lines = [{ product_id: device.product_id, quantity: 1, packed: 0 }]
  } else if (preset.product_id != null) {
    const product = (inventory.products || []).find(item => item.id === preset.product_id)
    // The site that holds most of the product, so "move it" starts from where it is.
    const counts = new Map()
    for (const item of (inventory.devices || []).filter(entry => entry.product_id === preset.product_id)) {
      const site = siteOfDevice(item, inventory.zones, defaultSiteId)
      if (item.location_zone_id != null) counts.set(site, (counts.get(site) || 0) + 1)
    }
    const best = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]
    if (best) from = best[0]
    if (product) form.lines = [{ product_id: product.id, quantity: 1, packed: 0 }]
  }
  form.from_site_id = from
  form.to_site_id = sites.activeSites.find(site => site.id !== from)?.id ?? null
  return form
}

watch(() => props.modelValue, (open) => {
  if (!open) return
  error.value = ''
  if (!inventory.products?.length) inventory.fetchAll().catch(() => {})
  if (props.transfer) {
    form.value = {
      from_site_id: props.transfer.from_site_id,
      to_site_id: props.transfer.to_site_id,
      notes: props.transfer.notes || '',
      device_ids: [],
      lines: props.transfer.lines.map(line => ({
        product_id: line.product_id,
        quantity: line.quantity,
        packed: line.packed_quantity,
        product_name: line.product_name,
        sku: line.sku,
      })),
    }
  } else {
    form.value = presetForm()
  }
})

// Pack the devices picked in the dialog into the transfer just created. One that cannot be packed
// (it moved or went out meanwhile) is reported and left for the packing screen.
async function packPicked(created) {
  if (!created || created.id < 0) {
    $q.notify({ type: 'info', message: t('transfers.pick.packLater') })
    return created
  }
  let latest = created
  let failed = 0
  for (const deviceId of form.value.device_ids) {
    try {
      latest = await transfers.pack(created.id, { device_id: deviceId }) || latest
    } catch {
      failed += 1
    }
  }
  if (failed) $q.notify({ type: 'warning', message: t('transfers.pick.packFailed', { count: failed }) })
  return latest
}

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
    let result = saved
    if (!props.transfer && form.value.device_ids.length) result = await packPicked(saved)
    emit('saved', result)
    emit('update:modelValue', false)
  } catch (err) {
    error.value = translateScanError(t, err, err?.response?.data?.detail || t('common.errorOccurred'))
    $q.notify({ type: 'negative', message: error.value })
  } finally {
    saving.value = false
  }
}
</script>

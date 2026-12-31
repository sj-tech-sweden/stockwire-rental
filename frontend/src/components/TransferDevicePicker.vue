<template>
  <div data-test="transfer-device-picker">
    <div class="text-subtitle2 q-mb-xs">{{ receiving ? t('transfers.pick.toReceive') : t('transfers.pick.toPack') }}</div>
    <q-input v-model="search" :label="t('transfers.pick.searchDevices')" outlined dense clearable class="q-mb-sm" data-test="transfer-device-search">
      <template #prepend><q-icon name="search" /></template>
    </q-input>
    <q-list bordered separator dense class="rounded-borders transfer-device-list">
      <q-item v-for="row in rows" :key="row.id" clickable :disable="disabled" data-test="transfer-device-row" @click="emit('pick', row)">
        <q-item-section>
          <q-item-label>{{ row.label }}</q-item-label>
          <q-item-label caption>{{ row.caption }}</q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-btn flat dense no-caps color="primary" :icon="receiving ? 'move_to_inbox' : 'add_box'" :label="receiving ? t('transfers.receive') : t('transfers.pack')" :disable="disabled" @click.stop="emit('pick', row)" />
        </q-item-section>
      </q-item>
      <q-item v-if="!rows.length"><q-item-section class="text-grey-7">{{ receiving ? t('transfers.pick.nothingToReceive') : t('transfers.pick.noDevices') }}</q-item-section></q-item>
    </q-list>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { zonePaths } from '../utils/inventory-helpers'
import { deviceText, matchesQuery, packableDevices } from '../utils/transfers'

// The devices to tap instead of typing a code: those at the sending site that the transfer still
// asks for, or, once it is on its way, those that have not arrived yet.
const props = defineProps({
  transfer: { type: Object, required: true },
  receiving: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['pick'])

const { t } = useI18n()
const inventory = useInventoryStore()
const sites = useSitesStore()
const search = ref('')
const LIMIT = 40

const productById = id => (inventory.products || []).find(product => product.id === id)
const paths = computed(() => zonePaths(inventory.zones))

const rows = computed(() => {
  const transfer = props.transfer
  if (props.receiving) {
    return (transfer.items || [])
      .filter(item => item.device_id != null && !item.received_quantity && !item.lost_quantity)
      .map(item => ({ id: item.device_id, code: item.asset_tag || String(item.device_id), label: item.asset_tag || `#${item.device_id}`, caption: productById(item.product_id)?.name || '', text: `${item.asset_tag || ''} ${productById(item.product_id)?.name || ''}` }))
      .filter(row => matchesQuery(row.text, search.value))
      .slice(0, LIMIT)
  }
  // Only products that still have units to pack.
  const open = new Set((transfer.lines || []).filter(line => (line.packed_quantity || 0) < line.quantity).map(line => line.product_id))
  return packableDevices(inventory.devices, inventory.zones, transfer.from_site_id, sites.defaultSite?.id ?? null)
    .filter(device => open.has(device.product_id))
    .filter(device => matchesQuery(deviceText(device, productById(device.product_id)), search.value))
    .slice(0, LIMIT)
    .map(device => ({
      id: device.id,
      code: device.asset_tag || String(device.id),
      label: device.asset_tag || device.serial_number || `#${device.id}`,
      caption: `${productById(device.product_id)?.name || ''} · ${paths.value.get(device.location_zone_id) || ''}`,
    }))
})
</script>

<style scoped>
.transfer-device-list { max-height: 240px; overflow-y: auto; }
</style>

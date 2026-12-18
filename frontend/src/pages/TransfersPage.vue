<template>
  <q-page class="q-pa-md">
    <div class="row items-center q-mb-md q-col-gutter-sm">
      <div class="col text-h6">{{ t('transfers.title') }}</div>
      <div class="col-auto">
        <q-select
          v-model="status"
          :options="statusOptions"
          :label="t('transfers.status.label')"
          outlined
          dense
          emit-value
          map-options
          style="min-width: 180px"
          data-test="transfer-status-filter"
        />
      </div>
      <div class="col-auto">
        <q-btn
          v-if="authStore.canEdit"
          color="primary"
          icon="add"
          unelevated
          :label="t('transfers.new')"
          :disable="!sitesStore.multiSite"
          data-test="transfer-new"
          @click="openNew()"
        />
      </div>
    </div>

    <q-banner v-if="!sitesStore.multiSite" dense class="bg-grey-3 rounded-borders q-mb-md">
      {{ t('transfers.needTwoSites') }}
    </q-banner>
    <q-banner v-if="error" dense class="bg-negative text-white rounded-borders q-mb-md">{{ error }}</q-banner>

    <div v-if="store.loading && !rows.length" class="row justify-center q-pa-lg"><q-spinner color="primary" size="32px" /></div>
    <div v-else-if="!rows.length" class="text-grey-7 q-pa-md" data-test="transfers-empty">{{ t('transfers.empty') }}</div>

    <q-list v-else bordered separator class="rounded-borders">
      <q-item
        v-for="row in rows"
        :key="row.id"
        :clickable="row.id > 0"
        :to="row.id > 0 ? `/transfers/${row.id}` : undefined"
        data-test="transfer-row"
      >
        <q-item-section>
          <q-item-label class="text-weight-medium">
            {{ row.code || t('transfers.queued') }} · {{ row.from_site_name }} → {{ row.to_site_name }}
          </q-item-label>
          <q-item-label caption>
            {{ t('transfers.progress', { packed: totals(row).packed, received: totals(row).received, quantity: totals(row).quantity }) }}
          </q-item-label>
        </q-item-section>
        <q-item-section side>
          <q-badge :color="statusColor(row.status)" :label="t(`transfers.status.${row.status}`)" />
          <q-badge v-if="row._offline_queued" color="orange" class="q-mt-xs" :label="t('transfers.queued')" />
        </q-item-section>
      </q-item>
    </q-list>

    <TransferDialog v-model="createOpen" :preset="preset" @saved="onCreated" />
  </q-page>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import TransferDialog from '../components/TransferDialog.vue'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { useTransfersStore } from '../stores/transfers'
import { statusColor, totals } from '../utils/transfers'

const { t } = useI18n()
const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()
const inventory = useInventoryStore()
const sitesStore = useSitesStore()
const store = useTransfersStore()

const status = ref(null)
const error = ref('')
const createOpen = ref(false)
const preset = ref(null)

const statusOptions = computed(() => [
  { label: t('transfers.status.all'), value: null },
  ...['draft', 'packing', 'in_transit', 'received', 'cancelled'].map(value => ({ label: t(`transfers.status.${value}`), value })),
])
const rows = computed(() => store.transfers)

async function load() {
  error.value = ''
  try {
    await store.fetchAll(status.value ? { status: status.value } : {})
  } catch (err) {
    error.value = err?.response?.data?.detail || t('transfers.loadFailed')
  }
}

function openNew(value = null) {
  preset.value = value
  createOpen.value = true
}

// "Move to another warehouse" on a product or device lands here with ?product=<id> or ?device=<id>.
async function openFromQuery() {
  const { product, device } = route.query
  if (!product && !device) return
  await router.replace({ path: route.path })
  if (!authStore.canEdit || !sitesStore.multiSite) return
  if (!inventory.products?.length) await inventory.fetchAll().catch(() => {})
  openNew(device ? { device_id: Number(device) } : { product_id: Number(product) })
}

function onCreated(created) {
  if (created?.id > 0) router.push(`/transfers/${created.id}`)
}

watch(status, load)
onMounted(async () => {
  if (!sitesStore.sites.length) await sitesStore.fetchAll().catch(() => {})
  load()
  await openFromQuery()
})
</script>

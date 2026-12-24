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
          v-if="authStore.canScan"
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

    <EcBanner v-if="!sitesStore.multiSite" tone="info" :text="t('transfers.needTwoSites')" class="q-mb-md" />
    <EcBanner v-if="error" tone="danger" :text="error" class="q-mb-md" />

    <div v-if="store.loading && !rows.length" class="row justify-center q-pa-lg"><q-spinner color="primary" size="32px" /></div>
    <EcEmptyState v-else-if="!rows.length" data-test="transfers-empty" :text="t('transfers.empty')" dense />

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
          <EcStatusChip :label="t(`transfers.status.${row.status}`)" :tone="statusTone(row.status)" />
          <EcStatusChip v-if="row._offline_queued" :label="t('transfers.queued')" tone="warning" class="q-mt-xs" />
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
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import TransferDialog from '../components/TransferDialog.vue'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { useSitesStore } from '../stores/sites'
import { useTransfersStore } from '../stores/transfers'
import { statusTone, totals } from '../utils/transfers'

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
  if (!authStore.canScan || !sitesStore.multiSite) return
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

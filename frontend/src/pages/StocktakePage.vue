<template>
  <q-page class="q-pa-md ec-page">
    <div class="row items-center q-mb-md">
      <div class="col">
        <div class="text-h6">{{ t('app.nav.stocktake') }}</div>
        <div class="text-caption text-grey-7">{{ t('stocktake.pageHint') }}</div>
      </div>
      <div class="col-auto">
        <q-btn flat round icon="refresh" :aria-label="t('stocktake.refresh')" :loading="loading" @click="load" />
      </div>
    </div>

    <q-tabs v-model="tab" dense align="left" class="q-mb-md" no-caps>
      <q-tab name="counts" :label="t('stocktake.tabCounts')" />
      <q-tab name="shrinkage" :label="t('stocktake.tabShrinkage')" />
    </q-tabs>

    <template v-if="tab === 'counts'">
      <q-banner v-if="stocktake.source === 'snapshot'" dense rounded class="bg-grey-3 q-mb-md">
        {{ t('stocktake.offlineSnapshot') }}
      </q-banner>

      <q-banner v-if="canCount && stocktake.firstCountIds.length" rounded class="bg-amber-1 q-mb-md">
        <template #avatar><q-icon name="playlist_add_check" color="warning" /></template>
        {{ t('stocktake.firstCountBanner', { count: stocktake.firstCountIds.length }, stocktake.firstCountIds.length) }}
        <template #action>
          <q-btn unelevated color="primary" no-caps :label="t('stocktake.startFirstCount')" :loading="creating" @click="start({ first_count: true, name: t('stocktake.firstCountName') })" />
        </template>
      </q-banner>

      <q-card v-if="canCount" class="ec-card q-pa-md q-mb-md">
        <div class="text-subtitle2 q-mb-sm">{{ t('stocktake.newCount') }}</div>
        <div class="row q-col-gutter-sm items-start">
          <div class="col-12 col-sm-5">
            <q-select
              v-model="newZoneId"
              :options="zoneOptions"
              :label="t('stocktake.zone')"
              :hint="t('stocktake.zoneHint')"
              outlined dense emit-value map-options clearable use-input input-debounce="0"
              @filter="filterZones"
            />
          </div>
          <div class="col-12 col-sm-5">
            <q-select
              v-model="newProductIds"
              :options="productOptions"
              :label="t('stocktake.products')"
              :hint="t('stocktake.productsHint')"
              outlined dense emit-value map-options multiple use-chips clearable use-input input-debounce="0"
              @filter="filterProducts"
            />
          </div>
          <div class="col-12 col-sm-2">
            <q-btn
              unelevated color="primary" no-caps class="full-width" icon="fact_check"
              :label="t('stocktake.start')"
              :disable="!newZoneId && !newProductIds.length"
              :loading="creating"
              @click="start({ scope_zone_id: newZoneId, product_ids: newProductIds })"
            />
          </div>
        </div>
      </q-card>

      <q-card v-if="stocktake.suggestions.length" class="ec-card q-mb-md">
        <q-card-section class="q-pb-none">
          <div class="text-subtitle2">{{ t('stocktake.suggestionsTitle') }}</div>
          <div class="text-caption text-grey-7">{{ t('stocktake.suggestionsHint') }}</div>
        </q-card-section>
        <q-list separator>
          <q-item v-for="row in stocktake.suggestions" :key="row.zone_id">
            <q-item-section>
              <q-item-label>{{ row.zone_name }}</q-item-label>
              <q-item-label caption>
                {{ row.last_counted_at ? t('stocktake.lastCounted', { date: formatDate(row.last_counted_at) }) : t('stocktake.neverCounted') }}
                · {{ t('stocktake.zoneContents', { devices: row.devices, units: row.units }) }}
                <span v-if="authStore.canSeeFinances && Number(row.value)"> · {{ formatMoney(row.value, 'SEK') }}</span>
              </q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-btn
                v-if="row.count_open"
                flat dense no-caps color="primary" icon="open_in_new"
                :label="t('stocktake.openCount')"
                @click="openForZone(row.zone_id)"
              />
              <q-btn
                v-else-if="canCount"
                flat dense no-caps color="primary" icon="fact_check"
                :label="t('stocktake.countZone')"
                :loading="creating"
                @click="start({ scope_zone_id: row.zone_id })"
              />
            </q-item-section>
          </q-item>
        </q-list>
      </q-card>

      <q-card class="ec-card">
        <q-list v-if="stocktake.sessions.length" separator>
          <q-item v-for="row in stocktake.sessions" :key="row.id" clickable :to="`/stocktake/${row.id}`">
            <q-item-section avatar>
              <q-icon :name="statusIcon(row.status)" :color="statusColor(row.status)" />
            </q-item-section>
            <q-item-section>
              <q-item-label>{{ row.name }}</q-item-label>
              <q-item-label caption>
                {{ t(`stocktake.status.${row.status}`) }} · {{ formatDate(row.applied_at || row.created_at) }}
                · {{ t('stocktake.countedLines', { count: row.counted_lines }, row.counted_lines) }}
                <span v-if="varianceTotal(row)"> · {{ t('stocktake.differences', { count: varianceTotal(row) }, varianceTotal(row)) }}</span>
              </q-item-label>
            </q-item-section>
            <q-item-section side><q-icon name="chevron_right" /></q-item-section>
          </q-item>
        </q-list>
        <div v-else class="ec-empty-state q-pa-lg">
          <q-icon name="fact_check" size="32px" class="ec-empty-state__icon" />
          <div class="ec-empty-state__title">{{ t('stocktake.noCounts') }}</div>
        </div>
      </q-card>
    </template>

    <template v-else>
      <q-card class="ec-card q-pa-md q-mb-md">
        <div class="row q-col-gutter-sm items-center">
          <div class="col-6 col-sm-3">
            <DateField v-model="dateFrom" stack-label :label="t('stocktake.from')" />
          </div>
          <div class="col-6 col-sm-3">
            <DateField v-model="dateTo" stack-label :label="t('stocktake.to')" />
          </div>
          <div class="col-auto">
            <q-btn unelevated color="primary" no-caps :label="t('stocktake.showReport')" :loading="loadingReport" @click="loadShrinkage" />
          </div>
        </div>
      </q-card>
      <q-card class="ec-card q-mb-md">
        <q-card-section class="text-subtitle2">{{ t('stocktake.perPeriod') }}</q-card-section>
        <q-markup-table flat dense>
          <thead>
            <tr>
              <th class="text-left">{{ t('stocktake.period') }}</th>
              <th class="text-right">{{ t('stocktake.lost') }}</th>
              <th class="text-right">{{ t('stocktake.foundAgain') }}</th>
              <th v-if="authStore.canSeeFinances" class="text-right">{{ t('stocktake.netValue') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in stocktake.shrinkage.periods" :key="row.period">
              <td>{{ row.period }}</td>
              <td class="text-right">{{ row.lost }}</td>
              <td class="text-right">{{ row.found }}</td>
              <td v-if="authStore.canSeeFinances" class="text-right">{{ formatMoney(row.net_value, 'SEK') }}</td>
            </tr>
            <tr v-if="!stocktake.shrinkage.periods.length">
              <td :colspan="authStore.canSeeFinances ? 4 : 3" class="text-grey-7">{{ t('stocktake.noShrinkage') }}</td>
            </tr>
          </tbody>
        </q-markup-table>
      </q-card>
      <q-card class="ec-card">
        <q-card-section class="text-subtitle2">{{ t('stocktake.perProduct') }}</q-card-section>
        <q-markup-table flat dense>
          <thead>
            <tr>
              <th class="text-left">{{ t('stocktake.product') }}</th>
              <th class="text-right">{{ t('stocktake.lost') }}</th>
              <th class="text-right">{{ t('stocktake.foundAgain') }}</th>
              <th v-if="authStore.canSeeFinances" class="text-right">{{ t('stocktake.netValue') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in stocktake.shrinkage.products" :key="row.product_id">
              <td>{{ row.product_name }} <span class="text-grey-7">{{ row.sku }}</span></td>
              <td class="text-right">{{ row.lost }}</td>
              <td class="text-right">{{ row.found }}</td>
              <td v-if="authStore.canSeeFinances" class="text-right">{{ formatMoney(row.net_value, 'SEK') }}</td>
            </tr>
            <tr v-if="!stocktake.shrinkage.products.length">
              <td :colspan="authStore.canSeeFinances ? 4 : 3" class="text-grey-7">{{ t('stocktake.noShrinkage') }}</td>
            </tr>
          </tbody>
        </q-markup-table>
      </q-card>
    </template>
  </q-page>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import { useQuasar } from 'quasar'
import { useRouter } from 'vue-router'

import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { useStocktakeStore } from '../stores/stocktake'
import { buildZonePath, formatMoney } from '../utils/inventory-helpers'
import { translateScanError } from '../utils/scan-messages'
import { countableProducts } from '../utils/stocktake-zones'
import DateField from '../components/DateField.vue'

const { t } = useI18n()
const $q = useQuasar()
const router = useRouter()
const authStore = useAuthStore()
const inventory = useInventoryStore()
const stocktake = useStocktakeStore()

const canCount = computed(() => authStore.canScan)
const tab = ref('counts')
const loading = ref(false)
const creating = ref(false)
const loadingReport = ref(false)
const newZoneId = ref(null)
const newProductIds = ref([])
const zoneFilter = ref('')
const productFilter = ref('')
const today = new Date()
const dateTo = ref(today.toISOString().slice(0, 10))
const dateFrom = ref(new Date(today.getFullYear() - 1, today.getMonth(), 1).toISOString().slice(0, 10))

const zoneOptions = computed(() => {
  const zones = inventory.zones || []
  const needle = zoneFilter.value.toLowerCase()
  return zones
    .map(zone => ({ value: zone.id, label: buildZonePath(zone.id, zones) || zone.name }))
    .filter(option => !needle || option.label.toLowerCase().includes(needle))
    .sort((a, b) => a.label.localeCompare(b.label))
})

const productOptions = computed(() => {
  const needle = productFilter.value.toLowerCase()
  return countableProducts(inventory.products)
    .filter(product => !needle || `${product.name} ${product.sku}`.toLowerCase().includes(needle))
    .slice(0, 200)
    .map(product => ({ value: product.id, label: `${product.name} (${product.sku})` }))
})

function filterZones(value, update) {
  update(() => { zoneFilter.value = value || '' })
}

function filterProducts(value, update) {
  update(() => { productFilter.value = value || '' })
}

function formatDate(value) {
  if (!value) return ''
  return new Date(value).toLocaleDateString(displayLocale())
}

function statusIcon(status) {
  return { open: 'edit_note', review: 'rule', applied: 'task_alt', cancelled: 'block' }[status] || 'fact_check'
}

function statusColor(status) {
  return { open: 'primary', review: 'warning', applied: 'positive', cancelled: 'grey-6' }[status] || 'grey-7'
}

function varianceTotal(row) {
  return Object.values(row.variances || {}).reduce((sum, value) => sum + Number(value || 0), 0)
}

async function load() {
  loading.value = true
  try {
    await Promise.all([stocktake.fetchSessions(), stocktake.fetchOverview()])
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('stocktake.loadFailed')) })
  } finally {
    loading.value = false
  }
}

async function loadShrinkage() {
  loadingReport.value = true
  try {
    await stocktake.fetchShrinkage({ date_from: dateFrom.value || undefined, date_to: dateTo.value || undefined })
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('stocktake.loadFailed')) })
  } finally {
    loadingReport.value = false
  }
}

async function start(payload) {
  creating.value = true
  try {
    const view = await stocktake.createSession(payload)
    newZoneId.value = null
    newProductIds.value = []
    await router.push(`/stocktake/${view.id}`)
  } catch (error) {
    const offline = !error?.response
    $q.notify({ type: 'negative', message: offline ? t('stocktake.startNeedsConnection') : translateScanError(t, error, error.message) })
  } finally {
    creating.value = false
  }
}

function openForZone(zoneId) {
  const session = stocktake.sessions.find(row => row.scope_zone_id === zoneId && ['open', 'review'].includes(row.status))
  if (session) void router.push(`/stocktake/${session.id}`)
}

watch(tab, (value) => {
  if (value === 'shrinkage') void loadShrinkage()
})

onMounted(() => {
  void load()
  if (!inventory.zones?.length || !inventory.products?.length) void inventory.fetchAll?.()
})

</script>

<template>
  <q-dialog :model-value="modelValue" @update:model-value="emit('update:modelValue', $event)">
    <q-card style="width: 760px; max-width: 95vw" class="ec-card">
      <q-card-section class="row items-center">
        <div class="col">
          <div class="text-h6">{{ t('settings.integrations.stockwire.mapping.title', { name: instance?.name || '' }) }}</div>
          <div class="text-caption ec-text-muted">{{ t('settings.integrations.stockwire.mapping.hint') }}</div>
        </div>
        <q-btn flat round dense icon="close" :aria-label="t('app.actions.close')" @click="emit('update:modelValue', false)" />
      </q-card-section>

      <q-inner-loading :showing="loading" />
      <q-banner v-if="error" dense class="bg-negative text-white q-mx-md q-mb-sm rounded-borders">{{ error }}</q-banner>

      <q-card-section v-if="!loading && !error" class="q-pt-none scroll" style="max-height: 65vh">
        <!-- Exact matches -->
        <div class="row items-center q-mb-xs">
          <div class="text-subtitle2 col">{{ t('settings.integrations.stockwire.mapping.autoTitle', { count: auto.length }) }}</div>
          <q-btn
            v-if="auto.length"
            dense
            unelevated
            no-caps
            color="primary"
            icon="done_all"
            :label="t('settings.integrations.stockwire.mapping.applyAll')"
            @click="applyAuto"
          />
        </div>
        <div v-if="!auto.length" class="text-caption ec-text-muted q-mb-md">{{ t('settings.integrations.stockwire.mapping.noAuto') }}</div>
        <q-list v-else dense bordered separator class="rounded-borders q-mb-md">
          <q-item v-for="match in auto" :key="match.local_product_id">
            <q-item-section>{{ localLabel(match.local_product_id) }}</q-item-section>
            <q-item-section side>{{ remoteLabel(match.remote_product_sku) }}</q-item-section>
            <q-item-section side>
              <q-badge outline color="primary" :label="t(`settings.integrations.stockwire.mapping.reason.${match.reason}`)" />
            </q-item-section>
          </q-item>
        </q-list>

        <!-- Name suggestions -->
        <div class="text-subtitle2 q-mb-xs">{{ t('settings.integrations.stockwire.mapping.suggestionsTitle', { count: suggestions.length }) }}</div>
        <div v-if="!suggestions.length" class="text-caption ec-text-muted q-mb-md">{{ t('settings.integrations.stockwire.mapping.noSuggestions') }}</div>
        <q-card v-for="suggestion in suggestions" :key="suggestion.local_product_id" flat bordered class="q-mb-sm">
          <q-card-section class="q-pa-sm">
            <div class="text-body2 q-mb-xs">{{ localLabel(suggestion.local_product_id) }}</div>
            <div
              v-for="candidate in suggestion.candidates"
              :key="candidate.remote_product_sku"
              class="row items-center q-col-gutter-sm q-mb-xs"
            >
              <div class="col">
                <span class="text-body2">{{ candidate.remote_product_sku }} · {{ candidate.name }}</span>
                <span class="text-caption ec-text-muted q-ml-sm">{{ Math.round(candidate.score * 100) }}%</span>
              </div>
              <div class="col-auto">
                <q-btn
                  dense
                  unelevated
                  no-caps
                  color="secondary"
                  icon="link"
                  :label="t('settings.integrations.stockwire.mapping.link')"
                  @click="link(suggestion.local_product_id, candidate.remote_product_sku)"
                />
              </div>
            </div>
          </q-card-section>
        </q-card>

        <!-- Manual link: any two products -->
        <div class="text-subtitle2 q-mb-xs">{{ t('settings.integrations.stockwire.mapping.manualTitle') }}</div>
        <div class="row q-col-gutter-sm items-center q-mb-md">
          <div class="col-12 col-md-5">
            <q-select
              v-model="manualLocal"
              :options="localOptions"
              :label="t('settings.integrations.stockwire.localProduct')"
              outlined
              dense
              use-input
              input-debounce="0"
              emit-value
              map-options
              clearable
              @filter="filterLocal"
            />
          </div>
          <div class="col-12 col-md-5">
            <q-select
              v-model="manualRemote"
              :options="remoteOptions"
              :label="t('settings.integrations.stockwire.mapping.remoteProduct')"
              outlined
              dense
              use-input
              input-debounce="0"
              emit-value
              map-options
              clearable
              @filter="filterRemote"
            />
          </div>
          <div class="col-12 col-md-2">
            <q-btn
              dense
              unelevated
              no-caps
              color="primary"
              icon="link"
              class="full-width"
              :disable="!manualLocal || !manualRemote"
              :label="t('settings.integrations.stockwire.mapping.link')"
              @click="linkManual"
            />
          </div>
        </div>

        <!-- Current links -->
        <div class="text-subtitle2 q-mb-xs">{{ t('settings.integrations.stockwire.mapping.currentTitle', { count: mappings.length }) }}</div>
        <q-list v-if="mappings.length" dense bordered separator class="rounded-borders">
          <q-item v-for="mapping in mappings" :key="`${mapping.local_product_id}:${mapping.remote_product_sku}`">
            <q-item-section>{{ localLabel(mapping.local_product_id) }}</q-item-section>
            <q-item-section side>{{ remoteLabel(mapping.remote_product_sku) }}</q-item-section>
            <q-item-section side>
              <q-btn flat dense round icon="link_off" :aria-label="t('app.actions.unlink')" color="negative" @click="unlink(mapping)" />
            </q-item-section>
          </q-item>
        </q-list>
      </q-card-section>

      <q-card-actions align="between">
        <div class="text-caption ec-text-muted q-ml-sm">{{ t('settings.integrations.stockwire.mapping.saveHint') }}</div>
        <q-btn flat :label="t('app.actions.close')" @click="emit('update:modelValue', false)" />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api } from '../boot/axios'
import { isOnline } from '../services/offline/orbitSync'
import { useInventoryStore } from '../stores/inventory'

const props = defineProps({
  modelValue: Boolean,
  instance: { type: Object, default: null },
})
// The parent owns the draft; this dialog only proposes a new mappings array.
const emit = defineEmits(['update:modelValue', 'update:mappings'])

const { t } = useI18n()
const inventoryStore = useInventoryStore()

const loading = ref(false)
const error = ref('')
const auto = ref([])
const suggestions = ref([])
const remoteProducts = ref([])
const mappings = ref([])
const manualLocal = ref(null)
const manualRemote = ref(null)
const localFilter = ref('')
const remoteFilter = ref('')

const localById = computed(() => new Map((inventoryStore.products || []).map(p => [Number(p.id), p])))
const remoteBySku = computed(() => new Map(remoteProducts.value.map(p => [String(p.sku).toLowerCase(), p])))

function localLabel(id) {
  const product = localById.value.get(Number(id))
  return product ? `${product.sku} · ${product.name}` : `#${id}`
}

function remoteLabel(sku) {
  const product = remoteBySku.value.get(String(sku).toLowerCase())
  return product ? `${product.sku} · ${product.name}` : sku
}

const mappedLocalIds = computed(() => new Set(mappings.value.map(m => Number(m.local_product_id))))
const mappedRemoteSkus = computed(() => new Set(mappings.value.map(m => String(m.remote_product_sku).toLowerCase())))

function matches(label, query) {
  return !query || label.toLowerCase().includes(query.toLowerCase())
}

const localOptions = computed(() => (inventoryStore.products || [])
  .filter(p => !mappedLocalIds.value.has(Number(p.id)))
  .map(p => ({ label: `${p.sku} · ${p.name}`, value: p.id }))
  .filter(o => matches(o.label, localFilter.value))
  .slice(0, 200))

const remoteOptions = computed(() => remoteProducts.value
  .filter(p => !mappedRemoteSkus.value.has(String(p.sku).toLowerCase()))
  .map(p => ({ label: `${p.sku} · ${p.name}`, value: p.sku }))
  .filter(o => matches(o.label, remoteFilter.value))
  .slice(0, 200))

function filterLocal(value, update) {
  update(() => { localFilter.value = value })
}

function filterRemote(value, update) {
  update(() => { remoteFilter.value = value })
}

function commit(next) {
  mappings.value = next
  emit('update:mappings', next.map(m => ({ ...m })))
}

// One remote SKU per local product and vice versa: linking replaces older links.
function link(localId, remoteSku) {
  const sku = String(remoteSku).toLowerCase()
  const next = mappings.value.filter(m => (
    Number(m.local_product_id) !== Number(localId) && String(m.remote_product_sku).toLowerCase() !== sku
  ))
  next.push({ local_product_id: Number(localId), remote_product_sku: remoteSku })
  commit(next)
  auto.value = auto.value.filter(m => Number(m.local_product_id) !== Number(localId) && String(m.remote_product_sku).toLowerCase() !== sku)
  suggestions.value = suggestions.value.filter(s => Number(s.local_product_id) !== Number(localId))
}

function linkManual() {
  link(manualLocal.value, manualRemote.value)
  manualLocal.value = null
  manualRemote.value = null
}

function applyAuto() {
  for (const match of [...auto.value]) link(match.local_product_id, match.remote_product_sku)
}

function unlink(mapping) {
  commit(mappings.value.filter(m => m !== mapping))
}

async function load() {
  if (!props.instance?.id) return
  mappings.value = (props.instance.product_mappings || [])
    .filter(m => Number(m.local_product_id) > 0 && String(m.remote_product_sku || '').trim())
    .map(m => ({ local_product_id: Number(m.local_product_id), remote_product_sku: String(m.remote_product_sku).trim() }))
  error.value = ''
  if (!isOnline()) {
    error.value = t('settings.integrations.stockwire.mapping.requiresConnection')
    return
  }
  loading.value = true
  try {
    const { data } = await api.get(`/api/v1/partner-links/${encodeURIComponent(props.instance.id)}/mapping-suggestions`)
    // The server filters by *saved* mappings; also hide anything linked in this unsaved draft.
    const draftLocal = new Set(mappings.value.map(m => Number(m.local_product_id)))
    const draftRemote = new Set(mappings.value.map(m => String(m.remote_product_sku).toLowerCase()))
    auto.value = (data.auto || []).filter(m => !draftLocal.has(m.local_product_id) && !draftRemote.has(String(m.remote_product_sku).toLowerCase()))
    suggestions.value = (data.suggestions || []).filter(s => !draftLocal.has(s.local_product_id))
    remoteProducts.value = data.remote_products || []
  } catch (err) {
    error.value = err?.response?.data?.detail || err?.message || t('settings.integrations.stockwire.mapping.loadFailed')
  } finally {
    loading.value = false
  }
}

watch(() => props.modelValue, (open) => {
  if (open) load()
})
</script>

<template>
  <q-page class="q-pa-md ec-page">
    <div class="row items-center q-mb-md">
      <div class="col">
        <div class="text-h6">{{ t('app.nav.unpack') }}</div>
        <div class="text-caption text-grey-7">{{ t('warehouse.prepack.unpackHint') }}</div>
      </div>
      <div class="col-auto">
        <q-btn flat round icon="refresh" :aria-label="t('returns.refresh')" :loading="loading" @click="load" />
      </div>
    </div>

    <q-card v-if="authStore.canScan" class="ec-card q-pa-md q-mb-md">
      <div class="row q-col-gutter-sm items-center no-wrap">
        <div class="col">
          <q-input v-model="scanInput" dense outlined autofocus :label="t('warehouse.packing.scanLabel')" :placeholder="t('warehouse.packing.scanPlaceholder')" @keyup.enter="submitTyped" />
        </div>
        <div class="col-auto">
          <q-btn unelevated color="primary" icon="qr_code_scanner" :label="t('app.nav.scan')" @click="captureOpen = true" />
        </div>
      </div>
      <EcBanner v-if="last" :tone="last.tone" class="q-mt-md">
        <div class="unpack__last">{{ last.text }}</div>
      </EcBanner>
    </q-card>

    <EcEmptyState v-if="!prepacking.toUnpack.length && !loading" icon="task_alt" :title="t('warehouse.prepack.nothingToUnpack')" />

    <q-card v-for="group in prepacking.toUnpack" :key="`${group.case_device_id}-${group.job_id}`" class="ec-card q-mb-md">
      <q-card-section class="row items-center q-col-gutter-sm">
        <div class="col">
          <div class="text-h6">{{ group.case_tag ? caseLabel({ product_name: group.case_name, asset_tag: group.case_tag }) : t('returns.looseItems') }}</div>
          <div class="text-caption text-grey-7">
            {{ t(`warehouse.prepack.unpackReason.${group.reason}`, { job: group.job_code || '' }) }}
            <span v-if="group.case_place"> · {{ t('warehouse.prepack.caseBelongsAt', { place: group.case_place }) }}</span>
          </div>
        </div>
        <div v-if="authStore.canScan" class="col-auto">
          <q-btn unelevated no-caps color="primary" icon="done_all" :label="t('warehouse.prepack.unpackAll')" @click="unpack(group.lines)" />
        </div>
      </q-card-section>
      <q-card-section class="q-pt-none">
        <div v-for="place in groupByPlace(group.lines)" :key="place.place" class="q-mb-sm">
          <div class="unpack__place">
            <q-icon :name="place.place ? 'place' : 'help_outline'" />
            {{ place.place || t('warehouse.prepack.noPlace') }}
          </div>
          <q-list dense separator bordered class="rounded-borders">
            <q-item v-for="line in place.lines" :key="line.id">
              <q-item-section>
                <q-item-label><span v-if="line.quantity > 1">{{ line.quantity }} × </span>{{ caseLabel(line) }}</q-item-label>
              </q-item-section>
              <q-item-section v-if="authStore.canScan" side>
                <div class="row no-wrap">
                  <q-btn v-if="!line.device_id && line.place" flat dense round icon="edit_location_alt" :aria-label="t('warehouse.prepack.otherPlace', { item: line.product_name })" @click="askPlace(line)">
                    <q-tooltip>{{ t('warehouse.prepack.putElsewhere') }}</q-tooltip>
                  </q-btn>
                  <q-btn flat dense round color="positive" icon="check" :aria-label="t('warehouse.prepack.unpackLine', { item: caseLabel(line) })" @click="unpack([line])">
                    <q-tooltip>{{ t('warehouse.prepack.unpacked') }}</q-tooltip>
                  </q-btn>
                </div>
              </q-item-section>
            </q-item>
          </q-list>
        </div>
      </q-card-section>
    </q-card>

    <EcDialog v-model="other.open" :title="t('warehouse.prepack.putElsewhere')" size="sm">
      <SearchSelect v-model="other.zoneId" :options="zoneOptions" :label="t('scan.location')" />
      <template #actions>
        <q-btn v-close-popup flat :label="t('app.actions.cancel')" />
        <q-btn v-close-popup unelevated color="primary" :disable="!other.zoneId" :label="t('app.actions.save')" @click="unpack([other.line], other.zoneId)" />
      </template>
    </EcDialog>
    <FieldScanDialog v-model="captureOpen" :field-label="t('warehouse.packing.scanLabel')" @captured="scan" />
  </q-page>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'

import FieldScanDialog from '../components/FieldScanDialog.vue'
import SearchSelect from '../components/SearchSelect.vue'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { usePrepackingStore } from '../stores/prepacking'
import { caseLabel } from '../utils/job-cases'
import { groupByPlace } from '../utils/prepacking'
import { translateScanError, translateScanMessage } from '../utils/scan-messages'

// The second step of a check-in: cases that came back, or whose job was cancelled, with where each
// thing in them goes.
const { t } = useI18n()
const $q = useQuasar()
const authStore = useAuthStore()
const inventoryStore = useInventoryStore()
const prepacking = usePrepackingStore()

const loading = ref(true)
const scanInput = ref('')
const captureOpen = ref(false)
// The answer to the last scan stays on the screen: it says where the thing in your hand goes.
const last = ref(null)
const other = reactive({ open: false, line: null, zoneId: null })
const zoneOptions = computed(() => (inventoryStore.zones || []).map(zone => ({ label: zone.path || zone.name, value: zone.id })))

async function load() {
  loading.value = true
  await prepacking.fetchToUnpack()
  loading.value = false
}

async function submitTyped() {
  const code = scanInput.value
  scanInput.value = ''
  await scan(code)
}

async function scan(rawCode) {
  const code = String(rawCode || '').trim()
  if (!code) return
  try {
    const { queued, answer } = await prepacking.scanUnpacked(code)
    const text = queued && !answer.known ? t('warehouse.packing.savedOffline') : translateScanMessage(t, answer)
    last.value = { tone: 'success', text }
  } catch (error) {
    last.value = { tone: 'danger', text: translateScanError(t, error, t('scan.scanFailed')) }
  }
}

async function unpack(lines, zoneId = null) {
  try {
    const { queued } = await prepacking.unpack(lines.map(line => line.id), zoneId)
    if (queued) $q.notify({ type: 'info', message: t('warehouse.packing.savedOffline'), position: 'top' })
  } catch (error) {
    $q.notify({ type: 'negative', message: translateScanError(t, error, t('common.saveFailed')), position: 'top' })
  }
}

function askPlace(line) {
  Object.assign(other, { open: true, line, zoneId: null })
}

onMounted(load)
</script>

<style scoped>
.unpack__place {
  font-weight: 600;
  margin-bottom: 4px;
}
.unpack__last {
  font-size: 1.3rem;
  font-weight: 600;
}
</style>

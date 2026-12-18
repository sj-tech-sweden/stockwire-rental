<template>
  <q-page class="scan-page q-pa-md">
    <div class="scan-shell">
      <q-card v-if="packingLink" class="ec-card q-pa-md q-mb-md packing-link-card">
        <div class="row items-center q-col-gutter-sm">
          <div class="col-12 col-md">
            <div class="text-subtitle1">
              <q-icon name="inventory_2" class="q-mr-xs" />{{ t('scan.packingLinkedTo', { job: packingLink.jobCode }) }}<span v-if="packingLink.mode === 'return'"> · {{ t('returns.checkInTitle') }}</span>
            </div>
            <div class="text-caption text-grey-6">{{ t('scan.packingLinkHint') }}</div>
          </div>
          <div class="col-auto row items-center q-gutter-sm">
            <q-toggle v-model="packingCompact" dense :label="t('scan.packingCompact')" />
            <q-btn flat dense color="primary" icon="swap_horiz" :label="t('scan.packingSwitchJob')" @click="packingPickerOpen = true" />
            <q-btn flat dense color="negative" icon="link_off" :label="t('scan.packingUnlink')" @click="unlinkPacking" />
          </div>
        </div>
        <div v-if="packingLink.mode !== 'return'" class="row items-center q-gutter-sm q-mt-sm">
          <span class="text-subtitle2">{{ t('warehouse.packing.lightsLabel') }}</span>
          <PickLightToggle :model-value="packing.lightCount" @update:model-value="packing.setLightCount" />
        </div>
        <PickList v-if="packingLink.mode !== 'return' && linkedPickList" :pick-list="linkedPickList" class="q-mt-sm" />
      </q-card>
      <q-card v-else-if="packing.activeSessions.length" class="ec-card q-pa-md q-mb-md packing-link-card">
        <div class="row items-center q-gutter-sm">
          <div class="col text-subtitle2">{{ t('scan.packingAvailable', { count: packing.activeSessions.length }) }}</div>
          <q-btn flat dense color="primary" icon="link" :label="t('scan.packingFollow')" @click="packingPickerOpen = true" />
        </div>
      </q-card>

      <q-dialog v-model="packingPickerOpen">
        <q-card class="ec-card" style="min-width: 320px">
          <q-card-section class="text-h6">{{ t('scan.packingPickTitle') }}</q-card-section>
          <q-card-section>
            <q-list>
              <q-item
                v-for="session in packing.activeSessions"
                :key="session.session_id"
                clickable
                @click="linkPackingSession(session); packingPickerOpen = false"
              >
                <q-item-section>
                  <q-item-label>{{ session.job_code }}<span v-if="session.mode === 'return'"> · {{ t('returns.checkInTitle') }}</span></q-item-label>
                  <q-item-label caption>{{ t('scan.packingSessionVersion', { version: session.version }) }}</q-item-label>
                </q-item-section>
                <q-item-section side>
                  <q-icon v-if="packingLink && packingLink.sessionId === session.session_id" name="check" color="positive" />
                </q-item-section>
              </q-item>
              <q-item v-if="!packing.activeSessions.length">
                <q-item-section class="ec-empty-state__text">{{ t('scan.packingNoSession') }}</q-item-section>
              </q-item>
            </q-list>
          </q-card-section>
          <q-card-actions align="right">
            <q-btn flat :label="t('scan.packingClose')" @click="packingPickerOpen = false" />
          </q-card-actions>
        </q-card>
      </q-dialog>

      <q-dialog v-model="ambiguousScanOpen">
        <q-card class="ec-card" style="min-width: 320px">
          <q-card-section class="text-h6">{{ t('scan.ambiguousCodeTitle') }}</q-card-section>
          <q-card-section class="q-pt-none text-body2">
            {{ t('scan.ambiguousCodeHint', { code: ambiguousScan?.code }) }}
          </q-card-section>
          <q-list separator>
            <q-item
              v-for="candidate in ambiguousScan?.candidates || []"
              :key="candidate.device_id"
              clickable
              @click="chooseScanCandidate(candidate)"
            >
              <q-item-section>
                <q-item-label>{{ candidate.asset_tag }}</q-item-label>
                <q-item-label caption>{{ candidate.product_name }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-item-label caption>{{ DEVICE_STATUS_LABEL_KEYS[candidate.status] ? t(DEVICE_STATUS_LABEL_KEYS[candidate.status]) : candidate.status }}</q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
          <q-card-actions align="right">
            <q-btn flat :label="t('common.cancel')" @click="ambiguousScan = null" />
          </q-card-actions>
        </q-card>
      </q-dialog>

      <q-card class="scanner-card q-pa-lg q-mb-md">
        <ScannerTarget
          class="q-mb-md"
          icon="qr_code_scanner"
          :title="t('scan.title')"
          :subtitle="t('scan.subtitle')"
          :feedback="scannerFeedback"
        />

        <div v-if="!packingCompact" class="row q-mb-md">
          <q-btn-toggle
            :model-value="scanActionGroup"
            toggle-color="primary"
            color="grey-8"
            text-color="grey-2"
            unelevated
            no-caps
            spread
            class="full-width"
            :options="scanActionGroupButtonsDisplay"
            @update:model-value="onScanGroupChanged"
          />
        </div>

        <div v-if="scanActionVariantButtons.length && !packingCompact" class="row q-gutter-sm q-mb-md justify-center">
          <q-btn-toggle
            :model-value="scanAction"
            toggle-color="primary"
            color="grey-9"
            text-color="grey-3"
            unelevated
            no-caps
            :options="scanActionVariantButtons"
            @update:model-value="onScanVariantChanged"
          />
        </div>

        <div class="row items-center justify-center q-gutter-xs q-mb-sm">
          <div class="text-caption text-grey-5">{{ t('scan.hotkeysHint') }}</div>
          <q-btn
            flat
            dense
            round
            size="sm"
            icon="help_outline"
            color="grey-5"
            @click="showShortcutHelp = true"
          >
            <q-tooltip>{{ t('scan.showKeyboardShortcuts') }}</q-tooltip>
          </q-btn>
        </div>

        <div v-if="scanAction === 'job_out' || scanAction === 'rental_job_out' || scanAction === 'job_in' || scanAction === 'rental_job_in'" class="q-mb-md">
          <div class="step-row">
            <div class="step-item" :class="activeJobCode ? 'step-done' : 'step-active'">
              <span class="step-dot">1</span>
              <span>{{ t('scan.selectJob') }}</span>
            </div>
            <div class="step-line" />
            <div class="step-item" :class="activeJobCode ? 'step-active' : 'step-pending'">
              <span class="step-dot">2</span>
              <span>{{ scanAction === 'rental_job_out' || scanAction === 'rental_job_in' ? t('scan.scanRental') : t('scan.scanDevice') }}</span>
            </div>
          </div>
        </div>

        <div v-if="scanAction === 'assign_component'" class="q-mb-md">
          <div class="step-row">
            <div class="step-item" :class="componentDestinationReady ? 'step-done' : 'step-active'">
              <span class="step-dot">1</span>
              <span>{{ t('scan.selectParentDevice') }}</span>
            </div>
            <div class="step-line" />
            <div class="step-item" :class="componentDestinationReady ? 'step-active' : 'step-pending'">
              <span class="step-dot">2</span>
              <span>{{ t('scan.scanDevices') }}</span>
            </div>
          </div>
        </div>

        <q-banner v-if="scanAction === 'assign_component' && componentDestinationReady" class="ec-banner ec-banner--info q-mb-md rounded-borders">
          {{ t('scan.componentDestinationReady', { device: componentDestinationLabel }) }}
          <q-btn flat dense no-caps class="q-ml-sm" :label="t('scan.changeDestination')" @click="clearComponentDestination" />
          <div class="text-caption q-mt-xs">{{ t('scan.step2ComponentHelp') }}</div>
        </q-banner>

        <q-banner v-if="scanAction === 'assign_component' && !componentDestinationReady" class="ec-banner ec-banner--warning q-mb-md rounded-borders" dense>
          {{ t('scan.step1RequiredComponent') }}
        </q-banner>

        <div v-if="scanAction === 'move'" class="q-mb-md">
          <div class="step-row">
            <div class="step-item" :class="moveDestinationReady ? 'step-done' : 'step-active'">
              <span class="step-dot">1</span>
              <span>{{ t('scan.selectOrScanDestination') }}</span>
            </div>
            <div class="step-line" />
            <div class="step-item" :class="moveDestinationReady ? 'step-active' : 'step-pending'">
              <span class="step-dot">2</span>
              <span>{{ t('scan.scanDevices') }}</span>
            </div>
          </div>
        </div>

        <q-banner v-if="scanAction === 'move' && moveDestinationReady" class="ec-banner ec-banner--info q-mb-md rounded-borders">
          {{ t('scan.destination') }}: {{ moveDestinationLabel }}
          <q-btn flat dense no-caps class="q-ml-sm" :label="t('scan.changeDestination')" @click="clearMoveDestination" />
          <div class="text-caption q-mt-xs">{{ t('scan.step2DestinationHelp') }}</div>
        </q-banner>

        <q-banner v-if="scanAction === 'move' && !moveDestinationReady" class="ec-banner ec-banner--warning q-mb-md rounded-borders" dense>
          {{ t('scan.step1RequiredMove') }}
        </q-banner>

        <q-banner v-if="(scanAction === 'job_out' || scanAction === 'rental_job_out' || scanAction === 'job_in' || scanAction === 'rental_job_in') && activeJobCode" class="ec-banner ec-banner--success q-mb-md rounded-borders">
          {{ t('scan.jobSelected') }}: {{ activeJobCode }}
          <span v-if="activeJobId"> (#{{ activeJobId }})</span>
          <q-btn flat dense no-caps class="q-ml-sm" :label="t('scan.change')" @click="clearActiveJob" />
        </q-banner>

        <q-banner v-if="scanAction === 'job_in' && globalCheckin" class="ec-banner ec-banner--info q-mb-md rounded-borders" dense>
          {{ t('scan.step2ScanAndSubmit', { item: t('scan.device').toLowerCase(), submit: scanSubmitLabel }) }}
        </q-banner>

        <q-banner v-if="(scanAction === 'job_out' || scanAction === 'rental_job_out' || scanAction === 'job_in' || scanAction === 'rental_job_in') && activeJobCode" class="ec-banner ec-banner--info q-mb-md rounded-borders" dense>
          {{ t('scan.step2ScanAndSubmit', { item: scanAction === 'rental_job_out' ? t('scan.rental').toLowerCase() : t('scan.device').toLowerCase(), submit: scanSubmitLabel }) }}
        </q-banner>

        <div class="row q-col-gutter-sm q-mb-sm items-end">
          <div class="col-12 col-md-4" v-if="scanAction === 'assign_component'">
            <q-select
              v-model="scanComponentDeviceId"
              :options="componentParentSelectOptions"
              :label="t('scan.orSelectParentDevice')"
              outlined
              dense
              clearable
              emit-value
              map-options
            />
          </div>
          <div class="col-12 col-md-4" v-if="(scanAction === 'job_out' || scanAction === 'rental_job_out') && !activeJobCode">
            <q-select
              v-model="scanJobId"
              :options="openJobSelectOptions"
              data-tour="scan-job-select"
              :label="t('scan.selectJob')"
              outlined
              dense
              clearable
              emit-value
              map-options
              use-input
              input-debounce="300"
            />
          </div>
          <div class="col-12 col-md-4" v-if="scanAction === 'job_in' && !globalCheckin && !activeJobCode">
            <q-select
              v-model="scanJobId"
              :options="intakeJobSelectOptions"
              :label="t('scan.selectJobWithCheckedOutDevices')"
              outlined
              dense
              clearable
              emit-value
              map-options
              use-input
              input-debounce="300"
            />
          </div>
          <div class="col-12 col-md-4" v-if="scanAction === 'job_in'">
            <q-toggle
              v-model="globalCheckin"
              :label="t('scan.globalCheckInNoJob')"
              color="primary"
              class="q-mb-sm"
              @update:model-value="onGlobalCheckinChanged"
            />
            <q-toggle
              v-model="scanToLocationMode"
              :label="t('scan.scanToLocationMode')"
              class="q-mb-sm"
            />
          </div>
          <div class="col-12 col-md-4" v-if="scanAction === 'rental_job_in' && !activeJobCode">
            <q-select
              v-model="scanJobId"
              :options="jobSelectOptions"
              :label="t('scan.selectJob')"
              outlined
              dense
              clearable
              emit-value
              map-options
              use-input
              input-debounce="300"
            />
          </div>
        </div>

        <div class="row q-gutter-sm q-mb-md justify-center">
          <q-btn-toggle
            v-model="inputMode"
            toggle-color="primary"
            color="grey-9"
            text-color="grey-3"
            unelevated
            no-caps
            :options="inputModeButtons"
            @update:model-value="onInputModeChanged"
          />
        </div>

        <div v-if="inputMode === 'camera'" class="camera-wrap q-mb-md">
          <video ref="videoRef" class="camera-video" playsinline muted />
          <div v-if="cameraError" class="camera-overlay text-negative">{{ cameraError }}</div>
          <div v-else-if="!cameraRunning" class="camera-overlay text-grey-4">{{ t('scan.startingCamera') }}</div>
        </div>

        <div v-if="inputMode === 'nfc'" class="nfc-wrap q-mb-md text-center">
          <q-icon name="nfc" size="44px" :color="nfcRunning ? 'primary' : 'grey-5'" />
          <div class="text-caption q-mt-sm" :class="nfcRunning ? 'text-primary' : 'text-grey-5'">
            {{ nfcRunning ? t('scan.nfcReady') : nfcError || t('scan.startingNfc') }}
          </div>
        </div>

        <q-form @submit.prevent="runScanAction">
          <div class="row q-col-gutter-sm items-end">
            <div class="col-12 col-md-10">
              <q-input
                ref="scanCodeInputRef"
                v-model="scanCode"
                :label="t('scan.scanCode')"
                data-tour="scan-code"
                outlined
                dense
                :placeholder="scanCodePlaceholder"
                @keyup.enter="runScanAction"
              />
            </div>
            <div class="col-12 col-md-2">
              <q-btn color="primary" unelevated icon="qr_code_scanner" :label="scanSubmitLabel" type="submit" :loading="saving" class="full-width scan-submit-btn" />
            </div>
          </div>
        </q-form>

        <div v-if="canShowMaintenanceActions" class="q-mt-md">
          <div class="row q-gutter-sm q-mb-sm">
            <div class="col-12 col-sm-auto">
              <q-select
                v-model="scanMaintenanceType"
                :options="maintenanceTypeOptions"
                :label="t('scan.maintenanceType')"
                emit-value
                map-options
                outlined
                dense
                style="min-width: 180px"
              />
            </div>
          </div>
          <div class="row q-gutter-sm">
            <q-btn
              color="primary"
              unelevated
              icon="build_circle"
              :label="t('scan.markNeedsMaintenance')"
              :loading="saving"
              @click="scheduleMaintenanceFromLookup"
            />
            <q-btn
              color="warning"
              unelevated
              icon="warning"
              :label="t('scan.markAsDefective')"
              :loading="saving"
              @click="defectDialogOpen = true"
            />
          </div>
        </div>

        <q-card v-if="scanAction === 'lookup' && lastLookupResult" flat bordered class="q-mt-md lookup-details-card">
          <q-card-section>
            <div class="row items-center q-mb-sm">
              <q-img
                v-if="lookupProductImageUrl"
                :src="lookupProductImageUrl"
                style="width: 56px; height: 56px; border-radius: 6px"
                fit="cover"
                class="q-mr-sm"
              >
                <template #error>
                  <div class="absolute-full flex flex-center bg-grey-3">
                    <q-icon name="broken_image" color="grey-6" size="18px" />
                  </div>
                </template>
              </q-img>
              <div class="col">
                <div class="text-subtitle1">{{ t('scan.lookupDetails') }}</div>
                <div v-if="lastLookupResult.device_details?.asset_tag" class="text-h6 text-weight-bold">
                  {{ lastLookupResult.device_details.asset_tag }}
                </div>
                <div v-if="lastLookupResult.product_details?.name" class="text-caption text-grey-4">
                  {{ lastLookupResult.product_details.name }}
                </div>
              </div>
              <div class="col-auto row q-gutter-xs">
                <q-btn
                  v-if="lastLookupResult.zone_id || lastLookupResult.device_details?.location_zone_name"
                  color="primary" icon="place" unelevated no-caps size="sm"
                  :label="t('inventory.deviceDialog.locateOnMap')"
                  @click="lookupDeviceId && openScanLookupLocateMap(lastLookupResult)"
                />
                <q-btn
                  v-if="lastLookupResult.device_id && warehouseLedsStore.zoneHasLed(lastLookupResult.zone_id)"
                  color="orange" icon="lightbulb" unelevated no-caps size="sm"
                  :label="t('warehouseLeds.actions.locate')"
                  @click="lookupLocateLed(lastLookupResult.device_id)"
                />
              </div>
            </div>

            <div v-if="lastLookupResult.device_details" class="row q-col-gutter-xs q-mb-sm">
              <div class="col-auto">
                <q-badge :color="lastLookupResult.device_details.status === 'available' ? 'positive' : lastLookupResult.device_details.status === 'on_rent' ? 'info' : 'grey'" :label="lastLookupResult.device_details.status || '-'" />
              </div>
              <div class="col-auto">
                <q-badge color="grey-7" :label="lastLookupResult.device_details.condition || '-'" />
              </div>
              <div v-if="lastLookupResult.device_details.location_zone_name" class="col-auto">
                <q-badge color="primary" icon="place" :label="lastLookupResult.device_details.location_zone_name" />
              </div>
            </div>

            <q-separator class="q-my-sm" />

            <div v-if="lookupDeviceEntries.length" class="q-mb-sm">
              <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.device') }}</div>
              <div v-for="entry in lookupDeviceEntries" :key="`device-${entry.key}`" class="lookup-row">
                <span class="lookup-label">{{ entry.label }}</span>
                <span class="lookup-value">{{ formatLookupValue(entry.value) }}</span>
              </div>
            </div>

            <div v-if="lookupProductEntries.length" class="q-mb-sm">
              <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.product') }}</div>
              <div v-for="entry in lookupProductEntries" :key="`product-${entry.key}`" class="lookup-row">
                <span class="lookup-label">{{ entry.label }}</span>
                <span class="lookup-value">{{ formatLookupValue(entry.value) }}</span>
              </div>
            </div>

            <div v-if="lookupLocationEntries.length" class="q-mb-sm">
              <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.location') }}</div>
              <div v-for="entry in lookupLocationEntries" :key="`location-${entry.key}`" class="lookup-row">
                <span class="lookup-label">{{ entry.label }}</span>
                <span class="lookup-value">{{ formatLookupValue(entry.value) }}</span>
              </div>
            </div>

            <div v-if="lookupMaintenanceEntries.length">
              <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.maintenanceHistory') }}</div>
              <div
                v-for="item in lookupMaintenanceEntries"
                :key="`maintenance-${item.id}`"
                class="lookup-maintenance-item"
              >
                <span>#{{ item.id }} {{ item.maintenance_type }} - {{ item.status }}</span>
                <span>{{ formatLookupValue(item.scheduled_date || item.completed_date || item.created_at) }}</span>
              </div>
            </div>
            <div v-else>
              <div class="text-caption text-grey-4 q-mb-xs">{{ t('scan.maintenanceHistory') }}</div>
              <div class="text-grey-5">{{ t('scan.noMaintenanceRecords') }}</div>
            </div>
          </q-card-section>
        </q-card>

        <LocateDeviceMapDialog v-model="lookupMapOpen" :device-id="lookupMapDeviceId" :highlight-duration="30" />

        <q-banner v-if="scanResultMessage" class="q-mt-md rounded-borders" :class="scanResultSuccess ? 'ec-banner ec-banner--success' : 'ec-banner ec-banner--danger'" dense>
          {{ scanResultMessage }}
        </q-banner>

        <q-card v-if="scanAction === 'move'" flat bordered class="q-mt-md recent-moves-card">
          <q-card-section class="q-pb-sm">
            <div class="row items-center">
              <div class="text-subtitle2 col">{{ t('scan.recentlyMovedLastFive') }}</div>
              <q-btn
                v-if="recentMovedDevices.length"
                flat
                dense
                no-caps
                icon="clear_all"
                :label="t('scan.clear')"
                @click="recentMovedDevices = []"
              />
            </div>
            <div class="text-caption recent-moves-help">{{ t('scan.recentMovesHelp') }}</div>
          </q-card-section>
          <q-list dense separator>
            <q-item v-for="item in recentMovedDevices" :key="item.id">
              <q-item-section>
                <q-item-label>
                  <span class="text-weight-medium">{{ item.asset_tag }}</span>
                  <span v-if="item.product_name"> · {{ item.product_name }}</span>
                </q-item-label>
                <q-item-label caption>
                  {{ item.destination }} · {{ formatScanTime(item.moved_at) }}
                </q-item-label>
                <q-item-label caption>{{ item.message }}</q-item-label>
              </q-item-section>
            </q-item>
            <q-item v-if="!recentMovedDevices.length" class="q-pa-md">
              <q-item-section class="ec-empty-state">
                <div class="ec-empty-state__text">{{ t('scan.noMovesYet') }}</div>
              </q-item-section>
            </q-item>
          </q-list>
        </q-card>

        <q-card v-if="scanAction === 'assign_component'" flat bordered class="q-mt-md recent-moves-card">
          <q-card-section class="q-pb-sm">
            <div class="row items-center">
              <div class="text-subtitle2 col">{{ t('scan.recentlyMovedLastFive') }}</div>
              <q-btn v-if="recentMovedDevices.length" flat dense no-caps icon="clear_all" :label="t('scan.clear')" @click="recentMovedDevices = []" />
            </div>
            <div class="text-caption recent-moves-help">{{ t('scan.recentMovesHelp') }}</div>
          </q-card-section>
          <q-list dense separator>
            <q-item v-for="item in recentMovedDevices" :key="item.id">
              <q-item-section>
                <q-item-label>
                  <span class="text-weight-medium">{{ item.asset_tag }}</span>
                  <span v-if="item.product_name"> · {{ item.product_name }}</span>
                </q-item-label>
                <q-item-label caption>
                  {{ item.destination }} · {{ formatScanTime(item.moved_at) }}
                </q-item-label>
                <q-item-label caption>{{ item.message }}</q-item-label>
              </q-item-section>
            </q-item>
            <q-item v-if="!recentMovedDevices.length" class="q-pa-md">
              <q-item-section class="ec-empty-state">
                <div class="ec-empty-state__text">{{ t('scan.noMovesYet') }}</div>
              </q-item-section>
            </q-item>
          </q-list>
        </q-card>
      </q-card>

      <q-card class="ec-card q-pa-md" v-if="activeWorkflowJob && !packingCompact">
        <div class="row items-start justify-between q-col-gutter-sm q-mb-sm">
          <div class="col-12 col-md">
            <div class="text-subtitle1">
              {{ (scanAction === 'job_in' || scanAction === 'rental_job_in') ? t('scan.checkInReturnList') : t('scan.checkOutPickList') }} {{ t('scan.forJob', { jobCode: activeWorkflowJob.job_code }) }}
            </div>
            <div v-if="activeWorkflowJob.description" class="text-caption text-grey-6 q-mt-xs">
              {{ activeWorkflowJob.description }}
            </div>
          </div>
          <div class="col-12 col-md-auto">
            <div class="row q-gutter-xs justify-end">
              <q-btn
                flat
                dense
                no-caps
                color="primary"
                icon="shopping_cart_checkout"
                :label="t('scan.scanOutJob')"
                :to="scanJobLink(RENTAL_SCAN_ACTIONS.includes(scanAction) ? 'rental_job_out' : 'job_out', activeWorkflowJob)"
              />
              <q-btn
                flat
                dense
                no-caps
                color="primary"
                icon="assignment_return"
                :label="t('scan.scanInJob')"
                :to="scanJobLink(RENTAL_SCAN_ACTIONS.includes(scanAction) ? 'rental_job_in' : 'job_in', activeWorkflowJob)"
              />
            </div>
          </div>
        </div>
        <div class="row q-col-gutter-sm q-mb-md">
          <div class="col-12 col-md-3">
            <q-badge color="primary" text-color="white" :label="`${t('jobs.status')}: ${activeWorkflowJob.status || '-'}`" />
          </div>
          <div class="col-12 col-md-3 text-caption">
            {{ t('jobs.customerLabel') }}: {{ activeWorkflowJob.company_name || t('jobs.unassigned') }}
          </div>
          <div class="col-12 col-md-3 text-caption">
            {{ t('jobs.venueLabel') }}: {{ activeWorkflowJob.venue_name || t('jobs.unassigned') }}
          </div>
          <div class="col-12 col-md-3 text-caption">
            {{ activeWorkflowJob.start_date || '-' }} → {{ activeWorkflowJob.end_date || '-' }}
          </div>
        </div>
        <div class="q-mb-md">
          <div class="row items-center justify-between q-mb-xs">
            <div class="text-caption text-grey-7">
              {{ t(workflowProgressSummaryKey, { packed: workflowSummary.totalPacked, required: workflowSummary.totalRequired, percent: workflowSummary.percent }) }}
            </div>
            <div class="text-caption text-grey-7">
              {{ t('scan.finishedProductsCount', { count: workflowSummary.completedCount, total: workflowSummary.totalCount }) }}
            </div>
          </div>
          <q-linear-progress rounded size="12px" color="positive" track-color="grey-4" :value="workflowSummary.percent / 100" />
        </div>
        <PickList v-if="scanAction === 'job_out' && workflowPickList" :pick-list="workflowPickList" class="q-mb-md" />
        <div v-if="scanAction === 'job_out' || scanAction === 'rental_job_out'" class="row q-gutter-sm q-mb-sm">
          <q-btn v-if="warehouseLedsStore.hasLeds" color="orange" icon="lightbulb" :label="t('warehouseLeds.actions.highlight')" unelevated no-caps size="sm" @click="highlightJobBins" />
          <q-btn color="grey-7" icon="clear_all" :label="t('warehouseLeds.clearAll')" unelevated no-caps size="sm" @click="clearWarehouseLeds" />
        </div>
        <div class="text-caption text-grey-5 q-mb-sm">
          {{ t(workflowHelpKey) }}
        </div>
        <div class="row items-center q-gutter-sm q-mb-sm">
          <q-select
            v-model="workflowSortMode"
            :options="workflowSortOptions"
            :label="t('scan.sortBy')"
            outlined dense emit-value map-options
            class="col-auto"
            style="min-width: 180px"
          />
          <q-toggle v-model="groupByParent" :label="t('scan.groupByParent')" color="primary" dense />
        </div>
        <div v-if="workflowCaseSuggestions.length" class="q-mb-md">
          <div class="text-caption text-grey-7">{{ t('warehouse.packing.suggestedCases') }}</div>
          <div class="text-caption text-grey-5 q-mb-xs">{{ t('scan.suggestedCasesHint') }}</div>
          <q-list bordered separator class="rounded-borders">
            <q-item v-for="item in workflowCaseSuggestions" :key="`case-${item.deviceId}`">
              <q-item-section avatar>
                <q-icon name="inventory_2" color="info" />
              </q-item-section>
              <q-item-section>
                <q-item-label>{{ item.name }} · {{ item.assetTag }}</q-item-label>
                <q-item-label v-if="item.location" caption class="text-primary">
                  <q-icon name="place" size="12px" class="q-mr-xs" />{{ item.location }}
                </q-item-label>
                <q-item-label v-for="(line, index) in item.lines" :key="index" caption>{{ line }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-badge v-if="item.done" color="positive" :label="t('warehouse.packing.done')" />
                <q-badge v-else-if="!item.available" color="grey-7" :label="item.statusLabel" class="q-mb-xs" />
                <q-btn
                  v-if="!item.done"
                  color="primary"
                  unelevated
                  no-caps
                  dense
                  icon="add_circle"
                  :label="t('scan.scanOutCase')"
                  :disable="!item.available || saving || workflowActionLoadingProductId !== null"
                  :loading="caseScanLoadingDeviceId === item.deviceId"
                  @click="scanOutSuggestedCase(item)"
                />
              </q-item-section>
            </q-item>
          </q-list>
        </div>
        <div v-if="pendingInspectionRequirements.length" class="q-mb-md">
          <div class="text-caption text-grey-7 q-mb-xs">{{ t('scan.inspectionItems') }}</div>
          <q-list bordered separator class="rounded-borders">
            <q-item v-for="row in pendingInspectionRequirements" :key="`insp-${row.product_id}`">
              <q-item-section avatar>
                <q-badge color="warning" text-color="white" :label="t('jobs.inspection')" />
              </q-item-section>
              <q-item-section>
                <q-item-label>{{ row.product_name }}</q-item-label>
                <q-item-label caption>{{ t('scan.remainingCount', { count: row.remaining }) }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-badge :color="row.remaining > 0 ? 'amber-7' : 'green-8'" text-color="black" :label="`${row.quantity_picked}/${row.quantity_required}`" />
              </q-item-section>
            </q-item>
          </q-list>
        </div>

        <q-table
          :rows="sortedPendingScannableRequirements"
          :columns="workflowColumns"
          row-key="product_id"
          flat
          bordered
          dense
          :grid="compactGrid"
          :hide-header="compactGrid"
          :pagination="{ rowsPerPage: 50 }"
          :rows-per-page-options="[30, 50, 100]"
          :no-data-label="workflowSummary.totalCount ? t(workflowAllDoneKey) : t('scan.noWorkflowRequirements')"
        >
          <template #item="props">
            <div class="q-pa-xs col-12 col-sm-6 col-md-4">
              <q-card flat bordered class="scan-workflow-card">
                <q-card-section class="q-pb-sm">
                  <div class="row items-center">
                    <div class="col text-subtitle2">{{ props.row.product_name }}</div>
                    <div class="col-auto">
                      <q-badge v-if="props.row.is_scannable" color="positive" text-color="white" label="Scan" class="q-mr-xs" />
                      <q-badge v-else color="warning" text-color="white" :label="t('jobs.inspection')" class="q-mr-xs" />
                      <q-btn flat dense round color="primary" icon="place" size="sm" @click="openWorkflowProductLocationMap(props.row)">
                        <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                      </q-btn>
                      <q-btn v-if="warehouseLedsStore.hasLeds" flat dense round color="orange" icon="lightbulb" size="sm" @click="highlightJobBins">
                        <q-tooltip>{{ t('warehouseLeds.actions.highlight') }} bins</q-tooltip>
                      </q-btn>
                    </div>
                  </div>
                  <div
                    v-for="place in productLocations(props.row.product_id)"
                    :key="place.key"
                    class="text-caption text-primary"
                  >
                    <q-icon name="place" size="12px" class="q-mr-xs" />{{ place.label }}
                    <span v-if="productLocationCount(props.row.product_id) > 1" class="text-weight-bold"> ×{{ place.count }}</span>
                  </div>
                </q-card-section>
                <q-card-section class="q-pt-none">
                  <div class="row q-col-gutter-xs">
                    <div class="col-6">
                      <q-badge color="grey-8" text-color="white" :label="t('scan.requiredCount', { count: props.row.quantity_required })" />
                    </div>
                    <div class="col-6">
                      <q-badge color="blue-8" text-color="white" :label="t(workflowIntakeMode ? 'scan.checkedInCount' : 'scan.pickedCount', { count: props.row.quantity_picked })" />
                    </div>
                    <div class="col-6">
                      <q-badge color="info" text-color="white" :label="t('scan.checkedOutCount', { count: props.row.checked_out })" />
                    </div>
                    <div class="col-6">
                      <q-badge :color="props.row.remaining > 0 ? 'amber-7' : 'green-8'" text-color="black" :label="t('scan.remainingCount', { count: props.row.remaining })" />
                    </div>
                    <div class="col-12">
                      <q-badge :color="props.row.available > 0 ? 'primary' : 'grey-7'" text-color="white" :label="t('scan.availableInStoreCount', { count: props.row.available })" />
                      <CaseSuggestionChip :job-id="activeJobId || 0" :product-id="props.row.product_id" />
                    </div>
                    <div class="col-12">
                      <div class="text-caption text-grey-7 q-mb-xs">
                        {{ t(workflowProductProgressKey, workflowRowProgress(props.row)) }}
                      </div>
                      <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="workflowRowProgress(props.row).percent / 100" />
                    </div>
                    <div v-if="productInspectionChildrenByParent.get(props.row.product_id)?.length" class="col-12">
                      <q-separator class="q-my-xs" />
                      <div class="text-caption text-grey-6 q-mb-xs">{{ t('scan.includes') }}</div>
                      <div v-for="child in productInspectionChildrenByParent.get(props.row.product_id)" :key="`child-${child.product_id}`" class="row items-center q-gutter-xs q-mb-xs">
                        <q-badge color="warning" text-color="white" :label="t('jobs.inspection')" />
                        <span class="text-caption">{{ child.name }}</span>
                        <span class="text-caption text-grey-6">×{{ child.quantity }}</span>
                      </div>
                    </div>
                    <div v-if="showWorkflowDeviceSelector(props.row)" class="col-12">
                      <q-select
                        :model-value="workflowDeviceSelections[props.row.product_id] || null"
                        :options="workflowDeviceOptions(props.row)"
                        :label="t('scan.selectDeviceToAdd')"
                        outlined
                        dense
                        clearable
                        emit-value
                        map-options
                        @update:model-value="value => updateWorkflowDeviceSelection(props.row.product_id, value)"
                      />
                    </div>
                    <div v-if="showWorkflowDeviceSelector(props.row)" class="col-12">
                      <q-btn
                        color="primary"
                        unelevated
                        no-caps
                        icon="add_circle"
                        :label="scanAction === 'job_in' ? t('scan.scanInSelectedDevice') : t('scan.addSelectedDevice')"
:disable="workflowActionLoadingProductId !== null || !workflowDeviceSelections[props.row.product_id] || (scanToLocationMode && pendingLocationForDevice)"
                        :loading="workflowActionLoadingProductId === props.row.product_id"
                        @click="scanSelectedWorkflowDevice(props.row)"
                      />
                    </div>
                  </div>
                </q-card-section>
              </q-card>
            </div>
          </template>
          <template #body-cell-product="props">
            <q-td :props="props">
              <div class="text-weight-medium">
                {{ props.row.product_name }}
                <CaseSuggestionChip :job-id="activeJobId || 0" :product-id="props.row.product_id" />
              </div>
              <div v-if="productInspectionChildrenByParent.get(props.row.product_id)?.length" class="text-caption text-grey-6 q-mt-xs">
                <span>{{ t('scan.includes') }}: </span>
                <span v-for="(child, idx) in productInspectionChildrenByParent.get(props.row.product_id)" :key="`child-${child.product_id}`">
                  <q-badge color="warning" text-color="white" :label="t('jobs.inspection')" class="q-mr-xs" style="font-size:9px" />
                  {{ child.name }} ({{ child.quantity }})<span v-if="idx < productInspectionChildrenByParent.get(props.row.product_id).length - 1">, </span>
                </span>
              </div>
            </q-td>
          </template>
          <template #body-cell-progress="props">
            <q-td :props="props">
              <div class="text-caption q-mb-xs">
                {{ t(workflowProductProgressKey, workflowRowProgress(props.row)) }}
              </div>
              <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="workflowRowProgress(props.row).percent / 100" />
            </q-td>
          </template>
          <template #body-cell-location="props">
            <q-td :props="props">
              <div v-if="productLocationCount(props.row.product_id)" class="row items-center no-wrap">
                <div class="column">
                  <span v-for="place in productLocations(props.row.product_id)" :key="place.key" class="text-caption">
                    {{ place.label }}<span v-if="productLocationCount(props.row.product_id) > 1" class="text-weight-bold"> ×{{ place.count }}</span>
                  </span>
                </div>
                <q-btn flat dense round color="primary" icon="place" size="xs" class="q-ml-xs" @click="openWorkflowProductLocationMap(props.row)">
                  <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                </q-btn>
                <q-btn v-if="warehouseLedsStore.hasLeds" flat dense round color="orange" icon="lightbulb" size="xs" class="q-ml-xs" @click="highlightJobBins">
                  <q-tooltip>{{ t('warehouseLeds.actions.highlight') }} bins</q-tooltip>
                </q-btn>
              </div>
              <span v-else class="text-grey-5">-</span>
            </q-td>
          </template>
          <template #body-cell-checked_out="props">
            <q-td :props="props">
              <q-badge :color="props.value > 0 ? 'info' : 'grey-7'" :label="String(props.value)" />
            </q-td>
          </template>
          <template #body-cell-remaining="props">
            <q-td :props="props">
              <q-badge
                :color="props.value > 0 ? 'amber-7' : 'green-8'"
                text-color="black"
                :label="String(props.value)"
              />
            </q-td>
          </template>
          <template #body-cell-available="props">
            <q-td :props="props">
              <q-badge :color="props.value > 0 ? 'primary' : 'grey-7'" :label="String(props.value)" />
            </q-td>
          </template>
          <template #body-cell-add_device="props">
            <q-td :props="props">
              <div v-if="showWorkflowDeviceSelector(props.row)" class="workflow-device-picker">
                  <q-select
                    :model-value="workflowDeviceSelections[props.row.product_id] || null"
                    :options="workflowDeviceOptions(props.row)"
                    :label="t('scan.selectDeviceToAdd')"
                    outlined
                    dense
                    clearable
                    emit-value
                    map-options
                    @update:model-value="value => updateWorkflowDeviceSelection(props.row.product_id, value)"
                  />
                  <q-btn
                    color="primary"
                    unelevated
                    no-caps
                    icon="add_circle"
                    :label="$q.screen.gt.md ? (scanAction === 'job_in' ? t('scan.scanInSelectedDevice') : t('scan.addSelectedDevice')) : undefined"
                    :aria-label="scanAction === 'job_in' ? t('scan.scanInSelectedDevice') : t('scan.addSelectedDevice')"
                    :disable="workflowActionLoadingProductId !== null || !workflowDeviceSelections[props.row.product_id] || (scanToLocationMode && pendingLocationForDevice)"
                    :loading="workflowActionLoadingProductId === props.row.product_id"
                    @click="scanSelectedWorkflowDevice(props.row)"
                  >
                    <q-tooltip v-if="!$q.screen.gt.md">{{ scanAction === 'job_in' ? t('scan.scanInSelectedDevice') : t('scan.addSelectedDevice') }}</q-tooltip>
                  </q-btn>
              </div>
            </q-td>
          </template>
        </q-table>

        <div v-if="completedWorkflowRequirements.length" class="q-mt-md">
          <div class="text-subtitle2 q-mb-sm">{{ t('scan.finishedProducts') }}</div>
          <q-list bordered separator class="rounded-borders">
            <q-item v-for="row in completedWorkflowRequirements" :key="`completed-${row.product_id}`">
              <q-item-section>
                <q-item-label class="text-weight-medium">{{ row.product_name }}</q-item-label>
                <q-item-label caption>
                  {{ t(workflowProductProgressKey, workflowRowProgress(row)) }} · {{ t('scan.checkedOutCount', { count: row.checked_out }) }}
                </q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-badge color="positive" text-color="white" :label="t(workflowDoneBadgeKey)" />
              </q-item-section>
            </q-item>
          </q-list>
        </div>
      </q-card>

      <q-card class="ec-card q-pa-md" v-if="scanAction === 'job_in'">
        <div class="text-subtitle1 q-mb-sm">{{ t('scan.currentlyCheckedOutDevices', { count: checkedOutDeviceRows.length }) }}</div>
        <div v-if="globalCheckin && globalCheckinProgress" class="q-mb-md">
          <div class="row items-center justify-between q-mb-xs">
            <div class="text-caption text-grey-7">
              {{ t('scan.checkedInProgressSummary', { packed: globalCheckinProgress.checkedIn, required: globalCheckinProgress.total, percent: globalCheckinProgress.percent }) }}
            </div>
            <div class="text-caption text-grey-7">
              {{ t('scan.devicesRemainingCount', { count: globalCheckinProgress.remaining }) }}
            </div>
          </div>
          <q-linear-progress rounded size="12px" color="positive" track-color="grey-4" :value="globalCheckinProgress.percent / 100" />
        </div>
        <q-banner v-if="scanToLocationMode && pendingLocationForDevice" dense rounded class="ec-banner ec-banner--warning q-mb-sm">
          {{ t('scan.awaitingLocationScan', { assetTag: pendingLocationForDevice.assetTag }) }}
          <template #action>
            <q-btn flat dense :label="t('scan.skipLocationScan')" @click="pendingLocationForDevice = null" />
          </template>
        </q-banner>
        <div v-if="globalCheckin">
          <div v-if="!globalCheckinRequirements.length" class="text-grey-5 text-caption q-pa-md text-center">
            {{ t('scan.noDevicesCurrentlyCheckedOut') }}
          </div>
          <div v-if="isTightScreen" class="checked-out-grid">
            <q-card v-for="req in globalCheckinRequirements" :key="req.product_id" flat bordered class="checked-out-card">
              <q-card-section class="q-pb-sm">
                <div class="row items-center">
                  <div class="col text-subtitle2">{{ req.product_name }}</div>
                  <div class="col-auto">
                    <q-btn flat dense round color="primary" icon="place" size="sm" @click="openGlobalCheckinProductLocationMap(req)">
                      <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                    </q-btn>
                    <q-btn v-if="warehouseLedsStore.hasLeds" flat dense round color="orange" icon="lightbulb" size="sm" @click="highlightJobBins">
                      <q-tooltip>{{ t('warehouseLeds.actions.highlight') }} bins</q-tooltip>
                    </q-btn>
                  </div>
                </div>
                <div v-if="productZonePath(req.product_id)" class="text-caption text-primary">
                  <q-icon name="place" size="12px" class="q-mr-xs" />{{ productZonePath(req.product_id) }}
                </div>
              </q-card-section>
              <q-card-section class="q-pt-none">
                <div class="row q-col-gutter-xs">
                  <div class="col-6">
                    <q-badge color="grey-8" text-color="white" :label="t('scan.totalCount', { count: req.total })" />
                  </div>
                  <div class="col-6">
                    <q-badge color="blue-8" text-color="white" :label="t('scan.checkedInCount', { count: req.checked_in })" />
                  </div>
                  <div class="col-6">
                    <q-badge :color="req.remaining > 0 ? 'amber-7' : 'green-8'" text-color="black" :label="t('scan.remainingCount', { count: req.remaining })" />
                  </div>
                  <div class="col-12">
                    <div class="text-caption text-grey-7 q-mb-xs">
                      {{ t('scan.productCheckedInProgress', { packed: req.checked_in, required: req.total, percent: req.percent }) }}
                    </div>
                    <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="req.percent / 100" />
                  </div>
                </div>
              </q-card-section>
              <q-card-section class="q-pt-none">
                <div class="text-caption text-grey-6 q-mb-xs">{{ t('scan.checkedOutDevices') }}</div>
                <div v-for="device in checkedOutDeviceRows.filter(r => r.product_id === req.product_id)" :key="device.id" class="row items-center q-gutter-x-sm q-py-xs" style="border-top: 1px solid #eee">
                  <div class="col">
                    <div class="text-caption text-weight-medium">{{ device.asset_tag || t('scan.unknownAsset') }}</div>
                    <div class="text-caption text-grey-6">{{ device.location_name || '' }}</div>
                  </div>
                  <div class="col-auto">
                    <q-btn flat dense round color="primary" icon="place" size="xs" @click="openCheckedOutDeviceLocate(device)">
                      <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                    </q-btn>
                    <q-btn v-if="warehouseLedsStore.deviceHasLed(device)" flat dense round color="orange" icon="lightbulb" size="xs" @click="locateDeviceLed(device.id)">
                      <q-tooltip>{{ t('warehouseLeds.actions.locate') }}</q-tooltip>
                    </q-btn>
                  </div>
                </div>
                <div v-if="req.remaining > 0" class="q-mt-sm">
                  <q-select
                    :model-value="globalCheckinDeviceSelections[req.product_id] || null"
                    :options="globalCheckinDeviceOptionsForProduct(req.product_id)"
                    :label="t('scan.selectDeviceToAdd')"
                    outlined
                    dense
                    clearable
                    emit-value
                    map-options
                    @update:model-value="value => updateGlobalCheckinDeviceSelection(req.product_id, value)"
                  />
                  <q-btn
                    class="q-mt-xs"
                    color="primary"
                    unelevated
                    no-caps
                    icon="add_circle"
                    :label="t('scan.checkInSelectedDevice')"
                    :disable="checkInLoadingDeviceId !== null || !globalCheckinDeviceSelections[req.product_id] || (scanToLocationMode && pendingLocationForDevice)"
                    :loading="checkInLoadingDeviceId !== null"
                    @click="checkInSelectedGlobalDevice(req)"
                  />
                </div>
              </q-card-section>
            </q-card>
          </div>
          <q-table
            v-else
            :rows="globalCheckinRequirements"
            :columns="globalCheckinColumns"
            row-key="product_id"
            flat
            bordered
            dense
            :grid="compactGrid"
            :hide-header="compactGrid"
            :pagination="{ rowsPerPage: 50 }"
            :rows-per-page-options="[30, 50, 100]"
            :no-data-label="t('scan.noDevicesCurrentlyCheckedOut')"
          >
            <template #item="props">
              <div class="q-pa-xs col-12 col-sm-6 col-md-4">
                <q-card flat bordered class="checked-out-card">
                  <q-card-section class="q-pb-sm">
                    <div class="row items-center">
                      <div class="col text-subtitle2">{{ props.row.product_name }}</div>
                      <div class="col-auto">
                        <q-btn flat dense round color="primary" icon="place" size="sm" @click="openGlobalCheckinProductLocationMap(props.row)">
                          <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                        </q-btn>
                      </div>
                    </div>
                    <div v-if="productZonePath(props.row.product_id)" class="text-caption text-primary">
                      <q-icon name="place" size="12px" class="q-mr-xs" />{{ productZonePath(props.row.product_id) }}
                    </div>
                  </q-card-section>
                  <q-card-section class="q-pt-none">
                    <div class="row q-col-gutter-xs">
                      <div class="col-6">
                        <q-badge color="grey-8" text-color="white" :label="t('scan.totalCount', { count: props.row.total })" />
                      </div>
                      <div class="col-6">
                        <q-badge color="blue-8" text-color="white" :label="t('scan.checkedInCount', { count: props.row.checked_in })" />
                      </div>
                      <div class="col-6">
                        <q-badge :color="props.row.remaining > 0 ? 'amber-7' : 'green-8'" text-color="black" :label="t('scan.remainingCount', { count: props.row.remaining })" />
                      </div>
                      <div class="col-12">
                        <div class="text-caption text-grey-7 q-mb-xs">
                          {{ t('scan.productCheckedInProgress', { packed: props.row.checked_in, required: props.row.total, percent: props.row.percent }) }}
                        </div>
                        <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="props.row.percent / 100" />
                      </div>
                    </div>
                  </q-card-section>
                </q-card>
              </div>
            </template>
            <template #body-cell-progress="props">
              <q-td :props="props">
                <div class="text-caption q-mb-xs">
                  {{ t('scan.productCheckedInProgress', { packed: props.row.checked_in, required: props.row.total, percent: props.row.percent }) }}
                </div>
                <q-linear-progress rounded size="10px" color="positive" track-color="grey-4" :value="props.row.percent / 100" />
              </q-td>
            </template>
            <template #body-cell-location="props">
              <q-td :props="props">
                <div v-if="productZonePath(props.row.product_id)" class="row items-center no-wrap">
                  <span class="text-caption">{{ productZonePath(props.row.product_id) }}</span>
                  <q-btn flat dense round color="primary" icon="place" size="xs" class="q-ml-xs" @click="openGlobalCheckinProductLocationMap(props.row)">
                    <q-tooltip>{{ t('inventory.deviceDialog.locateOnMap') }}</q-tooltip>
                  </q-btn>
                </div>
                <span v-else class="text-grey-5">-</span>
              </q-td>
            </template>
            <template #body-cell-action="props">
              <q-td :props="props">
                <div v-if="props.row.remaining > 0" class="row q-col-gutter-xs items-center">
                  <div class="col-12">
                    <q-select
                      :model-value="globalCheckinDeviceSelections[props.row.product_id] || null"
                      :options="globalCheckinDeviceOptionsForProduct(props.row.product_id)"
                      :label="t('scan.selectDeviceToAdd')"
                      outlined
                      dense
                      clearable
                      emit-value
                      map-options
                      @update:model-value="value => updateGlobalCheckinDeviceSelection(props.row.product_id, value)"
                    />
                  </div>
                  <div class="col-12">
                    <q-btn
                      color="primary"
                      unelevated
                      no-caps
                      icon="add_circle"
                      :label="t('scan.checkInSelectedDevice')"
                      :disable="checkInLoadingDeviceId !== null || !globalCheckinDeviceSelections[props.row.product_id] || (scanToLocationMode && pendingLocationForDevice)"
                      :loading="checkInLoadingDeviceId !== null"
                      @click="checkInSelectedGlobalDevice(props.row)"
                    />
                  </div>
                </div>
                <q-badge v-else color="green-8" text-color="white" :label="t('scan.done')" />
              </q-td>
            </template>
          </q-table>
        </div>
      </q-card>

      <q-card class="ec-card q-pa-md" v-if="isRentalScanMode">
        <div class="text-subtitle1 q-mb-sm">{{ t('scan.rentalScanTimeline') }}</div>
        <div class="text-caption text-grey-6 q-mb-sm">{{ t('scan.rentalScanTimelineHelp') }}</div>
        <q-list dense separator>
          <q-item v-for="item in recentRentalAuditRows" :key="item.id">
            <q-item-section>
              <q-item-label>
                <q-badge class="q-mr-xs" :color="rentalActionColor(item.action)" text-color="white" :label="rentalActionLabel(item.action)" />
                {{ item.product_name || item.scan_code || t('scan.rental') }}
                <span v-if="item.job_code"> · {{ item.job_code }}</span>
              </q-item-label>
              <q-item-label caption>{{ translateScanMessage(item) }}</q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-item-label caption>{{ formatScanTime(item.created_at) }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-item v-if="!recentRentalAuditRows.length" class="q-pa-md">
            <q-item-section class="ec-empty-state">
              <div class="ec-empty-state__text">{{ t('scan.noRentalScansYet') }}</div>
            </q-item-section>
          </q-item>
        </q-list>
      </q-card>

      <ShortcutHelpDialog v-model="showShortcutHelp" />
      <BulkQuantityDialog
        v-model="bulkPrompt.open"
        v-bind="bulkPrompt.props"
        @submit="bulkPrompt.answer"
        @cancel="bulkPrompt.cancel"
      />

      <DefectReportDialog
        v-model="defectDialogOpen"
        :device-id="maintenanceTargetDeviceId"
      />
      <ProductLocationMapDialog
        v-model="productLocationMapOpen"
        :product="productLocationMapProduct"
      />
      <LocateDeviceMapDialog
        v-model="checkedOutLocateOpen"
        :device="checkedOutLocateDevice"
      />
    </div>
  </q-page>
</template>

<script setup>
import { deviceLocationEntry, groupProductLocations } from '../utils/scan-locations'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { api } from '../boot/axios'
import { DEVICE_STATUSES, useInventoryStore } from '../stores/inventory'
import { useJobsStore } from '../stores/jobs'
import { usePackingStore } from '../stores/packing'
import { useWarehouseLedsStore } from '../stores/warehouseLeds'
import { useCompactGrid } from '../composables/useCompactGrid'
import { useProductImage } from '../composables/useProductImage'
import { shouldSuppressDuplicateCameraScan } from '../utils/scan-camera'
import { createNfcReadQueue } from '../utils/scan-nfc'
import { jobDateRange, orderJobsForScanOut, readScanContext, restorableScanContext, writeScanContext } from '../utils/scan-jobs'
import { translateScanError as translateScanErrorFor, translateScanMessage as translateScanMessageFor } from '../utils/scan-messages'
import { findBulkProductByCode, needsBulkQuantity } from '../utils/bulk-stock'
import { isOnline } from '../services/offline/orbitSync'
import { useBulkQuantityPrompt } from '../composables/useBulkQuantityPrompt'
import BulkQuantityDialog from '../components/BulkQuantityDialog.vue'
import ScannerTarget from '../components/ScannerTarget.vue'
import ShortcutHelpDialog from '../components/ShortcutHelpDialog.vue'
import DefectReportDialog from '../components/DefectReportDialog.vue'
import ProductLocationMapDialog from '../components/ProductLocationMapDialog.vue'
import LocateDeviceMapDialog from '../components/LocateDeviceMapDialog.vue'
import CaseSuggestionChip from '../components/CaseSuggestionChip.vue'
import PickLightToggle from '../components/warehouse/PickLightToggle.vue'
import PickList from '../components/warehouse/PickList.vue'
import { useCaseSuggestionsStore } from '../stores/caseSuggestions'
import {
  buildScanJobLink,
  isWorkflowIntakeMode,
  normalizeWorkflowRequirement,
  resolveDeviceScanCode,
  splitWorkflowRequirements,
  summarizeWorkflowRequirements,
  workflowRequirementProgress,
} from '../utils/scan-workflow'

const store = useInventoryStore()
const jobsStore = useJobsStore()
const packing = usePackingStore()
const { prompt: bulkPrompt, ask: askBulkQuantity } = useBulkQuantityPrompt()
// Scan actions that take a quantity for a bulk (counted) product.
const BULK_SCAN_ACTIONS = ['job_out', 'job_in', 'move']
const warehouseLedsStore = useWarehouseLedsStore()
warehouseLedsStore.ensureLoaded()
const caseSuggestionsStore = useCaseSuggestionsStore()
const $q = useQuasar()
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const compactGrid = useCompactGrid(1024)
const saving = ref(false)

const scanAction = ref('lookup')
const scanCode = ref('')
const scanZoneId = ref(null)
const scanCaseDeviceId = ref(null)
const scanComponentDeviceId = ref(null)
const scanZoneCode = ref('')
const scanJobCode = ref('')
const scanJobId = ref(null)
const globalCheckin = ref(false)
const activeJobCode = ref('')
const PACKING_LINK_KEY = 'sw_packing_link'
const packingLink = ref(readPackingLink())
const linkedPickList = computed(() => (packingLink.value ? packing.pickLists[packingLink.value.jobId] || null : null))
let releasePickList = null
let releaseLinkedLights = null
function followLinkedPickList(link) {
  releasePickList?.()
  releaseLinkedLights?.()
  releasePickList = null
  releaseLinkedLights = null
  if (link && link.mode !== 'return') {
    releasePickList = packing.followPickList(link.jobId)
    releaseLinkedLights = packing.followLights(link.jobId)
  }
}
const packingCompact = ref(false)
const packingPickerOpen = ref(false)
const activeJobId = ref(null)

const scanResultMessage = ref('')
const scanResultSuccess = ref(false)
const scannerFeedback = ref(null) // { type, icon, label, sublabel, thumbnail } | null
const lastLookupCode = ref('')
const lastLookupResult = ref(null)
const { imageUrl: lookupProductImageUrl, fetchImage: fetchLookupProductImage, cleanup: clearLookupProductImage } = useProductImage()
const lastIntakeResult = ref(null)
const recentMovedDevices = ref([])
const workflowDeviceSelections = ref({})
const workflowActionLoadingProductId = ref(null)
const applyingRouteContext = ref(false)
const checkInLoadingDeviceId = ref(null)
const scanToLocationMode = ref(false)
const pendingLocationForDevice = ref(null) // { scanCode, assetTag, deviceId } | null
const globalCheckinInitialCount = ref(null)
const globalCheckinInitialByProduct = ref(null)
const globalCheckinDeviceSelections = ref({})

const inputMode = ref('keyboard')
const scanCodeInputRef = ref(null)
const videoRef = ref(null)
const cameraRunning = ref(false)
const cameraError = ref('')
let cameraStream = null
let cameraTimer = null
let cameraDetectInFlight = false
let lastCameraScanCode = ''
let lastCameraScanAt = 0
const CAMERA_REPEAT_SUPPRESSION_MS = 1800
const nfcRunning = ref(false)
const nfcError = ref('')
let nfcReader = null
let nfcAbort = null
const showShortcutHelp = ref(false)

const defectDialogOpen = ref(false)
const scanMaintenanceType = ref('inspection')
const scanIntervalMode = ref('calendar')
const scanIntervalValue = ref(null)

const supportsCamera = computed(() => {
  return typeof navigator !== 'undefined'
    && !!navigator.mediaDevices
    && typeof navigator.mediaDevices.getUserMedia === 'function'
    && typeof window !== 'undefined'
    && typeof window.BarcodeDetector !== 'undefined'
})

const supportsNfc = computed(() => {
  return typeof window !== 'undefined' && typeof window.NDEFReader !== 'undefined'
})

const isTightScreen = computed(() => compactGrid.value)
const RENTAL_SCAN_ACTIONS = ['rental_receive', 'rental_job_out', 'rental_job_in', 'rental_return_supplier']

const scanActionGroupButtons = computed(() => [
  { label: t('scan.lookup'), value: 'lookup', icon: 'search' },
  { label: t('scan.move'), value: 'move', icon: 'swap_horiz' },
  { label: t('scan.assignComponent'), value: 'assign_component', icon: 'widgets' },
  { label: t('scan.outtake'), value: 'outtake', icon: 'shopping_cart_checkout' },
  { label: t('scan.intake'), value: 'intake', icon: 'assignment_return' },
  { label: t('scan.rentalOps'), value: 'rental_ops', icon: 'inventory_2' },
])

const scanActionGroupButtonsDisplay = computed(() =>
  $q.screen.lt.sm
    ? scanActionGroupButtons.value.map(({ icon, value, label }) => ({ icon, value, title: label, 'aria-label': label }))
    : scanActionGroupButtons.value
)

const scanActionGroupState = ref({
  outtake: 'job_out',
  intake: 'job_in',
  rental_ops: 'rental_receive',
})

function actionToGroup(action) {
  if (action === 'job_out' || action === 'rental_job_out') return 'outtake'
  if (action === 'job_in' || action === 'rental_job_in') return 'intake'
  if (action === 'rental_receive' || action === 'rental_return_supplier') return 'rental_ops'
  return action
}

function defaultActionForGroup(group) {
  if (group === 'outtake' || group === 'intake' || group === 'rental_ops') {
    return scanActionGroupState.value[group]
  }
  return group
}

const scanActionGroup = computed(() => actionToGroup(scanAction.value))

const scanActionVariantButtons = computed(() => {
  if (scanActionGroup.value === 'outtake') {
    return [
      { label: t('scan.deviceOut'), value: 'job_out', icon: 'shopping_cart_checkout' },
      { label: t('scan.rentalOut'), value: 'rental_job_out', icon: 'local_shipping' },
    ]
  }
  if (scanActionGroup.value === 'intake') {
    return [
      { label: t('scan.deviceIn'), value: 'job_in', icon: 'assignment_return' },
      { label: t('scan.rentalIn'), value: 'rental_job_in', icon: 'assignment_returned' },
    ]
  }
  if (scanActionGroup.value === 'rental_ops') {
    return [
      { label: t('scan.receive'), value: 'rental_receive', icon: 'inventory' },
      { label: t('scan.returnSupplier'), value: 'rental_return_supplier', icon: 'undo' },
    ]
  }
  return []
})

function onScanGroupChanged(group) {
  const nextAction = defaultActionForGroup(group)
  if (scanAction.value === nextAction) return
  scanAction.value = nextAction
  onActionChanged()
}

function onScanVariantChanged(nextAction) {
  if (scanAction.value === nextAction) return
  const group = actionToGroup(nextAction)
  if (group === 'outtake' || group === 'intake' || group === 'rental_ops') {
    scanActionGroupState.value[group] = nextAction
  }
  scanAction.value = nextAction
  onActionChanged()
}

function cycleScanVariant(direction) {
  const variants = scanActionVariantButtons.value
  if (!variants.length) return
  const currentIndex = variants.findIndex((option) => option.value === scanAction.value)
  const fallbackIndex = 0
  const startIndex = currentIndex >= 0 ? currentIndex : fallbackIndex
  const nextIndex = (startIndex + direction + variants.length) % variants.length
  const next = variants[nextIndex]
  if (!next) return
  onScanVariantChanged(next.value)
}

function isEditableElement(target) {
  if (!target || typeof target.closest !== 'function') return false
  const tag = String(target.tagName || '').toLowerCase()
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return true
  if (target.isContentEditable) return true
  return !!target.closest('[contenteditable="true"]')
}

function onGlobalScanHotkey(event) {
  if ((event.key === '?' || (event.key === '/' && event.shiftKey)) && !isEditableElement(event.target)) {
    event.preventDefault()
    showShortcutHelp.value = true
    return
  }

  if (!event.altKey || event.metaKey || event.ctrlKey) return

  if (event.shiftKey && event.key === 'ArrowLeft') {
    event.preventDefault()
    cycleScanVariant(-1)
    return
  }
  if (event.shiftKey && event.key === 'ArrowRight') {
    event.preventDefault()
    cycleScanVariant(1)
    return
  }

  if (event.shiftKey) return
  if (isEditableElement(event.target)) return

  const groupByDigit = {
    '1': 'lookup',
    '2': 'move',
    '3': 'outtake',
    '4': 'intake',
    '5': 'rental_ops',
  }
  const group = groupByDigit[event.key]
  if (!group) return
  event.preventDefault()
  onScanGroupChanged(group)
}

const inputModeButtons = computed(() => {
  const buttons = [{ label: t('scan.keyboard'), value: 'keyboard' }]
  if (supportsCamera.value) buttons.push({ label: t('scan.camera'), value: 'camera' })
  if (supportsNfc.value) buttons.push({ label: 'NFC', value: 'nfc' })
  return buttons
})

const shouldShowWorkflowDeviceColumn = computed(() => {
  return (scanAction.value === 'job_out' || scanAction.value === 'job_in') && workflowDeviceOptionsByProduct.value.size > 0
})

const workflowIntakeMode = computed(() => isWorkflowIntakeMode(scanAction.value))

const workflowColumns = computed(() => {
  const columns = [
    { name: 'product', label: t('scan.product'), field: 'product_name', align: 'left', sortable: true },
    { name: 'location', label: t('scan.location'), field: 'product_id', align: 'left', sortable: true },
    { name: 'required', label: t('scan.required'), field: 'quantity_required', align: 'left', sortable: true },
    { name: 'picked', label: workflowIntakeMode.value ? t('scan.checkedIn') : t('scan.picked'), field: 'quantity_picked', align: 'left', sortable: true },
    { name: 'checked_out', label: t('scan.checkedOut'), field: 'checked_out', align: 'left', sortable: true },
    { name: 'remaining', label: t('scan.remaining'), field: 'remaining', align: 'left', sortable: true },
    { name: 'available', label: t('scan.availableInStore'), field: 'available', align: 'left', sortable: true },
    { name: 'progress', label: workflowIntakeMode.value ? t('scan.checkedInProgress') : t('scan.packedProgress'), field: 'quantity_picked', align: 'left' },
  ]
  if (shouldShowWorkflowDeviceColumn.value) {
    columns.push({ name: 'add_device', label: t('scan.selectDevice'), field: 'product_id', align: 'left' })
  }
  return columns
})

const globalCheckinColumns = computed(() => [
  { name: 'product', label: t('scan.product'), field: 'product_name', align: 'left', sortable: true },
  { name: 'location', label: t('scan.location'), field: 'product_id', align: 'left', sortable: true },
  { name: 'total', label: t('scan.total'), field: 'total', align: 'left', sortable: true },
  { name: 'checked_in', label: t('scan.checkedIn'), field: 'checked_in', align: 'left', sortable: true },
  { name: 'remaining', label: t('scan.remaining'), field: 'remaining', align: 'left', sortable: true },
  { name: 'progress', label: t('scan.checkedInProgress'), field: 'checked_in', align: 'left' },
  { name: 'action', label: '', field: 'product_id', align: 'left' },
])

const scanSubmitLabel = computed(() => {
  if (scanAction.value === 'move') {
    return moveDestinationReady.value ? t('scan.moveDevice') : t('scan.setDestination')
  }
  if (scanAction.value === 'assign_component') {
    return componentDestinationReady.value ? t('scan.assignAsComponent') : t('scan.selectParentDevice')
  }
  if (scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') {
    return activeJobCode.value ? (scanAction.value === 'rental_job_out' ? t('scan.scanRental') : t('scan.scanDevice')) : t('scan.selectJob')
  }
  if (scanAction.value === 'job_in') {
    if (!activeJobCode.value && !globalCheckin.value) return t('scan.selectJob')
    return t('scan.scanDevice')
  }
  if (scanAction.value === 'rental_job_in') {
    if (!activeJobCode.value) return t('scan.selectJob')
    return t('scan.scanDevice')
  }
  if (scanAction.value === 'rental_receive') return t('scan.receiveRental')
  if (scanAction.value === 'rental_return_supplier') return t('scan.returnRental')
  return t('scan.scan')
})

const scanCodePlaceholder = computed(() => {
  if (scanAction.value === 'move') {
    return moveDestinationReady.value
      ? t('scan.scanDeviceCodePlaceholder')
      : t('scan.scanDestinationFirstPlaceholder')
  }
  if (scanAction.value === 'assign_component') {
    return componentDestinationReady.value
      ? t('scan.scanDeviceCodePlaceholder')
      : t('scan.scanDestinationFirstPlaceholder')
  }
  if ((scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') && !activeJobCode.value) {
    return t('scan.selectScanTypeJobCodeFirst')
  }
  if (scanAction.value === 'job_in' && !globalCheckin.value && !activeJobCode.value) {
    return t('scan.selectScanTypeJobCodeFirst')
  }
  if (scanAction.value === 'rental_job_in' && !activeJobCode.value) {
    return t('scan.selectScanTypeJobCodeFirst')
  }
  if (RENTAL_SCAN_ACTIONS.includes(scanAction.value)) {
    return t('scan.scanRentalSkuOrExternalRef')
  }
  return t('scan.scanDeviceCodePlaceholder')
})

const isRentalScanMode = computed(() => RENTAL_SCAN_ACTIONS.includes(scanAction.value))

const recentRentalAuditRows = computed(() => {
  return (store.auditLogs || [])
    .filter(item => RENTAL_SCAN_ACTIONS.includes(String(item.action || '').toLowerCase()))
    .slice(0, 20)
})

function rentalActionLabel(action) {
  const key = String(action || '').toLowerCase()
  if (key === 'rental_receive') return t('scan.received')
  if (key === 'rental_job_out') return t('scan.toJob')
  if (key === 'rental_job_in') return t('scan.fromJob')
  if (key === 'rental_return_supplier') return t('scan.supplierReturn')
  return key || t('scan.rental')
}

function rentalActionColor(action) {
  const key = String(action || '').toLowerCase()
  if (key === 'rental_receive') return 'positive'
  if (key === 'rental_job_out') return 'primary'
  if (key === 'rental_job_in') return 'teal'
  if (key === 'rental_return_supplier') return 'orange-8'
  return 'grey-7'
}

const moveDestinationReady = computed(() => scanAction.value === 'move' && (!!scanZoneId.value || !!scanCaseDeviceId.value))

const moveDestinationLabel = computed(() => {
  if (!moveDestinationReady.value) return t('scan.none')
  if (scanCaseDeviceId.value) {
    const caseDevice = (store.devices || []).find(item => item.id === scanCaseDeviceId.value)
    return caseDevice?.asset_tag ? `${t('scan.case')} ${caseDevice.asset_tag}` : `${t('scan.case')} #${scanCaseDeviceId.value}`
  }
  const zone = zoneById.value.get(scanZoneId.value)
  if (!zone) return `${t('scan.location')} #${scanZoneId.value}`
  return zone.code ? `${zone.name} (${zone.code})` : zone.name
})

const componentDestinationReady = computed(() => scanAction.value === 'assign_component' && !!scanComponentDeviceId.value)

const componentDestinationLabel = computed(() => {
  if (!componentDestinationReady.value) return t('scan.none')
  const parent = (store.devices || []).find(item => item.id === scanComponentDeviceId.value)
  return parent?.asset_tag ? `${t('scan.selectParentDevice')}: ${parent.asset_tag}` : `${t('scan.selectParentDevice')} #${scanComponentDeviceId.value}`
})

const maintenanceTargetDeviceId = computed(() => {
  if (scanAction.value === 'lookup') {
    return Number(lastLookupResult.value?.device_id || 0)
  }
  if (scanAction.value === 'job_in') {
    return Number(lastIntakeResult.value?.device_id || 0)
  }
  return 0
})

const maintenanceTargetCode = computed(() => {
  if (scanAction.value === 'lookup') {
    return String(lastLookupCode.value || '').trim()
  }
  if (scanAction.value === 'job_in') {
    return String(lastIntakeResult.value?.asset_tag || '').trim()
  }
  return ''
})

const canShowMaintenanceActions = computed(() => {
  if (scanAction.value === 'lookup') {
    return !!lastLookupResult.value?.success && Number(lastLookupResult.value?.device_id || 0) > 0
  }
  if (scanAction.value === 'job_in') {
    return !!lastIntakeResult.value?.success && Number(lastIntakeResult.value?.device_id || 0) > 0
  }
  return false
})

const maintenanceTypeOptions = computed(() => [
  { label: t('scan.maintenanceInspection'), value: 'inspection' },
  { label: t('scan.maintenanceCleaning'), value: 'cleaning' },
  { label: t('scan.maintenanceRepair'), value: 'repair' },
  { label: t('scan.maintenanceCalibration'), value: 'calibration' },
  { label: t('scan.maintenancePatTest'), value: 'pat_test' },
  { label: t('inventory.maintenanceTypeScheduled'), value: 'scheduled' },
  { label: t('scan.maintenanceModification'), value: 'modification' },
])

const checkedOutColumns = computed(() => [
  { name: 'asset_tag', label: t('scan.assetTag'), field: 'asset_tag', align: 'left', sortable: true },
  { name: 'product_name', label: t('scan.product'), field: 'product_name', align: 'left', sortable: true },
  { name: 'location_name', label: t('scan.returnTo'), field: 'location_name', align: 'left', sortable: true },
  { name: 'condition', label: t('scan.condition'), field: 'condition', align: 'left', sortable: true },
  { name: 'action', label: '', field: 'id', align: 'right', sortable: false },
])

const caseMoveSelectOptions = computed(() => {
  return (store.devices || [])
    .filter((device) => {
      const product = productById.value.get(device.product_id)
      return product?.product_type === 'case'
    })
    .sort((a, b) => String(a.asset_tag || '').localeCompare(String(b.asset_tag || '')))
    .map((device) => {
      const product = productById.value.get(device.product_id)
      return {
        label: `${device.asset_tag || `${t('scan.case')} #${device.id}`} · ${product?.name || t('scan.case')}`,
        value: device.id,
      }
    })
})

const componentParentSelectOptions = computed(() => {
  return (store.devices || [])
    .filter((device) => {
      const product = productById.value.get(device.product_id)
      return product && Array.isArray(product.components) && product.components.length > 0
    })
    .sort((a, b) => String(a.asset_tag || '').localeCompare(String(b.asset_tag || '')))
    .map((device) => {
      const product = productById.value.get(device.product_id)
      return {
        label: `${device.asset_tag || `#${device.id}`} · ${product?.name || ''}`,
        value: device.id,
      }
    })
})

const locationSelectOptions = computed(() => {
  const flat = [{ label: t('scan.unassigned'), value: null }]
  const walk = (nodes, prefix = '') => {
    for (const node of nodes || []) {
      const label = prefix ? `${prefix} / ${node.name}` : node.name
      flat.push({ label, value: node.id })
      walk(node.children || [], label)
    }
  }
  walk(store.zoneTree)
  return flat
})

const jobSelectOptions = computed(() => {
  return [...jobsStore.jobs]
    .sort((a, b) => {
      const dateA = a.start_date || ''
      const dateB = b.start_date || ''
      return String(dateB).localeCompare(String(dateA))
    })
    .map(job => ({
      label: `${job.job_code}${job.description ? ` · ${job.description}` : ''}`,
      value: job.id,
    }))
})

// Scanning out refuses cancelled and completed jobs, so they are not offered;
// jobs running today come first, then the next ones to start, with dates.
const openJobSelectOptions = computed(() => orderJobsForScanOut(jobsStore.jobs).map(job => ({
  label: [job.job_code, job.description, jobDateRange(job)].filter(Boolean).join(' · '),
  value: job.id,
})))

const pickedByJobId = computed(() => {
  const map = new Map()
  for (const req of jobsStore.requirements) {
    const picked = Number(req.quantity_picked || 0)
    if (picked <= 0) continue
    map.set(req.job_id, Number(map.get(req.job_id) || 0) + picked)
  }
  return map
})

const intakeJobSelectOptions = computed(() => {
  return [...jobsStore.jobs]
    .filter(job => Number(pickedByJobId.value.get(job.id) || 0) > 0)
    .sort((a, b) => {
      const dateA = a.start_date || ''
      const dateB = b.start_date || ''
      return String(dateB).localeCompare(String(dateA))
    })
    .map(job => ({
      label: `${job.job_code} · ${t('scan.pickedCount', { count: pickedByJobId.value.get(job.id) })}`,
      value: job.id,
    }))
})

const zoneByCode = computed(() => {
  const map = new Map()
  for (const zone of store.zones) {
    for (const raw of [zone.code, zone.barcode, zone.qr_code, zone.rfid]) {
      const code = String(raw || '').trim().toUpperCase()
      if (!code) continue
      map.set(code, zone)
    }
  }
  return map
})

const caseDeviceByCode = computed(() => {
  const map = new Map()
  for (const device of store.devices || []) {
    const product = productById.value.get(device.product_id)
    if (!product || product.product_type !== 'case') continue
    for (const raw of [device.asset_tag, device.barcode, device.qr_code, device.rfid, device.serial_number]) {
      const code = String(raw || '').trim().toUpperCase()
      if (!code) continue
      map.set(code, device)
    }
  }
  return map
})

const componentParentByCode = computed(() => {
  const map = new Map()
  for (const device of store.devices || []) {
    const product = productById.value.get(device.product_id)
    if (!product || !Array.isArray(product.components) || !product.components.length) continue
    for (const raw of [device.asset_tag, device.barcode, device.qr_code, device.rfid, device.serial_number]) {
      const code = String(raw || '').trim().toUpperCase()
      if (!code) continue
      map.set(code, device)
    }
  }
  return map
})

const productById = computed(() => {
  const out = new Map()
  for (const product of store.products) out.set(product.id, product)
  return out
})

const productChildrenByParent = computed(() => {
  const map = new Map()
  for (const product of store.products) {
    const children = []
    for (const acc of product.accessories || []) {
      if (!acc.required) continue
      const childProduct = productById.value.get(acc.accessory_product_id)
      children.push({
        product_id: acc.accessory_product_id,
        name: childProduct?.name || `Product #${acc.accessory_product_id}`,
        is_scannable: acc.is_scannable !== false,
        quantity: acc.quantity,
      })
    }
    for (const comp of product.components || []) {
      const childProduct = productById.value.get(comp.component_product_id)
      children.push({
        product_id: comp.component_product_id,
        name: childProduct?.name || `Product #${comp.component_product_id}`,
        is_scannable: !!comp.is_scannable,
        quantity: comp.quantity,
      })
    }
    if (children.length) map.set(product.id, children)
  }
  return map
})

const productInspectionChildrenByParent = computed(() => {
  const map = new Map()
  for (const [parentId, children] of productChildrenByParent.value) {
    const inspection = children.filter(c => !c.is_scannable)
    if (inspection.length) map.set(parentId, inspection)
  }
  return map
})

const productScannableChildrenByParent = computed(() => {
  const map = new Map()
  for (const [parentId, children] of productChildrenByParent.value) {
    const scannable = children.filter(c => c.is_scannable)
    if (scannable.length) map.set(parentId, scannable)
  }
  return map
})

const childParentId = computed(() => {
  const map = new Map()
  for (const [parentId, children] of productChildrenByParent.value) {
    for (const child of children) {
      map.set(child.product_id, parentId)
    }
  }
  return map
})

const zoneById = computed(() => {
  const map = new Map()
  for (const zone of store.zones) map.set(zone.id, zone)
  return map
})

const caseLocationLabel = (assetTag) => t('inventory.infoDialogs.caseLocation', { assetTag })

// Per product: each place its devices are, with how many are there. When
// scanning out, only devices that can be picked count.
const productLocationsByProduct = computed(() => groupProductLocations(store.devices, {
  pickOnly: scanAction.value === 'job_out',
  pathFor: zonePathById,
  caseLabel: caseLocationLabel,
}))

function productLocations(productId) {
  return productLocationsByProduct.value.get(productId) || []
}

function buildProductZonePaths(productId) {
  return productLocations(productId).map(place => place.label)
}

function productZonePath(productId) {
  return buildProductZonePaths(productId).join(', ')
}

function productLocationCount(productId) {
  return productLocations(productId).length
}

function zonePathById(id) {
  if (!id) return ''
  const zone = zoneById.value.get(id)
  if (!zone) return ''
  const parts = []
  let current = zone
  while (current) {
    parts.unshift(current.name || '')
    current = store.zones.find(z => z.id === current.parent_id)
  }
  return parts.join(' / ')
}

const productLocationMapOpen = ref(false)
const productLocationMapProduct = ref(null)
const lookupMapOpen = ref(false)
const lookupMapDeviceId = ref(null)

function openScanLookupLocateMap(result) {
  if (result?.device_id) {
    lookupMapDeviceId.value = result.device_id
    lookupMapOpen.value = true
  }
}

async function lookupLocateLed(deviceId) {
  try {
    await warehouseLedsStore.locateDevice(deviceId)
  } catch (err) {
    console.error('LED locate failed:', err)
  }
}

function openWorkflowProductLocationMap(row) {
  const prod = productById.value.get(row.product_id)
  if (prod) {
    productLocationMapProduct.value = prod
    productLocationMapOpen.value = true
  }
}

function openGlobalCheckinProductLocationMap(row) {
  const prod = productById.value.get(row.product_id)
  if (prod) {
    productLocationMapProduct.value = prod
    productLocationMapOpen.value = true
  }
}

function nextDeviceForProduct(productId) {
  return checkedOutDeviceRows.value.find(r => r.product_id === productId) || null
}

const checkedOutLocateOpen = ref(false)
const checkedOutLocateDevice = ref(null)

function openCheckedOutDeviceLocate(row) {
  checkedOutLocateDevice.value = { location_zone_id: row.location_zone_id, asset_tag: row.asset_tag, serial_number: row.serial_number, id: row.id }
  checkedOutLocateOpen.value = true
}

async function highlightJobBins() {
  if (!activeJobId.value) return
  try {
    const result = await warehouseLedsStore.highlightJob(activeJobId.value)
    $q.notify({ type: 'positive', message: t('warehouseLeds.jobHighlighted', { count: result.bins_highlighted }) })
  } catch (err) {
    $q.notify({ type: 'negative', message: err.response?.data?.detail || err.message })
  }
}

async function locateDeviceLed(deviceId) {
  try {
    const result = await warehouseLedsStore.locateDevice(deviceId)
    $q.notify({ type: 'positive', message: t('warehouseLeds.locateSuccess', { tag: result.asset_tag || '' }) })
  } catch (err) {
    $q.notify({ type: 'negative', message: err.response?.data?.detail || err.message })
  }
}

async function clearWarehouseLeds() {
  try {
    await warehouseLedsStore.clearAll()
    $q.notify({ type: 'positive', message: t('warehouseLeds.allCleared') })
  } catch (err) {
    $q.notify({ type: 'negative', message: err.response?.data?.detail || err.message })
  }
}

const checkedOutDeviceRows = computed(() => {
  return (store.checkedOutDevices || []).map((device) => ({
    id: device.device_id,
    asset_tag: device.asset_tag,
    serial_number: device.serial_number,
    barcode: device.barcode,
    qr_code: device.qr_code,
    rfid: device.rfid,
    product_id: device.product_id,
    product_name: device.product_name || productById.value.get(device.product_id)?.name || `Product #${device.product_id}`,
    location_name: zonePathById(device.location_zone_id) || device.location_name || zoneById.value.get(device.location_zone_id)?.name || t('scan.unassigned'),
    location_zone_id: device.location_zone_id,
    condition: device.condition || '-',
  }))
})

const checkedOutCountByProduct = computed(() => {
  const map = new Map()
  for (const row of checkedOutDeviceRows.value) {
    map.set(row.product_id, Number(map.get(row.product_id) || 0) + 1)
  }
  return map
})

const rentalFlowCountsByProduct = computed(() => {
  const map = new Map()
  for (const row of store.auditLogs || []) {
    if (!row?.success) continue
    const productId = Number(row.product_id || 0)
    if (!productId) continue
    const action = String(row.action || '').toLowerCase()
    if (!RENTAL_SCAN_ACTIONS.includes(action)) continue

    const bucket = map.get(productId) || { received: 0, job_out: 0, job_in: 0, returned: 0 }
    if (action === 'rental_receive') bucket.received += 1
    else if (action === 'rental_job_out') bucket.job_out += 1
    else if (action === 'rental_job_in') bucket.job_in += 1
    else if (action === 'rental_return_supplier') bucket.returned += 1
    map.set(productId, bucket)
  }
  return map
})

const activeWorkflowJob = computed(() => {
  if ((scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') && activeJobId.value) {
    return jobsStore.jobs.find(item => item.id === activeJobId.value) || null
  }
  if (scanAction.value === 'job_in' || scanAction.value === 'rental_job_in') {
    if (scanJobId.value) {
      return jobsStore.jobs.find(item => item.id === scanJobId.value) || null
    }
    const normalizedCode = String(scanJobCode.value || '').trim().toUpperCase()
    if (!normalizedCode) return null
    return jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === normalizedCode) || null
  }
  return null
})
// The job-out card shows the pick list of the job being scanned out, without a packing link.
const workflowPickList = computed(() => (activeWorkflowJob.value ? packing.pickLists[activeWorkflowJob.value.id] || null : null))
let releaseWorkflowPick = null
watch(
  () => (scanAction.value === 'job_out' && activeWorkflowJob.value ? activeWorkflowJob.value.id : null),
  id => {
    releaseWorkflowPick?.()
    releaseWorkflowPick = id ? packing.followPickList(id) : null
  },
  { immediate: true },
)

const workflowRequirements = computed(() => {
  const job = activeWorkflowJob.value
  if (!job) return []

  // Only include requirements that are planned (quantity_required > 0) or have been scanned
  // (quantity_picked > 0). This hides ghost requirements that were auto-created during scan
  // but never actually set, and also hides requirements that were removed from the job.
  const reqs = jobsStore.requirements.filter(item =>
    item.job_id === job.id &&
    (Number(item.quantity_required || 0) > 0 || Number(item.quantity_picked || 0) > 0)
  )
  return reqs.map((item) => {
    const product = productById.value.get(item.product_id)
    const isRental = Boolean(product?.is_rental_product) || String(product?.product_type || '') === 'rental'
    const rentalFlow = rentalFlowCountsByProduct.value.get(item.product_id) || { received: 0, job_out: 0, job_in: 0, returned: 0 }
    const available = isRental
      ? Math.max(rentalFlow.received + rentalFlow.job_in - rentalFlow.job_out - rentalFlow.returned, 0)
      : (availableWorkflowDevicesByProduct.value.get(item.product_id) || []).length
    const required = Number(item.quantity_required || 0)
    const picked = Number(item.quantity_picked || 0)
    const checkedOut = isRental
      ? Math.max(rentalFlow.job_out - rentalFlow.job_in, 0)
      : Number(checkedOutCountByProduct.value.get(item.product_id) || 0)
    return normalizeWorkflowRequirement({
      product_id: item.product_id,
      product_name: product?.name || `Product #${item.product_id}`,
      quantity_required: required,
      quantity_picked: picked,
      checked_out: checkedOut,
      available,
      is_scannable: item.is_scannable !== false,
    }, { mode: scanAction.value })
  })
})

const workflowSections = computed(() => splitWorkflowRequirements(workflowRequirements.value))
const pendingWorkflowRequirements = computed(() => workflowSections.value.pending)
const pendingScannableRequirements = computed(() => pendingWorkflowRequirements.value.filter(r => r.is_scannable !== false))
const pendingInspectionRequirements = computed(() => pendingWorkflowRequirements.value.filter(r => r.is_scannable === false))
const completedWorkflowRequirements = computed(() => workflowSections.value.completed)
const workflowSummary = computed(() => summarizeWorkflowRequirements(workflowRequirements.value))

const workflowSortMode = ref('warehouse')
const groupByParent = ref(false)
const workflowSortOptions = computed(() => [
  { label: t('scan.sortWarehouseOrder'), value: 'warehouse' },
  { label: t('scan.sortCategory'), value: 'category' },
  { label: t('scan.sortRemaining'), value: 'remaining' },
  { label: t('scan.sortAlpha'), value: 'alpha' },
])

// Where to walk to for this product (the first place in warehouse order),
// for the warehouse-order sort.
function zonePathForProduct(productId) {
  return productLocations(productId)[0]?.path || ''
}

function compareWorkflowRequirements(a, b, mode) {
  if (mode === 'warehouse') {
    const pathA = zonePathForProduct(a.product_id)
    const pathB = zonePathForProduct(b.product_id)
    const pathCmp = pathA.localeCompare(pathB)
    if (pathCmp !== 0) return pathCmp
  }
  if (mode === 'category') {
    const prodA = productById.value.get(a.product_id)
    const prodB = productById.value.get(b.product_id)
    const catA = String(prodA?.category || '').toLowerCase()
    const catB = String(prodB?.category || '').toLowerCase()
    const catCmp = catA.localeCompare(catB)
    if (catCmp !== 0) return catCmp
  }
  if (mode === 'remaining') {
    const remA = Number(a.remaining || 0)
    const remB = Number(b.remaining || 0)
    if (remA !== remB) return remB - remA
  }
  const nameA = String(a.product_name || '').toLowerCase()
  const nameB = String(b.product_name || '').toLowerCase()
  return nameA.localeCompare(nameB)
}

const sortedPendingWorkflowRequirements = computed(() => {
  const items = [...pendingWorkflowRequirements.value]
  return items.sort((a, b) => compareWorkflowRequirements(a, b, workflowSortMode.value))
})

const sortedPendingScannableRequirements = computed(() => {
  let items = [...pendingScannableRequirements.value]
  if (groupByParent.value) {
    const childIds = new Set(childParentId.value.keys())
    items = items.filter(r => !childIds.has(r.product_id))
  }
  return items.sort((a, b) => compareWorkflowRequirements(a, b, workflowSortMode.value))
})

const globalCheckinProgress = computed(() => {
  if (!globalCheckin.value || globalCheckinInitialCount.value === null) return null
  const total = globalCheckinInitialCount.value
  const remaining = checkedOutDeviceRows.value.length
  const checkedIn = Math.max(0, total - remaining)
  const percent = total > 0 ? Math.round((checkedIn / total) * 100) : 100
  return { total, remaining, checkedIn, percent }
})

const globalCheckinRequirements = computed(() => {
  if (!globalCheckin.value || !globalCheckinInitialByProduct.value) return []
  const initCounts = globalCheckinInitialByProduct.value
  const currentCounts = {}
  for (const row of checkedOutDeviceRows.value) {
    currentCounts[row.product_id] = (currentCounts[row.product_id] || 0) + 1
  }
  return Object.entries(initCounts).map(([productId, total]) => {
    const remaining = currentCounts[productId] || 0
    const checkedIn = Math.max(0, total - remaining)
    const percent = total > 0 ? Math.min(Math.round((checkedIn / total) * 100), 100) : 100
    const firstDevice = checkedOutDeviceRows.value.find(r => String(r.product_id) === String(productId))
    return {
      product_id: Number(productId),
      product_name: firstDevice?.product_name || '',
      total,
      remaining,
      checked_in: checkedIn,
      percent,
    }
  })
})

const globalCheckinDeviceOptions = computed(() => {
  const map = new Map()
  if (!globalCheckin.value) return map
  for (const device of checkedOutDeviceRows.value) {
    const pid = device.product_id
    if (!map.has(pid)) map.set(pid, [])
    const scanCode = resolveDeviceScanCode(device)
    if (scanCode) {
      map.get(pid).push({
        label: `${device.asset_tag || device.serial_number || t('scan.unknownAsset')} · ${device.location_name || t('scan.unassigned')}`,
        value: device.id,
        scan_code: scanCode,
      })
    }
  }
  return map
})

function globalCheckinDeviceOptionsForProduct(productId) {
  return globalCheckinDeviceOptions.value.get(productId) || []
}

function updateGlobalCheckinDeviceSelection(productId, deviceId) {
  globalCheckinDeviceSelections.value = { ...globalCheckinDeviceSelections.value, [productId]: deviceId }
}

async function checkInSelectedGlobalDevice(req) {
  const selectedDeviceId = globalCheckinDeviceSelections.value[req.product_id]
  if (!selectedDeviceId) return
  const options = globalCheckinDeviceOptionsForProduct(req.product_id)
  const option = options.find(o => o.value === selectedDeviceId)
  if (!option) return
  const device = checkedOutDeviceRows.value.find(d => d.id === selectedDeviceId)
  if (!device) return
  await checkInCheckedOutDevice(device)
  delete globalCheckinDeviceSelections.value[req.product_id]
}

const availableWorkflowDevicesByProduct = computed(() => {
  const map = new Map()
  for (const device of store.devices || []) {
    if (device.status !== 'available') continue
    if (!map.has(device.product_id)) map.set(device.product_id, [])
    map.get(device.product_id).push(device)
  }
  for (const devices of map.values()) {
    devices.sort((a, b) => String(a.asset_tag || '').localeCompare(String(b.asset_tag || '')))
  }
  return map
})

const checkedOutWorkflowDevicesByProduct = computed(() => {
  const map = new Map()
  for (const device of checkedOutDeviceRows.value) {
    if (!map.has(device.product_id)) map.set(device.product_id, [])
    map.get(device.product_id).push(device)
  }
  for (const devices of map.values()) {
    devices.sort((a, b) => String(a.asset_tag || '').localeCompare(String(b.asset_tag || '')))
  }
  return map
})

const workflowDeviceOptionsByProduct = computed(() => {
  const map = new Map()
  if (scanAction.value !== 'job_out' && scanAction.value !== 'job_in') return map

  for (const row of pendingWorkflowRequirements.value) {
    const product = productById.value.get(row.product_id)
    const isRental = Boolean(product?.is_rental_product) || String(product?.product_type || '') === 'rental'
    if (isRental) continue

    if (scanAction.value === 'job_out') {
      const options = (availableWorkflowDevicesByProduct.value.get(row.product_id) || [])
        .map((device) => {
          const zoneName = zoneById.value.get(device.location_zone_id)?.name || t('scan.unassigned')
          const scanCode = resolveDeviceScanCode(device)
          return {
            label: `${device.asset_tag || device.serial_number || `#${device.id}`} · ${zoneName}`,
            value: device.id,
            scan_code: scanCode || null,
          }
        })
        .filter(option => !!option.scan_code)
      if (options.length) map.set(row.product_id, options)
      continue
    }

    const options = (checkedOutWorkflowDevicesByProduct.value.get(row.product_id) || [])
      .map((device) => {
        const scanCode = resolveDeviceScanCode(device)
        return {
          label: `${device.asset_tag || device.serial_number || t('scan.unknownAsset')} · ${device.location_name || t('scan.unassigned')}`,
          value: device.id,
          scan_code: scanCode || null,
        }
      })
      .filter(option => !!option.scan_code)
    if (options.length) map.set(row.product_id, options)
  }

  return map
})

// A scanned code (serial, barcode, ...) that several devices share: the server
// returns them so the user can say which one it was, and the scan is redone
// with that device's asset tag.
const ambiguousScan = ref(null)
const ambiguousScanOpen = computed({
  get: () => Boolean(ambiguousScan.value),
  set: (open) => { if (!open) ambiguousScan.value = null },
})

function offerScanCandidates(code, candidates) {
  if (!Array.isArray(candidates) || candidates.length < 2) return
  ambiguousScan.value = { code, candidates }
}

async function chooseScanCandidate(candidate) {
  ambiguousScan.value = null
  scanCode.value = candidate.asset_tag
  await runScanAction()
}

const caseScanLoadingDeviceId = ref(null)
const DEVICE_STATUS_LABEL_KEYS = Object.fromEntries(DEVICE_STATUSES.map(item => [item.value, item.labelKey]))

// Physical cases the case engine proposes for this job. Scanning a case out
// also scans out every device packed in it, so offer it as one pick instead of
// only a badge on each product row.
const workflowCaseSuggestions = computed(() => {
  if (scanAction.value !== 'job_out' || !activeJobId.value) return []
  const suggestions = caseSuggestionsStore.suggestionsByJob[activeJobId.value]?.suggestions || []
  const seen = new Set()
  const items = []
  const devicesById = new Map((store.devices || []).map(item => [item.id, item]))
  for (const suggestion of suggestions) {
    const deviceId = Number(suggestion.case_device_id || 0)
    if (!deviceId || !suggestion.case_asset_tag || seen.has(deviceId)) continue
    seen.add(deviceId)
    const device = devicesById.get(deviceId)
    const status = String(device?.status || '')
    const onThisJob = (store.checkedOutDevices || []).some(row => row.device_id === deviceId
      && (row.job_id === activeJobId.value || row.job_code === activeJobCode.value))
    const location = device
      ? deviceLocationEntry(device, { devicesById, pathFor: zonePathById, caseLabel: caseLocationLabel })?.label || ''
      : ''
    items.push({
      deviceId,
      location,
      assetTag: suggestion.case_asset_tag,
      name: suggestion.case_product_name,
      available: status === 'available' && !onThisJob,
      done: onThisJob,
      statusLabel: DEVICE_STATUS_LABEL_KEYS[status] ? t(DEVICE_STATUS_LABEL_KEYS[status]) : (status || '-'),
      lines: (suggestion.coverage || []).map(coverage => t('cases.reasonGrouping', {
        covered: coverage.covered,
        needed: coverage.needed,
        product: coverage.product_name,
        caseUnits: coverage.case_units,
        caseName: suggestion.case_product_name,
      })),
    })
  }
  return items
})

async function scanOutSuggestedCase(item) {
  if (!item?.available || saving.value || caseScanLoadingDeviceId.value !== null) return
  caseScanLoadingDeviceId.value = item.deviceId
  try {
    // Same path as typing the case's code: goes through a linked packing
    // session when there is one, otherwise a normal job-out scan.
    scanCode.value = item.assetTag
    await runScanAction()
    if (activeJobId.value) await caseSuggestionsStore.fetchSuggestions(activeJobId.value)
  } finally {
    caseScanLoadingDeviceId.value = null
  }
}

function workflowRowProgress(row) {
  return workflowRequirementProgress(row)
}

const workflowProgressSummaryKey = computed(() => (workflowIntakeMode.value ? 'scan.checkedInProgressSummary' : 'scan.packedProgressSummary'))
const workflowProductProgressKey = computed(() => (workflowIntakeMode.value ? 'scan.productCheckedInProgress' : 'scan.productPackedProgress'))
const workflowHelpKey = computed(() => (workflowIntakeMode.value ? 'scan.checkedInVsCheckedOutHelp' : 'scan.pickedVsCheckedOutHelp'))
const workflowDoneBadgeKey = computed(() => (workflowIntakeMode.value ? 'scan.checkedInDone' : 'scan.packedDone'))
const workflowAllDoneKey = computed(() => (workflowIntakeMode.value ? 'scan.allRequirementsCheckedIn' : 'scan.allRequirementsPacked'))

function workflowDeviceOptions(row) {
  return workflowDeviceOptionsByProduct.value.get(row.product_id) || []
}

function showWorkflowDeviceSelector(row) {
  return (scanAction.value === 'job_out' || scanAction.value === 'job_in') && workflowDeviceOptions(row).length > 0
}

function updateWorkflowDeviceSelection(productId, value) {
  workflowDeviceSelections.value = {
    ...workflowDeviceSelections.value,
    [productId]: value,
  }
}

const lookupDeviceEntries = computed(() => detailEntries(lastLookupResult.value?.device_details, [
  ['asset_tag', 'Asset tag'],
  ['serial_number', 'Serial number'],
  ['barcode', 'Barcode'],
  ['qr_code', 'QR code'],
  ['rfid', 'RFID'],
  ['status', 'Status'],
  ['condition', 'Condition'],
  ['location_zone_name', 'Location'],
  ['usage_hours', 'Usage hours'],
  ['purchase_date', 'Purchase date'],
  ['warranty_end_date', 'Warranty end'],
  ['retire_date', 'Retire date'],
  ['notes', 'Notes'],
]))
const lookupProductEntries = computed(() => detailEntries(lastLookupResult.value?.product_details, [
  ['sku', t('scan.productSku')],
  ['name', t('scan.productName')],
  ['category', t('scan.categoryName')],
  ['brand', t('scan.brandName')],
  ['manufacturer', t('scan.manufacturerName')],
  ['product_type', t('scan.productType')],
  ['weight_kg', t('scan.weightKg')],
  ['height_cm', t('scan.heightCm')],
  ['width_cm', t('scan.widthCm')],
  ['depth_cm', t('scan.depthCm')],
  ['maintenance_interval_days', t('scan.maintenanceIntervalDays')],
  ['power_consumption_watts', t('scan.powerWatts')],
  ['daily_rate', t('scan.dailyRate')],
]))
const lookupLocationEntries = computed(() => detailEntries(lastLookupResult.value?.location_details, [
  ['code', t('scan.code')],
  ['name', t('scan.locationName')],
  ['zone_type', t('scan.zoneType')],
  ['is_active', t('app.general.active')],
]).map(entry => {
  if (entry.key === 'zone_type') {
    const zoneKey = 'inventory.zoneType' + entry.value.charAt(0).toUpperCase() + entry.value.slice(1)
    const translated = t(zoneKey)
    entry.value = translated !== zoneKey ? translated : entry.value
  }
  return entry
}))
const lookupMaintenanceEntries = computed(() => {
  const raw = lastLookupResult.value?.maintenance_details
  return Array.isArray(raw) ? raw : []
})

function detailEntries(source, fields) {
  if (!source || typeof source !== 'object') return []
  const rows = []
  for (const [key, label] of fields || []) {
    const value = source[key]
    if (value === null || value === undefined || value === '') continue
    rows.push({ key, label, value })
  }
  return rows
}

function formatLookupValue(value) {
  if (value === null || value === undefined || value === '') return '-'
  if (typeof value === 'boolean') return value ? t('common.true') : t('common.false')
  if (typeof value === 'number') return String(value)
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.join(', ')
  return JSON.stringify(value)
}

async function loadData() {
  try {
    await Promise.all([
      store.fetchAll(),
      jobsStore.fetchAll(),
      store.fetchAuditLogs(200),
    ])
    await refreshCheckedOutForIntake()
  } catch (error) {
    if (error?.response?.status === 401) {
      scanResultMessage.value = t('scan.sessionExpiredRedirecting')
      scanResultSuccess.value = false
      return
    }
    scanResultMessage.value = t('scan.unableLoadScanData')
    scanResultSuccess.value = false
  }
}

function clearActiveJob() {
  resetActiveJobSelection()
}

function resetActiveJobSelection() {
  activeJobCode.value = ''
  activeJobId.value = null
  scanCode.value = ''
  scanJobCode.value = ''
  scanJobId.value = null
}

function setActiveJob(job, { showMessage = true } = {}) {
  if (!job) return
  const itemLabel = scanAction.value === 'rental_job_out' || scanAction.value === 'rental_job_in'
    ? t('scan.rental').toLowerCase()
    : t('scan.device').toLowerCase()
  activeJobCode.value = job.job_code
  activeJobId.value = job.id
  void caseSuggestionsStore.refreshJob(job.id)
  scanJobId.value = job.id
  scanJobCode.value = job.job_code
  globalCheckin.value = false
  scanCode.value = ''
  workflowDeviceSelections.value = {}
  pendingLocationForDevice.value = null
  if (showMessage) {
    scanResultMessage.value = t('scan.jobSelectedScanCodesNow', { jobCode: job.job_code, item: itemLabel })
    scanResultSuccess.value = true
  }
}

function scanJobLink(action, job = activeWorkflowJob.value) {
  return buildScanJobLink(action, job)
}

function clearMoveDestination() {
  scanZoneId.value = null
  scanCaseDeviceId.value = null
  scanZoneCode.value = ''
  scanCode.value = ''
  scanResultMessage.value = t('scan.destinationClearedStep1')
  scanResultSuccess.value = true
  focusScanCodeInput()
}

function clearComponentDestination() {
  scanComponentDeviceId.value = null
  scanCode.value = ''
  scanResultMessage.value = t('scan.componentDestinationCleared')
  scanResultSuccess.value = true
  focusScanCodeInput()
}

function focusScanCodeInput() {
  if (inputMode.value !== 'keyboard') return
  nextTick(() => {
    const input = scanCodeInputRef.value
    if (input && typeof input.focus === 'function') {
      input.focus()
    }
  })
}

// ── Tactile feedback ──────────────────────────────────────────────────────────

function haptic(pattern) {
  if (typeof navigator === 'undefined' || typeof navigator.vibrate !== 'function') return
  try {
    navigator.vibrate(pattern === 'success' ? 30 : [40, 30, 40])
  } catch {
    // vibration not supported / blocked — ignore
  }
}

function updateScannerFeedback() {
  const message = scanResultMessage.value
  if (!message) {
    scannerFeedback.value = null
    return
  }
  const ok = scanResultSuccess.value
  const device = lastLookupResult.value?.device_details
  const product = lastLookupResult.value?.product_details
  if (ok && (device || product)) {
    scannerFeedback.value = {
      type: 'success',
      icon: 'check_circle',
      label: device?.asset_tag || product?.name || t('scan.scanSuccess'),
      sublabel: device && product?.name ? product.name : (device?.status || ''),
      thumbnail: lookupProductImageUrl.value || null,
    }
  } else {
    scannerFeedback.value = {
      type: ok ? 'success' : 'error',
      icon: ok ? 'check_circle' : 'error',
      label: ok ? t('scan.scanSuccess') : t('scan.scanFailedShort'),
      sublabel: message,
    }
  }
  haptic(ok ? 'success' : 'error')
}

watch(
  () => [scanResultMessage.value, scanResultSuccess.value, lookupProductImageUrl.value],
  () => updateScannerFeedback(),
)

function firstQueryValue(value) {
  return Array.isArray(value) ? value[0] : value
}

function formatScanTime(value) {
  if (!value) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '-'
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

function trackRecentMove(response, scannedCode) {
  const assetTag = String(response?.asset_tag || scannedCode || '').trim() || t('scan.unknownDevice')
  const productName = String(response?.product_name || '').trim()
  const message = String(translateScanMessage(response) || t('scan.moved')).trim()
  const destination = moveDestinationLabel.value
  const entry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    moved_at: new Date().toISOString(),
    asset_tag: assetTag,
    product_name: productName,
    destination,
    message,
  }
  recentMovedDevices.value = [entry, ...recentMovedDevices.value].slice(0, 5)
}

function onActionChanged() {
  scanCode.value = ''
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  scannerFeedback.value = null
  workflowDeviceSelections.value = {}
  pendingLocationForDevice.value = null
  scanJobCode.value = ''
  scanJobId.value = null
  globalCheckin.value = false
  scanZoneId.value = null
  scanCaseDeviceId.value = null
  scanComponentDeviceId.value = null
  scanZoneCode.value = ''
  if (scanAction.value !== 'lookup') {
    lastLookupResult.value = null
    clearLookupProductImage()
  }
  if (scanAction.value !== 'job_in') {
    lastIntakeResult.value = null
  }
  if (scanAction.value !== 'job_out' && scanAction.value !== 'rental_job_out' && scanAction.value !== 'job_in' && scanAction.value !== 'rental_job_in') {
    clearActiveJob()
  }
  if (scanAction.value !== 'move' && scanAction.value !== 'assign_component') {
    recentMovedDevices.value = []
  }
  focusScanCodeInput()
}

function onGlobalCheckinChanged(value) {
  if (!value) {
    globalCheckinInitialCount.value = null
    globalCheckinInitialByProduct.value = null
    globalCheckinDeviceSelections.value = {}
    return
  }
  globalCheckinInitialCount.value = null
  globalCheckinInitialByProduct.value = null
  globalCheckinDeviceSelections.value = {} // set by refreshCheckedOutForIntake() watcher after fetch completes
  resetActiveJobSelection()
}

function resolveZoneIdFromCode(value) {
  const normalized = String(value || '').trim().toUpperCase()
  if (!normalized) return null
  return zoneByCode.value.get(normalized)?.id ?? null
}

function resolveCaseDeviceIdFromCode(value) {
  const normalized = String(value || '').trim().toUpperCase()
  if (!normalized) return null
  return caseDeviceByCode.value.get(normalized)?.id ?? null
}

function resolveComponentParentIdFromCode(value) {
  const normalized = String(value || '').trim().toUpperCase()
  if (!normalized) return null
  return componentParentByCode.value.get(normalized)?.id ?? null
}

function selectedOrTypedJob() {
  if (scanJobId.value) {
    return jobsStore.jobs.find(job => job.id === scanJobId.value) || null
  }
  const normalizedCode = String(scanJobCode.value || '').trim().toUpperCase()
  if (!normalizedCode) return null
  return jobsStore.jobs.find(job => String(job.job_code || '').toUpperCase() === normalizedCode) || null
}

function selectedOrTypedJobCode() {
  const job = selectedOrTypedJob()
  return job?.job_code || null
}

async function refreshCheckedOutForIntake() {
  if (scanAction.value === 'job_in') {
    if (globalCheckin.value) {
      await store.fetchCheckedOutDevices()
      // Record initial count on first global check-in fetch so progress can be shown
      if (globalCheckinInitialCount.value === null) {
        globalCheckinInitialCount.value = (store.checkedOutDevices || []).length
        const byProduct = {}
        for (const d of (store.checkedOutDevices || [])) {
          byProduct[d.product_id] = (byProduct[d.product_id] || 0) + 1
        }
        globalCheckinInitialByProduct.value = byProduct
      }
      return
    }
    const jobCode = selectedOrTypedJobCode()
    if (jobCode) {
      await store.fetchCheckedOutDevices(jobCode)
      return
    }
    // In job_in with global check-in disabled and no job selected yet, show all checked-out devices.
    await store.fetchCheckedOutDevices()
    return
  }
  if (scanAction.value === 'rental_job_in') {
    const jobCode = selectedOrTypedJobCode()
    if (jobCode) {
      await store.fetchCheckedOutDevices(jobCode)
    }
    // No jobCode yet and rental_job_in has no useful unscoped list; skip.
    return
  }
  if (scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') {
    const jobCode = activeJobCode.value || selectedOrTypedJobCode()
    if (jobCode) {
      await store.fetchCheckedOutDevices(jobCode)
    }
    // No jobCode known yet: skip unscoped fetch to avoid large response.
    return
  }
  // All other scan actions (lookup, move, assign_component, rental flows, etc.)
  // do not use the checked-out list — return early to avoid unnecessary traffic.
}

async function scanSelectedWorkflowDevice(row) {
  if (workflowActionLoadingProductId.value !== null) return
  if (scanToLocationMode.value && pendingLocationForDevice.value) return
  const selectedDeviceId = workflowDeviceSelections.value[row.product_id]
  if (isPackingJobOut() && selectedDeviceId) {
    const device = (store.devices || []).find(item => item.id === Number(selectedDeviceId))
    if (device?.asset_tag) {
      workflowActionLoadingProductId.value = row.product_id
      try {
        const outcome = await submitThroughPacking(device.asset_tag)
        // A packed device leaves the list, so don't keep it selected for the
        // next pick. Keep the selection after a rejection so it can be retried.
        if (outcome?.result?.result === 'packed' || outcome?.queued) updateWorkflowDeviceSelection(row.product_id, null)
      } finally {
        workflowActionLoadingProductId.value = null
      }
      return
    }
  }
  const jobCode = activeJobCode.value || selectedOrTypedJobCode()
  if (!selectedDeviceId) {
    scanResultMessage.value = t('scan.selectDeviceToAdd')
    scanResultSuccess.value = false
    return
  }
  if (!jobCode) {
    scanResultMessage.value = t('scan.selectJob')
    scanResultSuccess.value = false
    return
  }

  const selectedOption = (workflowDeviceOptionsByProduct.value.get(row.product_id) || []).find(option => option.value === selectedDeviceId)
  const scanCodeValue = String(selectedOption?.scan_code || '').trim()
  if (!scanCodeValue) {
    scanResultMessage.value = t('scan.unableUseSelectedDevice')
    scanResultSuccess.value = false
    return
  }

  workflowActionLoadingProductId.value = row.product_id
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    const response = await store.processScan({
      scan_code: scanCodeValue,
      action: scanAction.value,
      job_code: jobCode,
    })
    if (scanAction.value === 'job_in') {
      lastIntakeResult.value = response.success && Number(response.device_id || 0) > 0 ? response : null
      maybeSetPendingLocation(response, scanCodeValue, response.asset_tag || scanCodeValue)
    }
    void refreshJobsQuietly(response?.affected_job_ids?.length ? response.affected_job_ids : response?.job_id)
    scanResultMessage.value = scanResponseMessage(response, 'scan.scanProcessed')
    scanResultSuccess.value = !!response.success
    updateWorkflowDeviceSelection(row.product_id, null)
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    scanResultSuccess.value = false
  } finally {
    workflowActionLoadingProductId.value = null
    focusScanCodeInput()
  }
}

function translateScanMessage(response) {
  return translateScanMessageFor(t, response)
}

function translateScanError(error, fallback) {
  return translateScanErrorFor(t, error, fallback)
}

function scanResponseMessage(response, fallbackKey) {
  if (response?.queued) return t('warehouse.packing.savedOffline')
  return translateScanMessage(response) || t(fallbackKey)
}

// Reload the progress of the jobs a scan changed, in the background. The scan
// is already saved; neither the wait nor a failed refresh may hold up the next
// scan or replace its result with an error. Only those jobs' requirements are
// fetched (a case scan-in can return devices from several jobs).
async function refreshJobsQuietly(jobIds = null) {
  try {
    const ids = [...new Set([jobIds].flat().map(Number).filter(id => id > 0))]
    if (!ids.length && activeJobId.value) ids.push(Number(activeJobId.value))
    if (ids.length) await Promise.all(ids.map(id => jobsStore.fetchRequirementsForJob(id)))
    else await jobsStore.fetchAll()
  } catch {
    // realtime jobs.updated or the next load brings progress up to date
  }
}

function maybeSetPendingLocation(response, scanCodeValue, assetTagFallback) {
  if (response.success && scanToLocationMode.value && Number(response.device_id || 0) > 0) {
    pendingLocationForDevice.value = {
      scanCode: scanCodeValue,
      assetTag: assetTagFallback || scanCodeValue,
      deviceId: response.device_id,
    }
  }
}

async function checkInCheckedOutDevice(row) {
  if (checkInLoadingDeviceId.value !== null) return
  if (scanToLocationMode.value && pendingLocationForDevice.value) return
  const scanCodeValue = resolveDeviceScanCode(row)
  if (!scanCodeValue) {
    scanResultMessage.value = t('scan.unableUseSelectedDevice')
    scanResultSuccess.value = false
    return
  }
  const jobCode = activeJobCode.value || selectedOrTypedJobCode()
  if (!globalCheckin.value && !jobCode) {
    scanResultMessage.value = t('scan.selectValidJobForIntakeOrGlobal')
    scanResultSuccess.value = false
    return
  }
  checkInLoadingDeviceId.value = row.id
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    const response = await store.processScan({
      scan_code: scanCodeValue,
      action: 'job_in',
      job_code: jobCode || null,
    })
    lastIntakeResult.value = response.success && Number(response.device_id || 0) > 0 ? response : null
    maybeSetPendingLocation(response, scanCodeValue, row.asset_tag)
    void refreshJobsQuietly(response?.affected_job_ids?.length ? response.affected_job_ids : response?.job_id)
    scanResultMessage.value = scanResponseMessage(response, 'scan.scanProcessed')
    scanResultSuccess.value = !!response.success
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    scanResultSuccess.value = false
  } finally {
    checkInLoadingDeviceId.value = null
    focusScanCodeInput()
  }
}


async function scheduleMaintenanceFromLookup() {
  const lookupCode = maintenanceTargetCode.value
  if (!lookupCode) return

  saving.value = true
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    const response = await store.processScan({
      scan_code: lookupCode,
      action: 'maintenance',
      maintenance_type: scanMaintenanceType.value,
      interval_mode: scanIntervalMode.value,
      interval_value: scanIntervalValue.value,
    })
    scanResultMessage.value = scanResponseMessage(response, 'scan.maintenanceScheduled')
    scanResultSuccess.value = !!response.success
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.maintenanceScheduleFailed'))
    scanResultSuccess.value = false
  } finally {
    saving.value = false
  }
}

function readPackingLink() {
  try {
    return JSON.parse(window.localStorage.getItem(PACKING_LINK_KEY) || 'null')
  } catch {
    return null
  }
}

function writePackingLink(value) {
  packingLink.value = value
  if (value) window.localStorage.setItem(PACKING_LINK_KEY, JSON.stringify(value))
  else window.localStorage.removeItem(PACKING_LINK_KEY)
}

function linkPackingSession(session) {
  writePackingLink({ sessionId: session.session_id, jobId: session.job_id, jobCode: session.job_code, mode: session.mode || 'pack' })
  const job = jobsStore.jobs.find(item => item.id === session.job_id)
  if (job) setActiveJob(job, { showMessage: false })
  scanResultMessage.value = t('scan.packingLinked', { jobCode: session.job_code })
  scanResultSuccess.value = true
  followLinkedPickList(packingLink.value)
}

function unlinkPacking() {
  followLinkedPickList(null)
  writePackingLink(null)
  packingCompact.value = false
}

// A packing scan changes devices and job progress on the server, but the
// packing response only carries the packing snapshot. Re-read what this page
// shows, as processScan does for direct scans. A failed refresh must not turn a
// successful pack into an error.
async function refreshAfterPackingScan(jobCode, deviceIds = []) {
  await Promise.allSettled([
    deviceIds.length ? store.refreshDevicesAndProducts(deviceIds) : store.fetchAll(),
    store.fetchCheckedOutDevices(jobCode || null),
    store.fetchNewAuditLogs(100),
    refreshJobsQuietly(packingLink.value?.jobId),
    packing.refreshPickList(packingLink.value?.jobId),
  ])
}

async function submitThroughPacking(code) {
  saving.value = true
  let outcome = null
  // Clear first so an identical result ("Scanned out to job") still shows and vibrates.
  scanResultMessage.value = ''
  scanResultSuccess.value = false
  try {
    outcome = await packing.submitScan(packingLink.value.sessionId, code)
    if (!outcome.queued && needsBulkQuantity(outcome.result)) {
      // A bulk product: ask how many and send the same scan again with the quantity.
      const answer = await askBulkQuantity(outcome.result, { action: 'job_out' })
      if (!answer) {
        scanResultMessage.value = t('bulkStock.scanCancelled')
        scanCode.value = ''
        return outcome
      }
      outcome = await packing.submitScan(packingLink.value.sessionId, code, {
        scanId: outcome.result.scan_id,
        quantity: answer.quantity,
      })
    }
    if (outcome.queued) {
      scanResultMessage.value = t('warehouse.packing.savedOffline')
      scanResultSuccess.value = true
    } else {
      const result = outcome.result
      if (result.duplicate) scanResultMessage.value = t('scan.packingDuplicate')
      else if (result.result === 'already_packed') scanResultMessage.value = t('scan.packingAlreadyPacked')
      else if (result.result === 'rejected') {
        scanResultMessage.value = translateScanMessage(result)
        offerScanCandidates(code, result.candidates)
      }
      else if (result.warnings.includes('over_pack')) scanResultMessage.value = t('scan.packingOverPack', { message: translateScanMessage(result) })
      else scanResultMessage.value = t('scan.packingPacked', { message: translateScanMessage(result) })
      scanResultSuccess.value = result.result === 'packed' && !result.warnings.includes('over_pack')
    }
    scanCode.value = ''
    // In the background, so the next scan doesn't wait for the refresh.
    if (!outcome.queued) void refreshAfterPackingScan(packingLink.value?.jobCode, outcome.result?.device_ids || [])
  } catch (error) {
    const status = error?.response?.status
    const code = error?.response?.data?.message_code
    if (status === 404 || code === 'packing_session_closed' || (status === 409 && /closed/i.test(String(error?.response?.data?.detail || '')))) {
      writePackingLink(null)
      scanResultMessage.value = t('scan.packingSessionEnded')
    } else {
      scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    }
    scanResultSuccess.value = false
  } finally {
    saving.value = false
    focusScanCodeInput()
  }
  return outcome
}

// A packing session takes job-out scans; a check-in (return) session takes job-in scans.
function isPackingJobOut() {
  return Boolean(packingLink.value)
    && scanAction.value === (packingLink.value.mode === 'return' ? 'job_in' : 'job_out')
    && activeJobCode.value === packingLink.value.jobCode
}

async function runScanAction() {
  if (saving.value) return
  const code = String(scanCode.value || '').trim()

  // Intercept: if waiting for a location scan after a job_in check-in, match against zone scan codes
  if (scanToLocationMode.value && pendingLocationForDevice.value && code) {
    const zone = zoneByCode.value.get(String(code).trim().toUpperCase())
    if (!zone) {
      scanResultMessage.value = t('scan.locationScanNotFound')
      scanResultSuccess.value = false
      scanCode.value = ''
      focusScanCodeInput()
      return
    }
    saving.value = true
    scanResultMessage.value = ''
    try {
      await store.processScan({
        scan_code: pendingLocationForDevice.value.scanCode,
        action: 'move',
        zone_id: zone.id,
      })
      const jobCode = activeJobCode.value || selectedOrTypedJobCode()
      // Global check-in refreshes the unscoped list since processScan skips this for move actions.
      // The move is saved already, so a failed refresh is not an error.
      await store.fetchCheckedOutDevices(jobCode || null).catch(() => {})
      scanResultMessage.value = t('scan.deviceMovedToZone', { zone: zone.name })
      scanResultSuccess.value = true
    } catch (error) {
      scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
      scanResultSuccess.value = false
    } finally {
      pendingLocationForDevice.value = null
      saving.value = false
      scanCode.value = ''
      focusScanCodeInput()
    }
    return
  }

  if (scanAction.value === 'move' && !moveDestinationReady.value) {
    const destinationCode = String(scanZoneCode.value || code || '').trim()
    const resolvedZoneId = resolveZoneIdFromCode(destinationCode)
    const resolvedCaseDeviceId = resolveCaseDeviceIdFromCode(destinationCode)
    if (resolvedCaseDeviceId) {
      scanCaseDeviceId.value = resolvedCaseDeviceId
      scanZoneId.value = null
      scanZoneCode.value = ''
      scanCode.value = ''
      const caseDevice = (store.devices || []).find(item => item.id === resolvedCaseDeviceId)
      scanResultMessage.value = t('scan.destinationSetToCaseStep2', { case: caseDevice?.asset_tag || `#${resolvedCaseDeviceId}` })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
    if (resolvedZoneId) {
      scanZoneId.value = resolvedZoneId
      scanCaseDeviceId.value = null
      scanZoneCode.value = ''
      scanCode.value = ''
      const zone = zoneById.value.get(resolvedZoneId)
      scanResultMessage.value = t('scan.destinationSetToLocationStep2', { location: zone?.name || `${t('scan.location').toLowerCase()} #${resolvedZoneId}` })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
    scanResultMessage.value = t('scan.step1RequiredSelectDestinationOrScan')
    scanResultSuccess.value = false
    focusScanCodeInput()
    return
  }

  if (scanAction.value === 'assign_component' && !componentDestinationReady.value) {
    const parentId = resolveComponentParentIdFromCode(code)
    if (parentId) {
      scanComponentDeviceId.value = parentId
      scanCode.value = ''
      const parent = (store.devices || []).find(item => item.id === parentId)
      scanResultMessage.value = t('scan.componentDestinationSet', { device: parent?.asset_tag || `#${parentId}` })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
    scanResultMessage.value = t('scan.step1RequiredComponent')
    scanResultSuccess.value = false
    focusScanCodeInput()
    return
  }

  if ((scanAction.value === 'job_out' || scanAction.value === 'rental_job_out') && !activeJobCode.value) {
    let job = selectedOrTypedJob()
    if (!job && code) {
      const normalizedCode = code.toUpperCase()
      job = jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === normalizedCode) || null
    }
    if (!job) {
      scanResultMessage.value = t('scan.selectEnterScanValidJobCodeFirst')
      scanResultSuccess.value = false
      return
    }
    setActiveJob(job, { showMessage: false })
    scanCode.value = ''

    if (!code || code.toUpperCase() === String(job.job_code || '').toUpperCase()) {
      scanResultMessage.value = t('scan.jobSelectedScanCodesNow', { jobCode: job.job_code, item: scanAction.value === 'rental_job_out' ? t('scan.rental').toLowerCase() : t('scan.device').toLowerCase() })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
  }

  if (scanAction.value === 'job_in' && !globalCheckin.value && !activeJobCode.value) {
    let job = selectedOrTypedJob()
    if (!job && code) {
      const normalizedCode = code.toUpperCase()
      job = jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === normalizedCode) || null
    }
    if (!job) {
      scanResultMessage.value = t('scan.selectValidJobForIntakeOrGlobal')
      scanResultSuccess.value = false
      return
    }
    setActiveJob(job, { showMessage: false })
    scanCode.value = ''

    if (!code || code.toUpperCase() === String(job.job_code || '').toUpperCase()) {
      scanResultMessage.value = t('scan.jobSelectedScanCodesNow', { jobCode: job.job_code, item: t('scan.device').toLowerCase() })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
  }

  if (scanAction.value === 'rental_job_in' && !activeJobCode.value) {
    let job = selectedOrTypedJob()
    if (!job && code) {
      const normalizedCode = code.toUpperCase()
      job = jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === normalizedCode) || null
    }
    if (!job) {
      scanResultMessage.value = t('scan.selectValidJobForRentalIntake')
      scanResultSuccess.value = false
      return
    }
    setActiveJob(job, { showMessage: false })
    scanCode.value = ''

    if (!code || code.toUpperCase() === String(job.job_code || '').toUpperCase()) {
      scanResultMessage.value = t('scan.jobSelectedScanCodesNow', { jobCode: job.job_code, item: t('scan.rental').toLowerCase() })
      scanResultSuccess.value = true
      focusScanCodeInput()
      return
    }
  }

  if (!code) {
    scanResultMessage.value = RENTAL_SCAN_ACTIONS.includes(scanAction.value)
      ? t('scan.scanOrTypeRentalCodeFirst')
      : t('scan.scanOrTypeDeviceCodeFirst')
    scanResultSuccess.value = false
    focusScanCodeInput()
    return
  }

  if (isPackingJobOut()) {
    await submitThroughPacking(code)
    return
  }

  scanResultMessage.value = ''
  scanResultSuccess.value = false
  saving.value = true
  try {
    const payload = {
      scan_code: code,
      action: scanAction.value,
      zone_id: scanAction.value === 'move' ? scanZoneId.value : null,
      case_device_id: scanAction.value === 'move' ? scanCaseDeviceId.value : null,
      parent_component_device_id: scanAction.value === 'assign_component' ? scanComponentDeviceId.value : null,
      job_code: scanAction.value === 'job_in' && globalCheckin.value
        ? null
        : activeJobCode.value,
    }
    // Offline, the server can't ask how many: ask first for a known bulk product.
    const offlineBulk = !isOnline() && BULK_SCAN_ACTIONS.includes(scanAction.value) ? findBulkProductByCode(store.products, code) : null
    let response = offlineBulk
      ? { success: false, message_code: 'bulk_quantity_required', product_id: offlineBulk.id, product_name: offlineBulk.name, on_hand: offlineBulk.on_hand_quantity ?? null }
      : await store.processScan(payload)
    if (needsBulkQuantity(response)) {
      const answer = await askBulkQuantity(response, {
        action: scanAction.value,
        zones: store.zones,
        presetToZoneId: scanAction.value === 'move' ? scanZoneId.value : null,
      })
      if (!answer) {
        scanResultMessage.value = t('bulkStock.scanCancelled')
        scanResultSuccess.value = false
        scanCode.value = ''
        return
      }
      response = await store.processScan({
        ...payload,
        quantity: answer.quantity,
        from_zone_id: answer.from_zone_id,
        zone_id: answer.zone_id ?? payload.zone_id,
      })
    }
    if (!response.success) offerScanCandidates(code, response.candidates)
    if (response.success) {
      lastLookupCode.value = response.asset_tag || code
      lastLookupResult.value = response
      if (response.product_details?.id) fetchLookupProductImage(response.product_details.id)
    }
    if (scanAction.value === 'job_in') {
      lastIntakeResult.value = response.success && Number(response.device_id || 0) > 0 ? response : null
      maybeSetPendingLocation(response, code, response.asset_tag)
    }
    if (scanAction.value === 'job_out' || scanAction.value === 'rental_job_out' || scanAction.value === 'job_in' || scanAction.value === 'rental_job_in') {
      void refreshJobsQuietly(response?.affected_job_ids?.length ? response.affected_job_ids : response?.job_id)
    }
    scanResultMessage.value = response.success
      ? scanResponseMessage(response, 'scan.scanProcessed')
      : (translateScanMessage(response) || t('scan.scanFailed'))
    scanResultSuccess.value = !!response.success
    if ((scanAction.value === 'move' || scanAction.value === 'assign_component') && response.success) {
      trackRecentMove(response, code)
    }
    scanCode.value = ''
  } catch (error) {
    scanResultMessage.value = translateScanError(error, t('scan.scanFailed'))
    scanResultSuccess.value = false
  } finally {
    saving.value = false
    focusScanCodeInput()
  }
}

async function startCameraScan() {
  cameraError.value = ''
  cameraRunning.value = false
  if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) {
    cameraError.value = t('scan.cameraApiNotSupported')
    return
  }
  if (typeof window.BarcodeDetector === 'undefined') {
    cameraError.value = t('scan.barcodeDetectionNotSupported')
    return
  }

  try {
    const fallbackFormats = ['qr_code', 'code_128', 'code_39', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'itf', 'data_matrix', 'aztec', 'pdf417']
    let formats = fallbackFormats
    try {
      const supported = await window.BarcodeDetector.getSupportedFormats()
      if (Array.isArray(supported) && supported.length) formats = supported
    } catch {
      // use fallback formats
    }
    let detector
    try {
      detector = new window.BarcodeDetector({ formats })
    } catch {
      // Fall back to no formats parameter if not supported
      detector = new window.BarcodeDetector()
    }
    cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
    const video = videoRef.value
    if (!video) {
      for (const track of cameraStream.getTracks()) track.stop()
      cameraStream = null
      return
    }
    try {
      video.srcObject = cameraStream
      await video.play()
    } catch (error) {
      for (const track of cameraStream.getTracks()) track.stop()
      cameraStream = null
      throw error
    }
    cameraRunning.value = true

    cameraTimer = setInterval(async () => {
      if (!video || inputMode.value !== 'camera' || saving.value || cameraDetectInFlight) return
      cameraDetectInFlight = true
      try {
        const barcodes = await detector.detect(video)
        if (!cameraDetectInFlight || inputMode.value !== 'camera') return
        if (saving.value) return
        if (barcodes?.length) {
          const raw = String(barcodes[0].rawValue || '').trim()
          if (raw) {
            const now = Date.now()
            if (shouldSuppressDuplicateCameraScan({
              lastCode: lastCameraScanCode,
              lastAt: lastCameraScanAt,
              code: raw,
              now,
              cooldownMs: CAMERA_REPEAT_SUPPRESSION_MS,
            })) return
            lastCameraScanCode = raw
            scanCode.value = raw
            try {
              await runScanAction()
            } finally {
              lastCameraScanAt = Date.now()
            }
          }
        }
      } catch {
        // ignore transient detect errors
      } finally {
        cameraDetectInFlight = false
      }
    }, 450)
  } catch {
    cameraError.value = t('scan.unableStartCameraScanner')
  }
}

function stopCameraScan() {
  if (cameraTimer) {
    clearInterval(cameraTimer)
    cameraTimer = null
  }
  cameraDetectInFlight = false
  if (cameraStream) {
    const tracks = cameraStream.getTracks ? cameraStream.getTracks() : []
    for (const track of tracks) track.stop()
    cameraStream = null
  }
  cameraRunning.value = false
  lastCameraScanCode = ''
  lastCameraScanAt = 0
}

async function startNfcScan() {
  nfcError.value = ''
  nfcRunning.value = false
  if (typeof window.NDEFReader === 'undefined') {
    nfcError.value = t('scan.webNfcNotSupported')
    return
  }
  stopNfcScan()
  const controller = new AbortController()
  try {
    nfcReader = new window.NDEFReader()
    nfcAbort = controller
    const onSerial = createNfcReadQueue(async (serial) => {
      if (nfcAbort !== controller) return
      while (saving.value) await new Promise(resolve => setTimeout(resolve, 100))
      if (nfcAbort !== controller) return
      scanCode.value = serial
      await runScanAction()
    })
    nfcReader.onreading = (event) => { void onSerial(event.serialNumber) }
    await nfcReader.scan({ signal: controller.signal })
    nfcRunning.value = true
  } catch {
    if (nfcAbort === controller) nfcError.value = t('scan.unableStartNfcScanner')
  }
}

function stopNfcScan() {
  // Dropping the reader reference does not stop the browser's NFC scan; only
  // aborting does. Without this, taps kept scanning after switching mode.
  if (nfcAbort) nfcAbort.abort()
  nfcAbort = null
  if (nfcReader) nfcReader.onreading = null
  nfcReader = null
  nfcRunning.value = false
}

function onInputModeChanged() {
  if (inputMode.value === 'camera' && !supportsCamera.value) {
    inputMode.value = 'keyboard'
  }
  if (inputMode.value === 'nfc' && !supportsNfc.value) {
    inputMode.value = 'keyboard'
  }

  if (inputMode.value === 'keyboard') {
    stopCameraScan()
    stopNfcScan()
    focusScanCodeInput()
    return
  }
  if (inputMode.value === 'camera') {
    stopNfcScan()
    startCameraScan()
    return
  }
  stopCameraScan()
  startNfcScan()
}

async function applyRouteContext() {
  const nextAction = String(firstQueryValue(route.query.action) || '').trim()
  const nextJobId = Number(firstQueryValue(route.query.jobId) || 0)
  const nextJobCode = String(firstQueryValue(route.query.jobCode) || '').trim().toUpperCase()
  if (!nextAction && !nextJobId && !nextJobCode) return
  if (applyingRouteContext.value) return

  applyingRouteContext.value = true
  try {
    if (['job_out', 'job_in', 'rental_job_out', 'rental_job_in'].includes(nextAction) && scanAction.value !== nextAction) {
      onScanVariantChanged(nextAction)
    }

    if (['job_out', 'job_in', 'rental_job_out', 'rental_job_in'].includes(scanAction.value)) {
      const job = nextJobId > 0
        ? (jobsStore.jobs.find(item => item.id === nextJobId) || null)
        : jobsStore.jobs.find(item => String(item.job_code || '').toUpperCase() === nextJobCode) || null
      if (job) {
        setActiveJob(job, { showMessage: false })
      }
    }

    const { action, jobId, jobCode, ...nextQuery } = route.query
    await router.replace({ path: '/scan', query: nextQuery })
  } finally {
    applyingRouteContext.value = false
  }
}

onMounted(async () => {
  if (inputMode.value === 'camera' && !supportsCamera.value) {
    inputMode.value = 'keyboard'
  }
  if (inputMode.value === 'nfc' && !supportsNfc.value) {
    inputMode.value = 'keyboard'
  }
  await loadData()
  await packing.loadActiveSessions()
  // A link to a session that has since closed would fail every job-out scan, so drop it.
  if (packingLink.value && packing.sessionsLoaded && !packing.activeSessions.some(item => item.session_id === packingLink.value.sessionId)) {
    writePackingLink(null)
  }
  const followJobId = Number(firstQueryValue(route.query.packingJob) || 0)
  const followMode = firstQueryValue(route.query.packingMode) || 'pack'
  const session = packing.activeSessions.find(item => item.job_id === followJobId && (item.mode || 'pack') === followMode)
  if (session) linkPackingSession(session)
  else followLinkedPickList(packingLink.value)
  if (typeof window !== 'undefined') {
    window.addEventListener('keydown', onGlobalScanHotkey)
  }
  const linkChoseContext = ['action', 'jobId', 'jobCode'].some(key => firstQueryValue(route.query[key]))
  await applyRouteContext()
  if (!linkChoseContext && !packingLink.value) restoreScanContext()
  scanContextRestored = true
  focusScanCodeInput()
})

// Remember the action and job on this device (see utils/scan-jobs.js). Not
// written until the saved one has been restored, or the initial Lookup would
// overwrite it.
let scanContextRestored = false
function restoreScanContext() {
  const restored = restorableScanContext(readScanContext(), jobsStore.jobs)
  if (!restored) return
  if (restored.action !== scanAction.value) onScanVariantChanged(restored.action)
  if (restored.job) setActiveJob(restored.job, { showMessage: false })
}
watch([scanAction, activeJobId], ([action, jobId]) => {
  if (!scanContextRestored) return
  writeScanContext({ action, jobId: jobId || null })
})

// While Scan follows a packing session, check in like packing mode does so this
// phone shows under "Devices here" on the packing board.
const PACKING_PRESENCE_INTERVAL_MS = 20000
let packingPresenceTimer = null
function stopPackingPresence() {
  if (packingPresenceTimer) clearInterval(packingPresenceTimer)
  packingPresenceTimer = null
}
watch(
  () => packingLink.value?.sessionId || null,
  (sessionId) => {
    stopPackingPresence()
    if (!sessionId) return
    void packing.postPresence(sessionId)
    packingPresenceTimer = setInterval(() => { void packing.postPresence(sessionId) }, PACKING_PRESENCE_INTERVAL_MS)
  },
  { immediate: true },
)

watch([scanAction, globalCheckin, scanJobId, scanJobCode], async () => {
  await refreshCheckedOutForIntake()
})

watch(scanToLocationMode, (enabled) => {
  if (enabled) return
  pendingLocationForDevice.value = null
})

watch(scanZoneId, (value) => {
  if (scanAction.value !== 'move') return
  if (!value) return
  scanCaseDeviceId.value = null
})

watch(scanCaseDeviceId, (value) => {
  if (scanAction.value !== 'move') return
  if (!value) return
  scanZoneId.value = null
})

watch([scanAction, scanJobId], () => {
  if (scanAction.value !== 'job_out' && scanAction.value !== 'rental_job_out' && scanAction.value !== 'job_in' && scanAction.value !== 'rental_job_in') return
  if (activeJobCode.value) return
  if (!scanJobId.value) return
  if (scanAction.value === 'job_in' && globalCheckin.value) return

  const job = jobsStore.jobs.find(item => item.id === scanJobId.value)
  if (!job) return
  setActiveJob(job)
  focusScanCodeInput()
})

watch(
  () => [route.query.action, route.query.jobId, route.query.jobCode],
  async ([nextAction, nextJobId, nextJobCode]) => {
    if (applyingRouteContext.value) return
    if (!nextAction && !nextJobId && !nextJobCode) return
    await applyRouteContext()
  }
)

// The jobs list is fetched asynchronously. A direct /scan?jobId=... link can be
// processed before it arrives, so resolve the active job again once jobs load
// and fetch its case suggestions.
watch(
  () => jobsStore.jobs,
  () => {
    if (activeJobId.value) return
    if (!['job_out', 'job_in', 'rental_job_out', 'rental_job_in'].includes(scanAction.value)) return
    const jobId = Number(firstQueryValue(route.query.jobId) || scanJobId.value || 0)
    const code = String(firstQueryValue(route.query.jobCode) || scanJobCode.value || '').trim().toUpperCase()
    const job = jobsStore.jobs.find(item => (
      jobId > 0 ? item.id === jobId : Boolean(code) && String(item.job_code || '').toUpperCase() === code
    ))
    if (job) setActiveJob(job, { showMessage: false })
  }
)

onBeforeUnmount(() => {
  releaseWorkflowPick?.()
  releaseWorkflowPick = null
  releaseLinkedLights?.()
  releaseLinkedLights = null
  releasePickList?.()
  releasePickList = null
  if (typeof window !== 'undefined') {
    window.removeEventListener('keydown', onGlobalScanHotkey)
  }
  stopCameraScan()
  stopNfcScan()
  stopPackingPresence()
  clearLookupProductImage()
})
</script>

<style scoped>
.scan-page {
  background: radial-gradient(1100px 420px at 8% -20%, rgba(63, 135, 63, 0.26), transparent),
    radial-gradient(900px 440px at 100% 0%, rgba(24, 34, 40, 0.28), transparent);
}

/* The scanner itself reads best at a moderate width, but the job pick list
   has many columns (and a device picker) that were cut off at 1100px on a
   PC. Let the shell grow and keep only the scanner cards at 1100px. */
.scan-shell {
  max-width: 1600px;
  margin: 0 auto;
}

.scan-shell > .scanner-card,
.scan-shell > .packing-link-card {
  max-width: 1100px;
  margin-left: auto;
  margin-right: auto;
}

.workflow-device-picker {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
}

.workflow-device-picker .q-select {
  min-width: 220px;
  flex: 1 1 auto;
}

.scanner-card {
  background: linear-gradient(155deg, rgba(24, 34, 40, 0.97), rgba(17, 24, 29, 0.96));
  border: 1px solid rgba(63, 135, 63, 0.26);
  border-radius: 18px;
}

.scanner-icon-wrap {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 78px;
  height: 78px;
  border-radius: 18px;
  background: linear-gradient(135deg, var(--ec-primary), #2f6b30);
}

.step-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
}

.step-item {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.step-dot {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
}

.step-active {
  color: #7dd77d;
}

.step-active .step-dot {
  background: var(--ec-primary);
  color: #fff;
}

.step-done {
  color: #22c55e;
}

.step-done .step-dot {
  background: #22c55e;
  color: #fff;
}

.step-pending {
  color: var(--ec-text-secondary);
}

.step-pending .step-dot {
  background: #4b5563;
  color: #fff;
}

.step-line {
  width: 56px;
  height: 2px;
  background: rgba(63, 135, 63, 0.4);
}

.camera-wrap {
  position: relative;
  border: 1px solid rgba(63, 135, 63, 0.36);
  border-radius: 12px;
  overflow: hidden;
  background: #000;
}

.camera-video {
  width: 100%;
  height: 260px;
  object-fit: cover;
}

.camera-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.45);
}

.nfc-wrap {
  border: 1px dashed rgba(63, 135, 63, 0.42);
  border-radius: 12px;
  padding: 20px;
  background: rgba(63, 135, 63, 0.07);
}

.lookup-details-card {
  background: var(--scan-lookup-bg, rgba(15, 21, 26, 0.65));
}

.recent-moves-card {
  background: var(--scan-panel-bg, rgba(255, 255, 255, 0.96));
  color: var(--scan-panel-text, #111827);
}

.recent-moves-help {
  color: var(--scan-panel-caption, #4b5563);
}

.recent-moves-card :deep(.q-item__label) {
  color: var(--scan-panel-text, #111827);
}

.recent-moves-card :deep(.q-item__label--caption) {
  color: var(--scan-panel-caption, #4b5563);
}

.lookup-row {
  display: grid;
  grid-template-columns: minmax(160px, 240px) 1fr;
  gap: 8px;
  padding: 2px 0;
}

.lookup-label {
  color: var(--scan-lookup-label, #9ca3af);
  text-transform: capitalize;
}

.lookup-value {
  color: var(--scan-lookup-value, #e5e7eb);
  word-break: break-word;
}

:global(body.body--light) {
  --scan-lookup-bg: rgba(255, 255, 255, 0.95);
  --scan-lookup-label: #4b5563;
  --scan-lookup-value: #111827;
  --scan-panel-bg: rgba(255, 255, 255, 0.96);
  --scan-panel-text: #111827;
  --scan-panel-caption: #4b5563;
}

:global(body.body--dark) {
  --scan-lookup-bg: rgba(15, 21, 26, 0.65);
  --scan-lookup-label: #9ca3af;
  --scan-lookup-value: #e5e7eb;
  --scan-panel-bg: rgba(15, 21, 26, 0.78);
  --scan-panel-text: #e5e7eb;
  --scan-panel-caption: #c7d2df;
}

.lookup-maintenance-item {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 4px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}

.checked-out-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 10px;
}
@media (min-width: 600px) {
  .checked-out-grid {
    grid-template-columns: 1fr 1fr;
  }
}

.checked-out-card {
  background: rgba(255, 255, 255, 0.96);
}

/* Tactile sizing — touch targets >= 64px for primary actions */
.scan-submit-btn {
  min-height: 64px;
  font-size: 1rem;
}

.scan-shell .q-btn-toggle .q-btn {
  min-height: 64px;
}

.scan-shell .q-toggle {
  min-height: 56px;
}
</style>

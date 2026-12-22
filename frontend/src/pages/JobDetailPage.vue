<template>
  <q-page class="q-pa-md ec-page">
    <div class="row items-center q-col-gutter-sm q-mb-md">
      <div class="col-auto">
        <q-btn flat icon="arrow_back" :label="isPhone ? undefined : t('jobs.backToJobs')" @click="goBack" />
      </div>
      <div class="col" style="min-width: auto;">
        <div class="ec-page-title text-no-wrap">{{ isNewJob ? t('jobs.newJob') : (currentJob?.job_code || t('jobs.viewJob')) }}</div>
      </div>
      <div class="col-auto" style="margin-left: auto;" v-if="authStore.canEdit && !isNewJob">
        <q-btn
          color="secondary"
          outline
          icon="description"
          :label="isPhone ? undefined : t('reports.export')"
          class="q-mr-sm"
          @click="showExportDialog = true"
        />
        <q-btn
          v-if="stagewireReady"
          color="secondary"
          outline
          icon="open_in_new"
          :label="isPhone ? undefined : t('jobs.openInStagewire')"
          class="q-mr-sm"
          :disable="!currentJob?.id"
          @click="openInStagewire"
        />
        <q-btn
          v-if="modulesStore.isOn('purchasing')"
          color="primary"
          outline
          icon="receipt_long"
          :label="isPhone ? undefined : t('purchasing.createPo')"
          class="q-mr-sm"
          @click="openJobPo"
        />
        <q-btn
          v-if="modulesStore.isOn('purchasing')"
          color="secondary"
          outline
          icon="playlist_add"
          :label="isPhone ? undefined : t('purchasing.addToPo')"
          class="q-mr-sm"
          @click="openAddToPo"
        />
        <AutoSaveStatus :session-key="autoForm.key.value" />
        <UndoRedoBar
          :session-key="autoForm.key.value"
          @undo="requestUndo"
          @redo="requestRedo"
          @history="autoHistoryOpen = true"
        />
      </div>
      <div class="col-auto" style="margin-left: auto;" v-if="authStore.canEdit && isNewJob">
        <q-btn
          color="primary"
          unelevated
          :label="isPhone ? t('app.actions.create') : t('jobs.create')"
          :loading="saving"
          @click="createJob()"
        />
      </div>
    </div>

    <div v-if="pageLoading" class="row justify-center q-py-xl">
      <q-spinner color="primary" size="48px" />
    </div>

    <div v-else-if="!isNewJob && !currentJob" class="q-gutter-md">
      <q-banner class="bg-warning text-dark rounded-borders">
        {{ t('jobs.jobNotFound') }}
      </q-banner>
      <q-btn color="primary" unelevated :label="t('jobs.backToJobs')" @click="goBack" />
    </div>

    <div v-else class="column q-gutter-md" :class="{ 'q-pb-xl': isPhone && authStore.canEdit && isNewJob }">
      <q-card class="ec-card">
        <q-card-section>
          <div class="row q-col-gutter-md items-start">
            <div class="col-12 col-md">
              <div class="row items-center q-gutter-sm q-mb-sm">
                <div class="text-h6">{{ currentJob?.job_code }}</div>
                <q-badge v-if="currentJob" :color="statusColor(currentJob.status)" :label="statusLabel(currentJob.status)" />
              </div>
              <div class="text-body1 q-mb-sm">{{ currentJob?.description || t('jobs.noDescription') }}</div>
              <div class="text-caption text-grey-7">{{ t('jobs.customer') }}: {{ companyDisplayName }}</div>
              <div class="text-caption text-grey-7">{{ t('jobs.venue') }}: {{ venueDisplayName }}</div>
              <div v-if="modulesStore.isOn('projects')" class="text-caption text-grey-7">{{ t('jobs.project') }}: {{ projectDisplayName }}</div>
              <div class="text-caption text-grey-7">{{ formattedDateRange }}</div>
              <div class="row q-gutter-sm q-mt-sm">
                <q-btn
                  v-if="twentyJobUrl"
                  flat
                  dense
                  no-caps
                  color="primary"
                  icon="open_in_new"
                  :label="isPhone ? undefined : t('jobs.openInTwenty')"
                  :href="twentyJobUrl"
                  target="_blank"
                />
                <q-btn
                  v-if="productionPlannerUrl"
                  flat
                  dense
                  no-caps
                  color="accent"
                  icon="open_in_new"
                  :label="isPhone ? undefined : t('jobs.openInPP')"
                  :href="productionPlannerUrl"
                  target="_blank"
                />
                <q-btn
                  v-if="productionplannerEnabled"
                  flat
                  dense
                  no-caps
                  color="accent"
                  icon="sync"
                  :label="isPhone ? undefined : t('jobs.syncToPP')"
                  :loading="productionPlannerSyncLoading"
                  @click="syncToProductionPlanner"
                />
              </div>
            </div>
            <div v-if="currentJob?.linked_records?.length" class="col-12">
              <JobLinkedRecords
                :records="currentJob.linked_records"
                :twenty-base-url="twentyConfig?.base_url || ''"
                :instance-labels="eventoryInstanceLabels"
              />
            </div>
            <div class="col-12 col-md-auto">
              <div v-if="authStore.canScan" class="row q-gutter-sm" data-tour="job-scan">
                <q-btn
                  color="primary"
                  outline
                  icon="shopping_cart_checkout"
                  :label="t('scan.scanOutJob')"
                  :to="buildScanJobLink('job_out', currentJob)"
                />
                <q-btn
                  color="primary"
                  outline
                  icon="assignment_return"
                  :label="t('scan.scanInJob')"
                  :to="buildScanJobLink('job_in', currentJob)"
                />
              </div>
            </div>
          </div>
        </q-card-section>
      </q-card>

      <q-card class="ec-card">
        <q-card-section class="row items-center q-col-gutter-sm">
          <div class="col">
            <div class="text-h6">{{ t('jobs.viewJob') }}</div>
          </div>
        </q-card-section>
        <q-card-section class="q-pt-none">
          <q-banner v-if="showMarkCompleted" dense rounded class="bg-green-1 text-dark q-mb-sm">
            <template #avatar><q-icon name="task_alt" color="positive" /></template>
            {{ t('jobs.everythingBack') }}
            <template #action>
              <q-btn flat dense no-caps color="positive" :label="t('jobs.markCompleted')" @click="onStatusPicked('completed')" />
            </template>
          </q-banner>
          <q-form ref="formRef" @submit.prevent="onFormSubmit">
            <div class="row q-col-gutter-sm">
              <div class="col-12 col-md-6">
                <q-input
                  v-model="form.job_code"
                  v-on="autoForm.typed('job_code')"
                  :label="t('jobs.jobCode')"
                  outlined
                  dense
                  :disable="!authStore.canEdit"
                  :rules="[v => !!v || t('common.required')]"
                >
                  <template #append>
                    <q-btn v-if="authStore.canEdit" flat dense no-caps color="primary" icon="autorenew" :aria-label="t('jobs.generate')" :loading="generatingJobCode" @click="generateJobCode(true)" />
                  </template>
                </q-input>
              </div>
              <div class="col-12 col-md-6">
                <q-select
                  :model-value="form.status"
                  data-tour="job-status"
                  :options="statusOptions"
                  :label="t('jobs.status')"
                  outlined
                  dense
                  emit-value
                  map-options
                  :disable="!authStore.canEdit"
                  :rules="[v => !!v || t('common.required')]"
                  @update:model-value="onStatusPicked"
                />
              </div>
            </div>

            <q-input
              v-model="form.description"
              v-on="autoForm.textarea('description')"
              :label="t('jobs.description')"
              data-tour="job-description"
              type="textarea"
              autogrow
              outlined
              dense
              class="q-mt-sm"
              :disable="!authStore.canEdit"
            />

            <div class="row q-col-gutter-sm q-mt-sm">
              <div class="col-12 col-md-4">
                <q-select
                  v-model="form.company_id"
                  v-on="autoForm.discrete('company_id')"
                  :options="filteredCompanyOptions"
                  data-tour="job-company"
                  :label="t('jobs.company')"
                  outlined
                  dense
                  clearable
                  use-input
                  fill-input
                  hide-selected
                  input-debounce="0"
                  emit-value
                  map-options
                  :disable="!authStore.canEdit"
                  @filter="filterCompanyOptions"
                >
                  <template #after>
                    <q-btn v-if="authStore.canEdit" flat round dense icon="add" :aria-label="t('companies.newCompany')" color="primary" size="sm" @click="companyCreateDialogOpen = true" />
                  </template>
                </q-select>
              </div>
              <div class="col-12 col-md-4">
                <q-select
                  v-model="form.contact_person_id"
                  v-on="autoForm.discrete('contact_person_id')"
                  :options="filteredPersonOptions"
                  data-tour="job-person"
                  :label="t('jobs.contactPerson')"
                  outlined
                  dense
                  clearable
                  use-input
                  fill-input
                  hide-selected
                  input-debounce="0"
                  emit-value
                  map-options
                  :disable="!authStore.canEdit"
                  @filter="filterPersonOptions"
                >
                  <template #after>
                    <q-btn v-if="authStore.canEdit" flat round dense icon="add" :aria-label="t('persons.newPerson')" color="primary" size="sm" @click="personCreateDialogOpen = true" />
                  </template>
                </q-select>
              </div>
            </div>
            <div class="row q-col-gutter-sm q-mt-sm">
              <div class="col-12 col-md-6">
                <q-select
                  v-model="form.venue_id"
                  v-on="autoForm.discrete('venue_id')"
                  :options="filteredVenueOptions"
                  :label="t('jobs.venue')"
                  outlined
                  dense
                  clearable
                  use-input
                  fill-input
                  hide-selected
                  input-debounce="0"
                  emit-value
                  map-options
                  :disable="!authStore.canEdit"
                  @filter="filterVenueOptions"
                >
                  <template #after>
                    <q-btn v-if="authStore.canEdit" flat round dense icon="add" :aria-label="t('venues.newVenue')" color="primary" size="sm" @click="venueCreateDialogOpen = true" />
                  </template>
                </q-select>
              </div>
              <div v-if="sitesStore.multiSite" class="col-12 col-md-6">
                <JobSiteSelect v-model="form.site_id" v-on="autoForm.discrete('site_id')" :disable="!authStore.canEdit" />
              </div>
              <div class="col-12 col-md-6">
                <JobOwnerSelect v-model="form.owner_id" v-on="autoForm.discrete('owner_id')" :disable="!authStore.canEdit" />
              </div>
            </div>

            <div class="row q-col-gutter-sm q-mt-sm">
              <div v-if="modulesStore.isOn('projects')" class="col-12 col-md-6">
                <q-select
                  v-model="form.project_id"
                  v-on="autoForm.discrete('project_id')"
                  :options="projectOptions"
                  :label="t('jobs.project')"
                  outlined
                  dense
                  clearable
                  emit-value
                  map-options
                  :disable="!authStore.canEdit"
                />
              </div>
              <div class="col-12 col-md-6">
                <q-input
                  v-model="form.location_in_venue"
                  v-on="autoForm.typed('location_in_venue')"
                  :label="t('jobs.locationInVenue')"
                  outlined
                  dense
                  clearable
                  :disable="!authStore.canEdit"
                />
              </div>
            </div>

            <div class="row q-col-gutter-sm q-mt-sm">
              <div class="col-12 col-md-6">
                <q-input ref="startDateRef" v-model="form.start_date" v-on="autoForm.typed('start_date')" :label="t('jobs.startDate')" type="date" outlined dense :disable="!authStore.canEdit" />
              </div>
              <div class="col-12 col-md-6">
                <q-input ref="endDateRef" v-model="form.end_date" v-on="autoForm.typed('end_date')" :label="t('jobs.endDate')" type="date" outlined dense :disable="!authStore.canEdit" :error="datesWrong" :error-message="t('inputErrors.datesReversed')" hide-bottom-space />
              </div>
            </div>

            <div v-if="authStore.canSeeFinances" class="row q-col-gutter-sm q-mt-sm">
              <div class="col-12 col-md-4">
                <CalcInput live nullable
                  v-model="form.sales_price"
                  v-on="autoForm.typed('sales_price')"
                  :label="t('jobs.salesPrice')"
                  :suffix="activeCurrencyCode"
                  :min="0"
                  outlined
                  dense
                  :disable="!authStore.canEdit"
                />
              </div>
              <div class="col-12 col-md-4 flex items-center">
                <q-toggle v-model="form.invoice_paid" v-on="autoForm.discrete('invoice_paid')" :label="t('jobs.invoicePaid')" :disable="!authStore.canEdit" />
              </div>
              <div class="col-12 col-md-4">
                <q-input
                  v-model="form.invoice_paid_at"
                  v-on="autoForm.typed('invoice_paid_at')"
                  :label="t('jobs.invoicePaidAt')"
                  type="date"
                  outlined
                  dense
                  :disable="!authStore.canEdit || !form.invoice_paid"
                />
              </div>
            </div>

            <q-input
              v-model="form.notes"
              v-on="autoForm.textarea('notes')"
              :label="t('jobs.notes')"
              type="textarea"
              autogrow
              outlined
              dense
              class="q-mt-sm"
              :disable="!authStore.canEdit"
            />

            <div class="q-mt-sm">
              <q-toggle
                v-model="form.email_notifications_enabled"
                v-on="autoForm.discrete('email_notifications_enabled')"
                :label="t('jobs.emailNotificationsEnabled')"
                :disable="!authStore.canEdit"
              />
            </div>
          </q-form>
        </q-card-section>
      </q-card>

      <q-card v-if="selectedVenueMapEmbedUrl" class="ec-card">
        <q-card-section>
          <div class="text-subtitle2 q-mb-sm">{{ t('jobs.venue') }}</div>
          <div class="rounded-borders overflow-hidden" style="height: 300px">
            <iframe :src="selectedVenueMapEmbedUrl" width="100%" height="100%" style="border:0" allowfullscreen loading="lazy" />
          </div>
          <q-btn flat dense no-caps color="primary" icon="open_in_new" :label="t('jobs.openVenueMap')" :href="selectedVenueMapLink" target="_blank" class="q-mt-sm" />
        </q-card-section>
      </q-card>

      <q-card class="ec-card">
        <q-card-section class="row items-center justify-between q-col-gutter-sm">
          <div class="col">
            <div class="text-subtitle2">{{ t('jobs.customFieldValues') }}</div>
          </div>
          <div class="col-auto" v-if="authStore.canEdit">
            <q-btn flat dense no-caps color="primary" icon="edit" :label="t('jobs.editCustomFields')" @click="customFieldsDialogOpen = true" />
          </div>
        </q-card-section>
        <q-card-section class="q-pt-none" v-if="jobFieldRows.length">
          <q-list bordered separator class="rounded-borders">
            <q-item v-for="field in jobFieldRows" :key="field.field_definition_id">
              <q-item-section>
                <q-item-label>{{ customFieldLabel(field.label) }}</q-item-label>
                <q-item-label caption>{{ formatFieldValue(field) }}</q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
        </q-card-section>
        <q-card-section class="q-pt-none" v-else>
          <div class="text-caption text-grey-7">{{ t('jobs.noJobCustomFields') }}</div>
        </q-card-section>
      </q-card>

      <EntityAttachmentsPanel
        entity-type="job"
        :entity-id="currentJob?.id || null"
        :title="t('jobs.jobDocuments')"
        default-category="job-document"
      />

      <q-card class="ec-card">
        <q-card-section class="row items-center justify-between q-col-gutter-sm">
          <div class="col">
            <div class="text-h6">{{ t('jobs.productRequirements') }}</div>
            <div class="text-caption text-grey-7">{{ t('jobs.pickList') }}</div>
          </div>
          <div class="col-auto row q-gutter-sm">
            <q-btn v-if="hasReclaimable" flat dense no-caps color="primary" icon="recycling" :label="isPhone ? undefined : t('cases.reclaimableTitle')" @click="reclaimableDialogOpen = true" />
            <q-btn v-if="authStore.canEdit" color="primary" unelevated icon="add" :label="isPhone ? undefined : t('jobs.addProductRequirements')" data-tour="job-requirements" @click="requirementDialogOpen = true" />
          </div>
        </q-card-section>

        <q-card-section class="q-pt-none">
          <div class="text-subtitle2 q-mb-sm">{{ t('jobs.requirementsSummary') }}</div>
          <div v-if="ownerBreakdown.length" class="q-mb-md">
            <div class="text-caption text-grey-7 q-mb-xs">{{ t('jobs.ownerBreakdown') }}</div>
            <div class="row q-gutter-xs">
              <q-badge
                v-for="item in ownerBreakdown"
                :key="item.ownerId || 'none'"
                color="deep-purple"
                text-color="white"
                :label="`${item.name}: ${item.quantity}`"
              />
            </div>
          </div>
          <div class="row q-col-gutter-sm q-mb-md">
            <div class="col-12 col-sm-6 col-lg-3">
              <q-card flat bordered class="ec-card q-pa-sm">
                <div class="ec-metric-label">{{ t('jobs.totalWeight') }}</div>
                <div class="ec-metric-value">{{ t('jobs.weightKg', { value: formatDecimal(summaryTotals.weightKg) }) }}</div>
              </q-card>
            </div>
            <div class="col-12 col-sm-6 col-lg-3">
              <q-card flat bordered class="ec-card q-pa-sm">
                <div class="ec-metric-label">{{ t('jobs.totalVolume') }}</div>
                <div class="ec-metric-value">{{ t('jobs.volumeM3', { value: formatDecimal(summaryTotals.volumeM3) }) }}</div>
              </q-card>
            </div>
            <div v-if="authStore.canSeeFinances" class="col-12 col-sm-6 col-lg-3">
              <q-card flat bordered class="ec-card q-pa-sm">
                <div class="ec-metric-label">{{ t('jobs.totalReplacementCost') }}</div>
                <div class="ec-metric-value">{{ formatMoney(summaryTotals.replacementCost) }}</div>
              </q-card>
            </div>
            <div v-if="authStore.canSeeFinances" class="col-12 col-sm-6 col-lg-3">
              <q-card flat bordered class="ec-card q-pa-sm">
                <div class="ec-metric-label">{{ t('jobs.projectedPriceFromRequirements') }}</div>
                <div class="ec-metric-value">{{ formatMoney(summaryTotals.projectedPrice) }}</div>
              </q-card>
            </div>
          </div>

          <div v-if="jobRequirementRows.length" class="column q-gutter-sm">
            <q-card v-for="row in jobRequirementRows" :key="row.product_id" flat bordered class="ec-card">
              <q-card-section>
                <div class="row q-col-gutter-sm items-center">
                  <div class="col-12 col-md">
                    <div class="text-subtitle2">{{ row.product?.name || `${t('jobs.productName')} #${row.product_id}` }}</div>
                    <div class="text-caption text-grey-7">{{ row.product?.sku || '—' }}</div>
                    <div class="row q-gutter-xs q-mt-sm items-center">
                      <q-badge color="primary" text-color="white" :label="`${t('jobs.requiredQty')}: ${Number(row.quantity_required || 0)}`" />
                      <q-badge color="info" text-color="white" :label="`${t('scan.picked')}: ${Number(row.quantity_picked || 0)}`" />
                      <CaseSuggestionChip :job-id="currentJob?.id || 0" :product-id="row.product_id" />
                      <q-badge
                        v-if="ownerNameById(row.snapshot_owner_crew_id)"
                        color="deep-purple"
                        text-color="white"
                        :label="`${t('inventory.ownedBy')}: ${ownerNameById(row.snapshot_owner_crew_id)}`"
                      />
                    </div>
                  </div>
                  <div class="col-12 col-md-2">
                    <CalcInput
                      integer
                      :model-value="Number(row.quantity_required || 0)"
                      :min="0"
                      :label="t('jobs.requiredQty')"
                      outlined
                      dense
                      :disable="!authStore.canEdit"
                      @update:model-value="value => setRequirementQty(row.product_id, value)"
                    />
                  </div>
                  <div class="col-12 col-md-auto" v-if="authStore.canEdit">
                    <q-btn flat dense no-caps color="negative" icon="delete" :label="t('scan.clear')" @click="removeRequirementRow(row.product_id)" />
                  </div>
                </div>
              </q-card-section>
            </q-card>
          </div>
          <div v-else class="ec-empty-state">
            <q-icon name="inventory_2" size="32px" class="ec-empty-state__icon" />
            <div class="ec-empty-state__title">{{ t('jobs.noRequirements') }}</div>
          </div>
        </q-card-section>
      </q-card>

      <q-card v-if="authStore.canScan && currentJob?.id && !isNewJob" class="ec-card">
        <q-card-section class="row items-center justify-between q-col-gutter-sm">
          <div class="col">
            <div class="text-subtitle2">{{ t('returns.checkInTitle') }}</div>
            <div class="text-caption text-grey-7">{{ t('returns.jobCardHint') }}</div>
          </div>
          <div class="col-auto">
            <q-btn unelevated color="primary" no-caps icon="assignment_return" :label="t('returns.openCheckIn')" :to="`/check-in/${currentJob.id}`" />
          </div>
        </q-card-section>
      </q-card>

      <JobBulkStockCard v-if="currentJob?.id" :job-id="currentJob.id" />

      <JobCloseDialog
        v-if="currentJob?.id"
        v-model="closeDialog.open"
        :job-id="currentJob.id"
        :status="closeDialog.status"
        :status-label="statusLabel(closeDialog.status)"
        @closed="onJobClosed"
      />

      <q-card class="ec-card">
        <q-card-section class="row items-center justify-between q-col-gutter-sm">
          <div class="col">
            <div class="text-subtitle2">{{ t('jobs.rentalRequirements') }}</div>
          </div>
          <div class="col-auto" v-if="authStore.canEdit">
            <q-btn flat dense no-caps color="primary" icon="edit" :label="isPhone ? undefined : t('jobs.editRequirements')" @click="rentalRequirementDialogOpen = true" />
          </div>
        </q-card-section>
        <q-card-section class="q-pt-none" v-if="rentalRequirementRows.length">
          <q-list bordered separator class="rounded-borders">
            <q-item v-for="row in rentalRequirementRows" :key="`rental-${row.product_id}`">
              <q-item-section>
                <q-item-label>{{ productNameForId(row.product_id) }}</q-item-label>
                <q-item-label caption>{{ t('jobs.requiredQty') }}: {{ row.quantity_required }} · {{ t('jobs.picked') }}: {{ row.quantity_picked }}</q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
          <div v-if="eventorySyncInstances.length" class="q-mt-sm">
            <div class="text-caption text-grey-7 q-mb-xs">{{ t('jobs.eventorySync') }}</div>
            <div v-if="eventoryVerifying" class="text-caption text-grey-7">
              <q-spinner size="14px" class="q-mr-xs" />{{ t('jobs.eventoryVerifying') }}
            </div>
            <div v-else class="row q-gutter-sm">
              <div v-for="inst in eventorySyncInstances" :key="inst.id" class="row items-center q-gutter-xs">
                <q-badge color="teal" :label="inst.name" />
                <template v-if="getEventoryJobId(inst.id) && eventoryVerified[inst.id] === true">
                  <q-badge color="positive" :label="t('jobs.eventoryBooked')">
                    <q-tooltip>{{ t('jobs.eventoryJobId') }}: {{ getEventoryJobId(inst.id) }}</q-tooltip>
                  </q-badge>
                  <q-btn
                    v-if="authStore.canEdit"
                    color="secondary"
                    icon="sync"
                    :label="isPhone ? undefined : t('jobs.eventoryUpdateBooking')"
                    :loading="eventorySyncLoading[inst.id]"
                    unelevated
                    dense
                    no-caps
                    size="sm"
                    @click="updateEventoryRentals(inst.id)"
                  />
                </template>
                <template v-else-if="getEventoryJobId(inst.id) && eventoryVerified[inst.id] === false">
                  <q-badge color="warning" text-color="black" :label="t('jobs.eventoryDeleted')">
                    <q-tooltip>{{ t('jobs.eventoryDeletedHint') }}</q-tooltip>
                  </q-badge>
                  <q-btn
                    v-if="authStore.canEdit && inst.create_jobs && inst.rental_customer_id"
                    color="primary"
                    icon="cloud_upload"
                    :label="isPhone ? undefined : t('jobs.createEventoryBooking')"
                    :loading="eventorySyncLoading[inst.id]"
                    unelevated
                    dense
                    no-caps
                    size="sm"
                    @click="syncEventoryRentals(inst.id)"
                  />
                </template>
                <q-badge v-else-if="!getEventoryJobId(inst.id)" color="grey" :label="t('jobs.eventoryNotBooked')" />
                <q-btn
                  v-if="!getEventoryJobId(inst.id) && authStore.canEdit && inst.create_jobs && inst.rental_customer_id"
                  color="primary"
                  icon="cloud_upload"
                  :label="isPhone ? undefined : t('jobs.createEventoryBooking')"
                  :loading="eventorySyncLoading[inst.id]"
                  unelevated
                  dense
                  no-caps
                  size="sm"
                  @click="syncEventoryRentals(inst.id)"
                />
              </div>
            </div>
          </div>
          <div v-if="partnerRentalGroups.length" class="q-mt-sm">
            <div class="text-caption text-grey-7 q-mb-xs">{{ t('jobs.partnerRentals.title') }}</div>
            <div v-for="group in partnerRentalGroups" :key="group.instance.id" class="q-mb-sm">
              <div class="row items-center q-gutter-sm q-mb-xs">
                <q-badge color="teal" :label="group.instance.name" />
                <q-badge
                  v-if="!group.outstandingTotal && group.lines.length"
                  color="positive"
                  :label="t('jobs.partnerRentals.requested')"
                />
                <q-badge
                  v-else-if="group.outstandingTotal"
                  color="grey"
                  :label="t('jobs.partnerRentals.toRequest', { count: group.outstandingTotal })"
                />
                <q-badge
                  v-if="group.surplusTotal"
                  color="warning"
                  text-color="black"
                  :label="t('jobs.partnerRentals.toReduce', { count: group.surplusTotal })"
                />
                <q-btn
                  v-if="authStore.canEdit && group.activeCount"
                  :color="currentJob?.status === 'cancelled' ? 'negative' : 'secondary'"
                  :icon="currentJob?.status === 'cancelled' ? 'cancel' : 'sync'"
                  :label="isPhone ? undefined : (currentJob?.status === 'cancelled'
                    ? t('jobs.partnerRentals.cancel', { partner: group.instance.name })
                    : t('jobs.partnerRentals.update', { partner: group.instance.name }))"
                  :loading="!!partnerRequestLoading[group.instance.id]"
                  unelevated
                  dense
                  no-caps
                  size="sm"
                  @click="syncPartnerSubrentals(group)"
                />
                <q-btn
                  v-if="authStore.canEdit && group.canRequest && group.outstandingTotal"
                  color="primary"
                  icon="cloud_upload"
                  :label="isPhone ? undefined : t('jobs.partnerRentals.request', { partner: group.instance.name })"
                  :loading="!!partnerRequestLoading[group.instance.id]"
                  unelevated
                  dense
                  no-caps
                  size="sm"
                  @click="requestPartnerRentals(group)"
                />
              </div>
              <div v-for="line in group.lines" :key="line.product_id" class="text-caption text-grey-7">
                {{ productNameForId(line.product_id) }}: {{ line.required }}
                <template v-if="line.surplus">
                  · {{ t('jobs.partnerRentals.toReduce', { count: line.surplus }) }}
                </template>
                <template v-if="line.outstanding">
                  · {{ t('jobs.partnerRentals.toRequest', { count: line.outstanding }) }}
                  <template v-if="line.available != null">
                    · <span :class="line.available < line.outstanding ? 'text-negative' : ''">
                      {{ t('jobs.partnerRentals.partnerAvailable', { count: line.available }) }}
                    </span>
                  </template>
                </template>
              </div>
              <div v-for="failed in group.failed" :key="failed.request_key" class="text-caption text-negative">
                {{ failed.error_message }}
              </div>
            </div>
          </div>
        </q-card-section>
        <q-card-section class="q-pt-none" v-else>
          <div class="text-caption text-grey-7">{{ t('jobs.noRequirements') }}</div>
        </q-card-section>
      </q-card>

      <q-card class="ec-card" v-if="currentJob?.id && modulesStore.isOn('crew')">
        <q-card-section class="row items-center justify-between q-col-gutter-sm">
          <div class="col">
            <div class="text-subtitle2">{{ t('crew.crewRequirements') }}</div>
          </div>
          <div class="col-auto" v-if="authStore.canEdit">
            <q-btn v-if="authStore.canEdit" flat dense no-caps color="primary" icon="add" :label="isPhone ? undefined : t('crew.addRequirement')" @click="crewRequirementDialogOpen = true" />
            <q-btn flat dense no-caps color="primary" icon="person_add" :label="isPhone ? undefined : t('crew.assignMember')" class="q-ml-xs" @click="crewAssignmentDialogOpen = true" />
          </div>
        </q-card-section>
        <q-card-section class="q-pt-none" v-if="crewRequirementRows.length">
          <q-list bordered separator class="rounded-borders">
            <q-item v-for="row in crewRequirementRows" :key="`crew-req-${row.id}`">
              <q-item-section>
                <q-item-label :class="{ 'text-bold': row.quantity_assigned >= row.quantity }">
                  {{ row.crew_role_name || row.custom_role_name || t('crew.unknownRole') }}
                </q-item-label>
                <q-item-label caption>
                  {{ t('crew.quantity') }}: {{ row.quantity_assigned }}/{{ row.quantity }}
                  <template v-if="row.skills?.length">
                    <q-badge v-for="skill in row.skills" :key="skill.id" color="teal" class="q-mr-xs q-mb-xs" :label="skill.name" />
                  </template>
                </q-item-label>
              </q-item-section>
              <q-item-section side v-if="authStore.canEdit">
                <!-- Created offline: no server id yet, so actions on it could not be replayed. -->
                <q-icon v-if="row.id < 0" name="cloud_upload" color="grey-6" size="sm">
                  <q-tooltip>{{ t('app.offlineQueueHint') }}</q-tooltip>
                </q-icon>
                <div v-else class="row items-center no-wrap">
                  <q-btn v-if="row.quantity_assigned < row.quantity" flat dense icon="person_add" :aria-label="t('crew.assignMember')" color="primary" class="q-mr-xs" @click="openCrewAssignment(row.id)" />
                  <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="deleteCrewRequirement(row)" />
                </div>
              </q-item-section>
            </q-item>
          </q-list>
          <div class="q-mt-sm" v-if="crewAssignmentRows.length">
            <div class="text-caption text-grey-7 q-mb-xs">{{ t('crew.crewAssignments') }}</div>
            <q-list bordered separator class="rounded-borders">
              <q-item v-for="a in crewAssignmentRows" :key="`crew-a-${a.id}`">
                <q-item-section>
                  <q-item-label>{{ a.crew_member_name }}</q-item-label>
                  <q-item-label caption>
                    {{ a.crew_role_name }}
                    <q-badge v-if="a.status !== 'assigned'" :color="a.status === 'completed' ? 'positive' : a.status === 'cancelled' ? 'negative' : 'warning'" class="q-ml-xs" :label="t(`crew.${a.status}`)" />
                  </q-item-label>
                </q-item-section>
                <q-item-section side v-if="authStore.canEdit">
                  <q-icon v-if="a.id < 0" name="cloud_upload" color="grey-6" size="sm">
                    <q-tooltip>{{ t('app.offlineQueueHint') }}</q-tooltip>
                  </q-icon>
                  <q-btn v-else flat dense icon="person_remove" :aria-label="t('app.actions.remove')" color="negative" @click="unassignCrew(a)" />
                </q-item-section>
              </q-item>
            </q-list>
          </div>
        </q-card-section>
        <q-card-section class="q-pt-none" v-else>
          <div class="text-caption text-grey-7">{{ t('crew.noRequirements') }}</div>
        </q-card-section>
      </q-card>

      <QuoteBuilder v-if="!isNewJob && authStore.canSeeFinances" :job-id="currentJob?.id || 0" :job-code="currentJob?.job_code || ''" />
    </div>

    <!-- Floating create button on mobile for new jobs (existing jobs auto-save) -->
    <q-page-sticky v-if="isPhone && authStore.canEdit && isNewJob" position="bottom-right" :offset="[18, 18]">
      <q-btn fab icon="save" :aria-label="t('app.actions.save')" color="primary" :loading="saving" @click="createJob()" />
    </q-page-sticky>

    <JobProductRequirementDialog
      v-model="requirementDialogOpen"
      v-model:requirementRows="requirementRows"
      :products="inventoryStore.products"
      :start-date="form.start_date"
      :end-date="form.end_date"
      :date-buffers="caseSuggestionsStore.settings.dateBuffers"
      :job-id="currentJob?.id || null"
      @saved="onRequirementsSaved"
    />
    <JobRentalRequirementDialog
      v-model="rentalRequirementDialogOpen"
      v-model:requirement-rows="rentalRequirementRows"
      :products="inventoryStore.products"
      :start-date="form.start_date"
      :end-date="form.end_date"
      :date-buffers="caseSuggestionsStore.settings.dateBuffers"
      :job-id="currentJob?.id || null"
      @saved="onRequirementsSaved"
    />
    <CompanyPickerDialog v-model="companyPickerOpen" :companies="companiesStore.companies" :selected-id="form.company_id" @select="onCompanySelected" />
    <CompanyCreateDialog v-model="companyCreateDialogOpen" @saved="onCompanyCreated" />
    <PersonCreateDialog v-model="personCreateDialogOpen" :company-id="form.company_id" @saved="onPersonCreated" />
    <VenuePickerDialog v-model="venuePickerOpen" :venues="venuesStore.venues" :selected-id="form.venue_id" @select="onVenueSelected" />
    <VenueDialog v-model="venueCreateDialogOpen" @saved="onVenueCreated" />
    <CustomFieldsDialog v-model="customFieldsDialogOpen" entity-type="job" :entity-id="currentJob?.id" :title="t('jobs.customFieldValues')" :empty-text="t('jobs.noJobCustomFields')" @saved="reloadFieldRows" />
    <CrewRequirementDialog v-model="crewRequirementDialogOpen" :job-id="currentJob?.id || null" @saved="loadCrewData" />
    <CrewAssignmentDialog v-model="crewAssignmentDialogOpen" :job-id="currentJob?.id || null" :requirement-id="selectedCrewRequirementId" @saved="onCrewAssignmentSaved" />
    <ReportExportDialog v-if="currentJob" v-model="showExportDialog" entity-type="job" :entity-id="currentJob.id" />

    <PurchaseOrderBuilderDialog
      v-model="poBuilderOpen"
      :job-ids="poBuilderJobIds"
      :po-id="poBuilderPoId"
      :allowed-supplier-id="poBuilderSupplier"
      @done="onPoBuilderDone"
    />

    <q-dialog v-model="addToPoOpen" style="width: 800px; max-width: 95vw">
      <q-card style="width: 800px; max-width: 95vw">
        <q-card-section class="row items-center">
          <div class="text-h6 q-mr-auto">{{ t('purchasing.addToPo') }}</div>
          <q-btn flat round icon="close" :aria-label="t('app.actions.close')" @click="addToPoOpen = false" />
        </q-card-section>
        <q-card-section>
          <q-table
            :rows="poList"
            :columns="poPickerColumns"
            row-key="id"
            :loading="poListLoading"
            selection="single"
            v-model:selected="pickedPo"
            :rows-per-page-options="[25, 50, 100, 0]"
          />
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('app.actions.cancel')" @click="addToPoOpen = false" />
          <q-btn
            color="primary"
            :label="t('app.actions.continue')"
            :disable="!pickedPo.length"
            @click="startAddToPo"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <HistoryPanel
      v-model="autoHistoryOpen"
      :session-key="autoForm.key.value"
      @undo="requestUndo"
      @redo="requestRedo"
    />
    <UndoConfirmDialog
      v-model="undoDialogOpen"
      :entry="pendingUndoEntry"
      direction="undo"
      @cancel="pendingUndoEntry = null"
      @confirm="confirmUndo"
    />
    <UndoConfirmDialog
      v-model="redoDialogOpen"
      :entry="pendingRedoEntry"
      direction="redo"
      @cancel="pendingRedoEntry = null"
      @confirm="confirmRedo"
    />

    <ReclaimableExcessDialog v-model="reclaimableDialogOpen" :job-id="currentJob?.id || 0" />
  </q-page>
</template>

<script setup>
import CalcInput from '../components/CalcInput.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import JobBulkStockCard from '../components/JobBulkStockCard.vue'
import JobCloseDialog from '../components/JobCloseDialog.vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'

import { JOB_STATUSES, useJobsStore } from '../stores/jobs'
import { useInventoryStore } from '../stores/inventory'
import { useCompaniesStore } from '../stores/companies'
import { usePersonsStore } from '../stores/persons'
import { useVenuesStore } from '../stores/venues'
import { useSitesStore } from '../stores/sites'
import JobOwnerSelect from '../components/JobOwnerSelect.vue'
import JobSiteSelect from '../components/JobSiteSelect.vue'
import { useProjectsStore } from '../stores/projects'
import { useAuthStore } from '../stores/auth'
import { useModulesStore } from '../stores/modules'
import { useSettingsStore } from '../stores/settings'
import { useCrewStore } from '../stores/crew'
import { usePurchasingStore } from '../stores/purchasing'
import { normalizeCurrencyCode } from '../constants/currencies'
import { CLOSED_JOB_STATUSES, isRentalProduct, mergeScannedProgress as mergeScannedProgressIntoRows, unitsOutOnJob } from '../utils/job-requirements'
import { localIsoDate } from '../utils/scan-jobs'
import { quoteMarkupFactor, summarizeRequirements } from '../utils/job-pricing'
import { useQuotesStore } from '../stores/quotes'
import { buildScanJobLink } from '../utils/scan-workflow'
import { googleMapsEmbedUrl, googleMapsSearchUrl, locationQueryFromParts } from '../utils/maps'
import { datesReversed } from '../utils/api-errors'
import { getTwentyJobUrl } from '../utils/twenty-links'
import JobLinkedRecords from '../components/JobLinkedRecords.vue'
import { translateMaybePrefillCustomFieldLabel } from '../i18n/prefillContent'
import { useCustomFieldsStore } from '../stores/customFields'
import { api } from '../boot/axios'
import { isOnline } from '../services/offline/orbitSync'
import { useAutoSaveForm } from '../composables/useAutoSaveForm'
import { changeSummary } from '../services/autosave/meta'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoRedoBar from '../components/UndoRedoBar.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'
import CaseSuggestionChip from '../components/CaseSuggestionChip.vue'
import ReclaimableExcessDialog from '../components/ReclaimableExcessDialog.vue'
import { useCaseSuggestionsStore } from '../stores/caseSuggestions'
import EntityAttachmentsPanel from '../components/EntityAttachmentsPanel.vue'
import JobProductRequirementDialog from '../components/JobProductRequirementDialog.vue'
import JobRentalRequirementDialog from '../components/JobRentalRequirementDialog.vue'
import CrewRequirementDialog from '../components/CrewRequirementDialog.vue'
import CrewAssignmentDialog from '../components/CrewAssignmentDialog.vue'
import CompanyPickerDialog from '../components/CompanyPickerDialog.vue'
import CompanyCreateDialog from '../components/CompanyCreateDialog.vue'
import PersonCreateDialog from '../components/PersonCreateDialog.vue'
import VenuePickerDialog from '../components/VenuePickerDialog.vue'
import VenueDialog from '../components/VenueDialog.vue'
import CustomFieldsDialog from '../components/CustomFieldsDialog.vue'
import QuoteBuilder from '../components/QuoteBuilder.vue'
import ReportExportDialog from '../components/ReportExportDialog.vue'
import PurchaseOrderBuilderDialog from '../components/PurchaseOrderBuilderDialog.vue'

const $q = useQuasar()
const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const isPhone = computed(() => $q.screen.lt.md)

const jobsStore = useJobsStore()
const inventoryStore = useInventoryStore()
const companiesStore = useCompaniesStore()
const personsStore = usePersonsStore()
const venuesStore = useVenuesStore()
const sitesStore = useSitesStore()
const projectsStore = useProjectsStore()
const authStore = useAuthStore()
const modulesStore = useModulesStore()
const settingsStore = useSettingsStore()
const customFieldsStore = useCustomFieldsStore()
const crewStore = useCrewStore()
const purchasingStore = usePurchasingStore()
const quotesStore = useQuotesStore()
const caseSuggestionsStore = useCaseSuggestionsStore()

const pageLoading = ref(false)
const saving = ref(false)
const isDirty = ref(false)
const formRef = ref(null)
const requirementDialogOpen = ref(false)
const rentalRequirementDialogOpen = ref(false)
const companyPickerOpen = ref(false)
const companyCreateDialogOpen = ref(false)
const personCreateDialogOpen = ref(false)
const venuePickerOpen = ref(false)
const venueCreateDialogOpen = ref(false)
const generatingJobCode = ref(false)
const customFieldsDialogOpen = ref(false)
const crewRequirementDialogOpen = ref(false)
const crewAssignmentDialogOpen = ref(false)
const showExportDialog = ref(false)
const reclaimableDialogOpen = ref(false)
const selectedCrewRequirementId = ref(null)
const eventorySyncLoading = ref({})
const eventoryVerified = ref({})
const eventoryVerifying = ref(false)
const startDateRef = ref(null)
const endDateRef = ref(null)
const crewRequirementRows = ref([])
const crewAssignmentRows = ref([])
const filteredCompanyOptions = ref([])
const filteredPersonOptions = ref([])
const filteredVenueOptions = ref([])
const twentyConfig = ref(null)
const form = ref(emptyForm())
const requirementRows = ref([])
const rentalRequirementRows = ref([])
const lastSavedRequirementRows = ref([])
// Debounced auto-save for inline requirement quantity edits (the page has no
// Save button). The timer remembers which job the pending rows belong to so a
// job switch mid-debounce still persists the edit to the correct job.
let requirementAutoSaveTimer = null
let requirementSavesInFlight = 0
let pendingRequirementJobId = null
const REQUIREMENT_AUTOSAVE_DEBOUNCE_MS = 800
const jobFieldRows = ref([])

const activeCurrencyCode = computed(() => normalizeCurrencyCode(settingsStore.companyProfile?.currency, 'SEK'))
const currentJobId = computed(() => Number(route.params.jobId || 0))
const isNewJob = computed(() => route.path.endsWith('/new'))
const currentJob = computed(() => jobsStore.jobs.find(job => job.id === currentJobId.value) || null)

const hasReclaimable = computed(() => (caseSuggestionsStore.excessByJob[currentJobId.value] || [])
  .some(row => Number(row.excess_units || 0) > 0 || (row.overlapping_jobs || []).length > 0))

const autoBaseline = ref({})
const autoHistoryOpen = ref(false)
const undoDialogOpen = ref(false)
const redoDialogOpen = ref(false)
const pendingUndoEntry = ref(null)
const pendingRedoEntry = ref(null)

const autoForm = useAutoSaveForm({
  entityType: 'job',
  entityId: () => currentJobId.value,
  baseline: () => autoBaseline.value,
  toPatch: (collection) => buildAutoSavePatch(collection),
  summary: (patch) => changeSummary(t, patch),
  sideEffects: () => [],
  // A new job is saved by its Create button.
  canSave: () => !isNewJob.value,
  // Dates that are the wrong way round wait; the end date shows why.
  heldFields: () => (datesWrong.value ? ['start_date', 'end_date'] : []),
  save: (patch, meta, id) => jobsStore.updateJob(id, patch, { meta }),
  accept: (patch) => {
    movedEnd = null
    autoBaseline.value = { ...autoBaseline.value, ...patch }
    form.value = { ...form.value, ...patch }
    isDirty.value = false
  },
  applyPatch: (patch) => { form.value = { ...form.value, ...patch } },
  onHistoryApplied: () => { isDirty.value = false },
})

// The end date that a later start date pushed along, and where it was pushed to. A date field
// passes through other dates while someone types, so the push has to be taken back again.
let movedEnd = null
const datesWrong = computed(() => datesReversed(normalizeDate(form.value.start_date), normalizeDate(form.value.end_date)))

function buildAutoSavePatch(collection) {
  const patch = {}
  for (const [field, entry] of Object.entries(collection)) patch[field] = entry.value
  if ('company_id' in patch) patch.company_name = companiesStore.companies.find(c => c.id === patch.company_id)?.name || ''
  if ('venue_id' in patch) patch.venue_name = venuesStore.venues.find(v => v.id === patch.venue_id)?.name || ''
  if ('sales_price' in patch && patch.sales_price !== null && patch.sales_price !== '') {
    patch.sales_price = Number(patch.sales_price)
  }
  for (const field of ['start_date', 'end_date', 'invoice_paid_at']) {
    if (patch[field]) patch[field] = normalizeDate(patch[field])
  }
  if ('invoice_paid' in patch) {
    patch.invoice_paid_at = patch.invoice_paid ? normalizeDate(form.value.invoice_paid_at || new Date()) : null
  }
  return patch
}

function requestUndo(entry) {
  if (!entry) return
  pendingUndoEntry.value = entry
  undoDialogOpen.value = true
}

function requestRedo(entry) {
  if (!entry) return
  pendingRedoEntry.value = entry
  redoDialogOpen.value = true
}

async function confirmUndo() {
  const entry = pendingUndoEntry.value
  undoDialogOpen.value = false
  pendingUndoEntry.value = null
  if (!entry) return
  const result = await autoForm.undo(entry)
  if (!result.ok) {
    $q.notify({ type: 'negative', message: result.conflict ? t('autosave.conflict') : result.error })
  }
}

async function confirmRedo() {
  const entry = pendingRedoEntry.value
  redoDialogOpen.value = false
  pendingRedoEntry.value = null
  if (!entry) return
  const result = await autoForm.redo(entry)
  if (!result.ok) {
    $q.notify({ type: 'negative', message: result.conflict ? t('autosave.conflict') : result.error })
  }
}

const twentyJobUrl = computed(() => getTwentyJobUrl(currentJob.value, twentyConfig.value))
const productionplannerEnabled = computed(() => settingsStore.integrations?.productionplanner?.enabled === true)
const productionPlannerUrl = computed(() => {
  const projectId = currentJob.value?.productionplanner_project_id
  return projectId ? jobsStore.getProductionPlannerUrl(projectId) : null
})

const partnerSubrentals = ref([])
const partnerAvailability = ref({})
const partnerRequestLoading = ref({})

// Rental products synced from a Stockwire partner, grouped per partner, with what is still to request.
const partnerRentalGroups = computed(() => {
  const instances = (settingsStore.integrations?.stockwire_instances || []).filter(
    instance => instance.enabled && instance.has_api_key,
  )
  return instances.map((instance) => {
    const prefix = `${instance.id}:`
    const isSynced = productId => {
      const product = inventoryStore.products.find(p => p.id === productId)
      return product?.external_source === 'stockwire' && String(product.external_reference || '').startsWith(prefix)
    }
    const required = new Map()
    for (const row of rentalRequirementRows.value) {
      const product = inventoryStore.products.find(p => p.id === row.product_id)
      if (product?.external_source === 'stockwire' && String(product.external_reference || '').startsWith(prefix)) {
        required.set(row.product_id, (required.get(row.product_id) || 0) + Number(row.quantity_required || 0))
      }
    }
    const requests = partnerSubrentals.value.filter(r => r.direction === 'outbound' && r.instance_id === instance.id)
    const requested = new Map()
    for (const request of requests.filter(r => r.status === 'accepted' || r.status === 'pending')) {
      for (const item of request.items) requested.set(item.product_id, (requested.get(item.product_id) || 0) + item.quantity)
    }
    // Products that were requested but are no longer required still show up, so they can be released.
    for (const productId of requested.keys()) {
      if (!required.has(productId) && isSynced(productId)) required.set(productId, 0)
    }
    const lines = [...required].map(([product_id, qty]) => {
      const sent = requested.get(product_id) || 0
      return {
        product_id,
        required: qty,
        outstanding: Math.max(qty - sent, 0),
        surplus: Math.max(sent - qty, 0),
        available: partnerAvailability.value[`${instance.id}:${product_id}`] ?? null,
      }
    })
    return {
      instance,
      lines,
      canRequest: !!instance.create_subrent_jobs,
      activeCount: requests.filter(r => r.status === 'accepted').length,
      outstandingTotal: lines.reduce((sum, line) => sum + line.outstanding, 0),
      surplusTotal: lines.reduce((sum, line) => sum + line.surplus, 0),
      failed: requests.filter(r => r.error_message && r.status !== 'cancelled').slice(-1),
    }
  }).filter(group => group.lines.length || group.activeCount)
})

async function loadPartnerRentals() {
  const jobId = currentJob.value?.id
  if (!jobId || !isOnline()) return
  try {
    const { data } = await api.get(`/api/v1/jobs/${jobId}/partner-subrentals`)
    partnerSubrentals.value = data
  } catch {
    return
  }
  if (!form.value.start_date || !form.value.end_date) return
  for (const group of partnerRentalGroups.value) {
    const ids = group.lines.filter(line => line.outstanding).map(line => line.product_id)
    if (!ids.length) continue
    try {
      const { data } = await api.get(`/api/v1/partner-links/${encodeURIComponent(group.instance.id)}/availability`, {
        params: { start_date: form.value.start_date, end_date: form.value.end_date, product_ids: ids.join(',') },
      })
      const next = { ...partnerAvailability.value }
      for (const row of data) next[`${group.instance.id}:${row.product_id}`] = row.available_quantity
      partnerAvailability.value = next
    } catch {
      // Availability is a hint; the partner still validates the request itself.
    }
  }
}

async function syncPartnerSubrentals(group) {
  if (!currentJob.value?.id) return
  if (!isOnline()) {
    $q.notify({ type: 'warning', message: t('jobs.partnerRentals.needsConnection') })
    return
  }
  const id = group.instance.id
  partnerRequestLoading.value = { ...partnerRequestLoading.value, [id]: true }
  try {
    const { data } = await api.post(`/api/v1/jobs/${currentJob.value.id}/sync-stockwire-subrentals`, { instance_id: id })
    const changed = data.reduced + data.cancelled
    $q.notify({
      type: changed ? 'positive' : 'info',
      message: changed
        ? t('jobs.partnerRentals.syncSuccess', { partner: group.instance.name, count: changed })
        : t('jobs.partnerRentals.syncNothing'),
    })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('jobs.partnerRentals.syncFailed') })
  } finally {
    partnerRequestLoading.value = { ...partnerRequestLoading.value, [id]: false }
    await loadPartnerRentals()
  }
}

async function requestPartnerRentals(group) {
  if (!currentJob.value?.id) return
  if (!isOnline()) {
    $q.notify({ type: 'warning', message: t('jobs.partnerRentals.needsConnection') })
    return
  }
  if (!form.value.start_date || !form.value.end_date) {
    $q.notify({ type: 'warning', message: t('jobs.eventoryDatesRequiredMessage') })
    return
  }
  const id = group.instance.id
  partnerRequestLoading.value = { ...partnerRequestLoading.value, [id]: true }
  try {
    await api.post(`/api/v1/jobs/${currentJob.value.id}/create-stockwire-subrentals`, { instance_id: id })
    $q.notify({ type: 'positive', message: t('jobs.partnerRentals.requestSuccess', { partner: group.instance.name }) })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('jobs.partnerRentals.requestFailed') })
  } finally {
    partnerRequestLoading.value = { ...partnerRequestLoading.value, [id]: false }
    await loadPartnerRentals()
  }
}

watch(
  () => [currentJob.value?.id, rentalRequirementRows.value, form.value.start_date, form.value.end_date, jobsStore.jobs],
  () => { void loadPartnerRentals() },
  { deep: false },
)

const eventoryInstances = computed(() => settingsStore.integrations?.eventory_instances || [])
const eventoryInstanceLabels = computed(() =>
  Object.fromEntries(eventoryInstances.value.map(inst => [inst.id, inst.name || inst.id])),
)
const eventorySyncInstances = computed(() => {
  if (!rentalRequirementRows.value.length) return []
  const instanceIds = new Set()
  for (const row of rentalRequirementRows.value) {
    const product = inventoryStore.products.find(p => p.id === row.product_id)
    if (product?.external_reference && product.external_reference.includes(':')) {
      instanceIds.add(product.external_reference.split(':')[0])
    }
  }
  return eventoryInstances.value.filter(
    inst => instanceIds.has(inst.id) && inst.enabled && inst.create_jobs
  )
})

// The job's Eventory booking ids by instance, from its external links.
function eventoryBookingIds() {
  const ids = {}
  for (const link of currentJob.value?.links || []) {
    if (link.system === 'eventory' && link.external_id) ids[link.instance_id] = link.external_id
  }
  return ids
}

function getEventoryJobId(instanceId) {
  return eventoryBookingIds()[instanceId] || null
}

async function verifyEventoryJobs() {
  const ids = eventoryBookingIds()
  if (Object.keys(ids).length === 0) return

  eventoryVerifying.value = true
  const results = {}

  for (const [instanceId, eventoryJobId] of Object.entries(ids)) {
    if (!eventoryJobId) continue
    try {
      const { data } = await api.post('/api/v1/jobs/verify-eventory-job', {
        instance_id: instanceId,
        eventory_job_id: eventoryJobId,
      })
      results[instanceId] = Boolean(data?.exists)
    } catch {
      results[instanceId] = false
    }
  }

  eventoryVerified.value = results
  eventoryVerifying.value = false
}

async function syncEventoryRentals(instanceId) {
  if (!currentJob.value?.id) return

  if (!form.value.start_date || !form.value.end_date) {
    $q.dialog({
      title: t('jobs.eventoryDatesRequired'),
      message: t('jobs.eventoryDatesRequiredMessage'),
      ok: { label: t('app.actions.ok'), color: 'primary' },
      persistent: true,
    }).onOk(() => {
      nextTick(() => {
        const el = startDateRef.value?.$el || endDateRef.value?.$el
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'center' })
          el.classList.add('eventory-highlight-field')
          setTimeout(() => el.classList.remove('eventory-highlight-field'), 2000)
        }
      })
    })
    return
  }

  eventorySyncLoading.value = { ...eventorySyncLoading.value, [instanceId]: true }
  try {
    await jobsStore.createEventoryRentals(currentJob.value.id, instanceId)
    eventoryVerified.value = {}
    $q.notify({ type: 'positive', message: t('jobs.eventorySyncSuccess') })
    await jobsStore.fetchAll()
    await nextTick()
    await verifyEventoryJobs()
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('jobs.eventorySyncFailed') })
  } finally {
    eventorySyncLoading.value = { ...eventorySyncLoading.value, [instanceId]: false }
  }
}

async function updateEventoryRentals(instanceId) {
  if (!currentJob.value?.id) return
  eventorySyncLoading.value = { ...eventorySyncLoading.value, [instanceId]: true }
  try {
    await jobsStore.updateEventoryRentals(currentJob.value.id, instanceId)
    eventoryVerified.value = {}
    $q.notify({ type: 'positive', message: t('jobs.eventoryUpdateSuccess') })
    await jobsStore.fetchAll()
    await nextTick()
    await verifyEventoryJobs()
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('jobs.eventoryUpdateFailed') })
  } finally {
    eventorySyncLoading.value = { ...eventorySyncLoading.value, [instanceId]: false }
  }
}

const productionPlannerSyncLoading = ref(false)

async function syncToProductionPlanner() {
  if (!currentJob.value?.id || !productionplannerEnabled.value) return
  productionPlannerSyncLoading.value = true
  try {
    await jobsStore.syncJobToProductionPlanner(currentJob.value.id)
    $q.notify({ type: 'positive', message: t('jobs.syncPPSuccess') })
    await jobsStore.fetchAll()
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('jobs.syncPPFailed') })
  } finally {
    productionPlannerSyncLoading.value = false
  }
}

const statusOptions = computed(() => JOB_STATUSES.map(status => ({ label: statusLabel(status.value), value: status.value })))

// An in-progress job whose gear is all back (and whose dates are over) is
// most likely done: offer to complete it instead of leaving it in progress.
const showMarkCompleted = computed(() => {
  const job = currentJob.value
  if (!job?.id || isNewJob.value || !authStore.canEdit || form.value.status !== 'in_progress') return false
  if (unitsOutOnJob(jobsStore.requirements, job.id) > 0) return false
  const lastDay = form.value.end_date || form.value.start_date
  return !lastDay || String(lastDay) <= localIsoDate()
})

// Completing or cancelling a job while gear is still out on it must not leave
// that gear in limbo: the close dialog lists it and asks whether to keep the
// job open, mark it missing, or expect it back later.
const closeDialog = ref({ open: false, status: 'completed' })

function onStatusPicked(value) {
  const apply = () => {
    form.value.status = value
    autoForm.discrete('status')['update:modelValue'](value)
  }
  const jobId = currentJob.value?.id
  const unitsOut = jobId ? unitsOutOnJob(jobsStore.requirements, jobId) : 0
  const closing = CLOSED_JOB_STATUSES.includes(value) && !CLOSED_JOB_STATUSES.includes(form.value.status)
  if (!unitsOut || !closing) {
    apply()
    return
  }
  closeDialog.value = { open: true, status: value }
}

// The close endpoint saved the status: take it as the saved baseline so the
// auto-save does not send it again.
function onJobClosed({ job, queued }) {
  const status = job?.status || closeDialog.value.status
  autoBaseline.value = { ...autoBaseline.value, status }
  form.value = { ...form.value, status }
  const jobId = currentJob.value?.id
  jobsStore.jobs = jobsStore.jobs.map(row => (row.id === jobId ? (job || { ...row, status, _offline_queued: queued }) : row))
  $q.notify({ type: 'positive', message: t('returns.jobClosed', { status: statusLabel(status) }) })
}
const companyOptions = computed(() => {
  return (companiesStore.companies || []).map(company => ({
    label: company.name,
    value: company.id,
  }))
})
const personOptions = computed(() => {
  const companyId = form.value.company_id
  let persons = personsStore.persons || []
  if (companyId) {
    persons = persons.filter(p => p.company_id === companyId)
  }
  return persons.map(person => ({
    label: `${person.first_name} ${person.last_name}`,
    value: person.id,
  }))
})
const venueOptions = computed(() => venuesStore.venues.map(venue => ({
  label: [venue.name, venue.city].filter(Boolean).join(' · '),
  value: venue.id,
})))
const projectOptions = computed(() => projectsStore.projects.map(project => ({
  label: project.name,
  value: project.id,
})))

function emptyForm() {
  return {
    job_code: '',
    status: 'draft',
    description: '',
    company_id: null,
    contact_person_id: null,
    owner_id: null,
    venue_id: null,
    site_id: null,
    venue_name: '',
    project_id: null,
    location_in_venue: '',
    start_date: null,
    end_date: null,
    sales_price: null,
    invoice_paid: false,
    invoice_paid_at: null,
    email_notifications_enabled: true,
    notes: '',
  }
}

function normalizeDate(value) {
  if (!value) return null
  if (typeof value === 'string') {
    const match = value.match(/^(\d{4}-\d{2}-\d{2})/)
    return match ? match[1] : null
  }
  if (value instanceof Date && !Number.isNaN(value.getTime())) {
    const year = value.getFullYear()
    const month = String(value.getMonth() + 1).padStart(2, '0')
    const day = String(value.getDate()).padStart(2, '0')
    return `${year}-${month}-${day}`
  }
  return null
}

function dateSortKey(value) {
  const normalized = normalizeDate(value)
  return normalized ? Number(normalized.replaceAll('-', '')) : null
}

function formatDate(value) {
  const normalized = normalizeDate(value)
  if (!normalized) return '—'
  const [year, month, day] = normalized.split('-').map(Number)
  const currentLocale = String(locale.value || 'en').toLowerCase().startsWith('sv') ? 'sv-SE' : 'en-US'
  return new Date(year, month - 1, day).toLocaleDateString(currentLocale)
}

function formatMoney(value) {
  const amount = Number(value || 0)
  const currentCurrency = normalizeCurrencyCode(settingsStore.companyProfile?.currency, 'SEK')
  try {
    return new Intl.NumberFormat('sv-SE', {
      style: 'currency',
      currency: currentCurrency,
      maximumFractionDigits: 2,
    }).format(amount)
  } catch {
    return new Intl.NumberFormat('sv-SE', {
      style: 'currency',
      currency: 'SEK',
      maximumFractionDigits: 2,
    }).format(amount)
  }
}

function formatDecimal(value) {
  return new Intl.NumberFormat('sv-SE', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(Number(value || 0))
}

function formatApiError(error) {
  const detail = error?.response?.data?.detail
  if (Array.isArray(detail)) {
    return detail.map(e => `${e.loc?.filter(l => typeof l === 'string').join('.') || ''}: ${e.msg}`).filter(Boolean).join('; ')
  }
  if (detail && typeof detail === 'object') {
    return JSON.stringify(detail)
  }
  return detail || error?.message || t('common.errorOccurred')
}

function statusColor(value) {
  return JOB_STATUSES.find(status => status.value === value)?.color ?? 'grey'
}

function statusLabel(value) {
  const normalized = String(value || '').toLowerCase()
  const mapping = {
    draft: t('jobs.statusDraft'),
    confirmed: t('jobs.statusConfirmed'),
    in_progress: t('jobs.statusInProgress'),
    completed: t('jobs.statusCompleted'),
    cancelled: t('jobs.statusCancelled'),
  }
  return mapping[normalized] || value
}

function cloneRequirementRows(rows = []) {
  return rows.map(row => ({
    ...row,
    product_id: Number(row.product_id),
    quantity_required: Number(row.quantity_required || 0),
    quantity_picked: Number(row.quantity_picked || 0),
    notes: row.notes || null,
  }))
}

// Refresh only the requirement rows from the store, leaving the job form (and
// its unsaved edits) untouched. Used after a dialog saves requirements directly.
function syncRequirementRows(jobId) {
  const allRows = jobsStore.requirements
    .filter(req => (
      req.job_id === jobId
      && (Number(req.quantity_required || 0) > 0 || Number(req.quantity_picked || 0) > 0)
    ))
    .map(req => ({
      id: req.id,
      product_id: req.product_id,
      vendor_product_id: req.vendor_product_id ?? null,
      unit_price: req.unit_price ?? null,
      quantity_required: req.quantity_required,
      quantity_picked: req.quantity_picked,
      is_scannable: req.is_scannable !== false,
      notes: req.notes || null,
    }))

  const productMap = productById.value
  requirementRows.value = allRows.filter(r => !isRentalProduct(productMap.get(r.product_id)))
  rentalRequirementRows.value = allRows.filter(r => isRentalProduct(productMap.get(r.product_id)))
  lastSavedRequirementRows.value = JSON.parse(JSON.stringify([
    ...requirementRows.value,
    ...rentalRequirementRows.value,
  ]))
}

async function recordRequirementLineHistory(beforeRows, afterRows) {
  const added = afterRows.filter(row => row.id > 0 && !beforeRows.some(before => before.id === row.id))
  const removed = beforeRows.filter(row => row.id > 0 && !afterRows.some(after => after.id === row.id))
  const edits = [
    ...added.map(row => ({ row, action: 'create', summary: t('autosave.lineAdded') })),
    ...removed.map(row => ({ row, action: 'delete', summary: t('autosave.lineRemoved') })),
  ]
  for (const edit of edits) {
    try {
      await api.post('/api/v1/history/entries', {
        entityType: 'job_requirement',
        entityId: edit.row.id,
        action: edit.action,
        before: edit.action === 'delete' ? edit.row : {},
        after: edit.action === 'create' ? edit.row : {},
        clientEditId: `line-${edit.action}-${edit.row.id}-${Date.now()}`,
        summary: edit.summary,
        reversible: true,
        sideEffects: [],
      })
    } catch {
      // History is best effort; the line itself was already saved.
    }
  }
}

async function onRequirementsSaved({ quiet = false, jobId: jobIdOverride } = {}) {
  const jobId = jobIdOverride ?? currentJob.value?.id
  if (!jobId || !authStore.canEdit) return

  try {
    const allRows = [...requirementRows.value, ...rentalRequirementRows.value]
    const toId = (value) => {
      if (value == null || value === '' || (typeof value === 'number' && Number.isNaN(value))) return null
      const number = Number(value)
      return Number.isFinite(number) ? number : null
    }
    const hasValidReference = (row) => {
      const productId = toId(row.product_id)
      const vendorId = toId(row.vendor_product_id)
      return (productId != null && productId > 0) || (vendorId != null && vendorId > 0)
    }
    const validRows = allRows.filter(hasValidReference)
    const skipped = allRows.length - validRows.length
    if (!validRows.length) {
      if (!quiet) $q.notify({ type: 'warning', message: t('jobs.unsavedRequirementRows') })
      return
    }
    const before = lastSavedRequirementRows.value
    const after = allRows
    // Rows the page loaded but no longer has were removed by the user; pass
    // their ids so the save does not restore them from the store (#941).
    requirementSavesInFlight += 1
    try {
      await jobsStore.persistJobRequirements(jobId, [
        ...validRows,
      ], { knownIds: before.map(row => row.id) })
    } finally {
      requirementSavesInFlight -= 1
    }
    await recordRequirementLineHistory(before, after)
    // If the user moved to another job while this save was in flight, those
    // local rows now belong to the new job — do not overwrite them.
    if (currentJob.value?.id === jobId) {
      lastSavedRequirementRows.value = JSON.parse(JSON.stringify(after))
      syncRequirementRows(jobId)
      void caseSuggestionsStore.refreshJob(jobId)
    }
    if (quiet) return
    $q.notify(isOnline()
      ? { type: 'positive', message: t('jobs.requirementsSaved') }
      : { type: 'warning', message: t('app.offlineQueueHint') })
    if (skipped) {
      $q.notify({ type: 'warning', message: t('jobs.skippedRequirementRows', { count: skipped }) })
    }
  } catch (error) {
    $q.notify({ type: 'negative', message: t('jobs.requirementSaveFailed', { detail: formatApiError(error) }) })
  }
}

// Inline requirement quantity edits used to need the page's Save button. They
// now auto-save on a short debounce. Silent on success (no toast per keystroke);
// failures still notify.
function scheduleRequirementAutoSave() {
  if (!authStore.canEdit || isNewJob.value) return
  const jobId = currentJob.value?.id
  if (!jobId) return
  pendingRequirementJobId = jobId
  if (requirementAutoSaveTimer) clearTimeout(requirementAutoSaveTimer)
  requirementAutoSaveTimer = setTimeout(() => {
    requirementAutoSaveTimer = null
    const forJob = pendingRequirementJobId
    pendingRequirementJobId = null
    if (forJob) void onRequirementsSaved({ quiet: true, jobId: forJob })
  }, REQUIREMENT_AUTOSAVE_DEBOUNCE_MS)
}

// Persist a pending debounced requirement edit immediately (used before the
// local rows are replaced on job switch and on page unmount).
function flushRequirementAutoSave() {
  if (!requirementAutoSaveTimer) return
  clearTimeout(requirementAutoSaveTimer)
  requirementAutoSaveTimer = null
  const forJob = pendingRequirementJobId
  pendingRequirementJobId = null
  if (forJob) void onRequirementsSaved({ quiet: true, jobId: forJob })
}

function filterCompanyOptions(val, update) {
  update(() => {
    const needle = val.trim().toLowerCase()
    if (!needle) {
      filteredCompanyOptions.value = companyOptions.value
      return
    }
    filteredCompanyOptions.value = companyOptions.value.filter(option => option.label.toLowerCase().includes(needle))
  })
}

function filterPersonOptions(val, update) {
  update(() => {
    const needle = val.trim().toLowerCase()
    if (!needle) {
      filteredPersonOptions.value = personOptions.value
      return
    }
    filteredPersonOptions.value = personOptions.value.filter(option => option.label.toLowerCase().includes(needle))
  })
}

function filterVenueOptions(val, update) {
  update(() => {
    const needle = val.trim().toLowerCase()
    if (!needle) {
      filteredVenueOptions.value = venueOptions.value
      return
    }
    filteredVenueOptions.value = venueOptions.value.filter(option => option.label.toLowerCase().includes(needle))
  })
}

watch(companyOptions, (options) => {
  filteredCompanyOptions.value = options
}, { immediate: true })

watch(personOptions, (options) => {
  filteredPersonOptions.value = options
}, { immediate: true })

watch(venueOptions, (options) => {
  filteredVenueOptions.value = options
}, { immediate: true })

watch(() => form.value, () => { isDirty.value = true }, { deep: true })

// The warehouse scans this job (and others edit it) while the page is open.
// Show their changes live: with no edit pending here, take this job's rows as
// the server has them; while an edit is pending or saving, only bring in the
// picked counts and lines a scan added, so the edit is not lost.
watch(() => jobsStore.requirements, () => {
  const jobId = currentJob.value?.id
  if (!jobId || isNewJob.value) return
  if (!requirementAutoSaveTimer && !requirementSavesInFlight) {
    syncRequirementRows(jobId)
    return
  }
  mergeScannedProgress(jobId)
})

function mergeScannedProgress(jobId) {
  const serverRows = jobsStore.requirements.filter(req => req.job_id === jobId)
  const added = mergeScannedProgressIntoRows([...requirementRows.value, ...rentalRequirementRows.value], serverRows)
  const productMap = productById.value
  for (const row of added) {
    if (isRentalProduct(productMap.get(row.product_id))) rentalRequirementRows.value.push(row)
    else requirementRows.value.push(row)
  }
  // Known to the page now, so saving does not log them as lines the user added.
  if (added.length) lastSavedRequirementRows.value = [...lastSavedRequirementRows.value, ...added.map(row => ({ ...row }))]
}

// Crew requirement changes made elsewhere (e.g. in the quote builder on this
// same page) should refresh the crew requirements (Personalbehov) panel live.
// Note: Pinia unwraps store refs, so read `crewStore.crewRevision` (not `.value`).
watch(() => crewStore.crewRevision, () => {
  if (currentJob.value?.id) loadCrewData()
})

watch(() => form.value.invoice_paid, (paid) => {
  if (paid && !form.value.invoice_paid_at) {
    form.value.invoice_paid_at = normalizeDate(new Date())
  }
  if (!paid) {
    form.value.invoice_paid_at = null
  }
})

watch(() => form.value.company_id, (newCompanyId, oldCompanyId) => {
  if (newCompanyId !== oldCompanyId && form.value.contact_person_id) {
    const person = personsStore.persons.find(p => p.id === form.value.contact_person_id)
    if (person && person.company_id !== newCompanyId) {
      form.value.contact_person_id = null
    }
  }
})

watch(() => form.value.start_date, (startDate) => {
  const normalizedStart = normalizeDate(startDate)
  if (!normalizedStart) return

  if (form.value.start_date !== normalizedStart) {
    form.value.start_date = normalizedStart
  }

  const shownEnd = normalizeDate(form.value.end_date)
  const chosenEnd = movedEnd && movedEnd.to === shownEnd ? movedEnd.from : shownEnd
  const tooEarly = !chosenEnd || dateSortKey(chosenEnd) < dateSortKey(normalizedStart)
  const nextEnd = tooEarly ? normalizedStart : chosenEnd
  movedEnd = tooEarly ? { from: chosenEnd, to: nextEnd } : null
  if (form.value.end_date !== nextEnd) form.value.end_date = nextEnd
  // Moved along with a start date someone just changed: save the two together.
  if (nextEnd !== shownEnd && autoForm.session.value?.pending?.start_date) {
    autoForm.markDirty('end_date', nextEnd, 'typed', 'end_date')
  }
})

const productById = computed(() => {
  const map = new Map()
  for (const product of inventoryStore.products || []) map.set(product.id, product)
  return map
})

const jobRequirementRows = computed(() => (
  cloneRequirementRows(requirementRows.value)
    .map(row => ({ ...row, product: productById.value.get(row.product_id) || null }))
    .sort((a, b) => String(a.product?.name || '').localeCompare(String(b.product?.name || '')))
))

const crewMemberById = computed(() => {
  const map = new Map()
  for (const member of crewStore.members || []) map.set(member.id, member)
  return map
})
function ownerNameById(id) {
  return crewMemberById.value.get(id)?.name || null
}

// Per-rental owner breakdown: aggregate required quantities by effective owner
// captured as a snapshot when each requirement was saved.
const ownerBreakdown = computed(() => {
  const totals = new Map()
  for (const row of jobRequirementRows.value) {
    const qty = Math.max(0, Number(row.quantity_required || 0))
    if (qty <= 0) continue
    const ownerId = row.snapshot_owner_crew_id ?? null
    const key = ownerId ?? 0
    totals.set(key, (totals.get(key) || 0) + qty)
  }
  return [...totals.entries()].map(([ownerId, quantity]) => ({
    ownerId: ownerId || null,
    name: ownerId ? ownerNameById(ownerId) : t('inventory.noOwner'),
    quantity,
  }))
})

// Vendor catalog items referenced by purchase lines without their own price;
// their cost plus the quote markup is the line price (same as the quote).
const vendorProductById = ref(new Map())
const unpricedVendorProductIds = computed(() => [...new Set(
  [...requirementRows.value, ...rentalRequirementRows.value]
    .filter(row => row.vendor_product_id && (row.unit_price === null || row.unit_price === undefined || row.unit_price === ''))
    .map(row => row.vendor_product_id)
)].sort((a, b) => a - b))

watch(() => unpricedVendorProductIds.value.join(','), async () => {
  const ids = unpricedVendorProductIds.value
  const rows = await purchasingStore.fetchVendorProductsByIds(ids)
  vendorProductById.value = new Map(rows.map(row => [row.id, row]))
}, { immediate: true })

// Matches the quote's rental and purchase lines (before crew and VAT): each
// line's own price, otherwise the product's client price per day, or vendor
// cost plus markup for purchased items.
const summaryTotals = computed(() => {
  const startDate = normalizeDate(form.value.start_date || currentJob.value?.start_date)
  const endDate = normalizeDate(form.value.end_date || currentJob.value?.end_date)
  const startKey = dateSortKey(startDate)
  const endKey = dateSortKey(endDate)
  const rentalDays = startKey && endKey && endKey >= startKey
    ? Math.max(1, Math.round((new Date(endDate).getTime() - new Date(startDate).getTime()) / 86400000) + 1)
    : 1

  return summarizeRequirements([...requirementRows.value, ...rentalRequirementRows.value], {
    productById: productById.value,
    vendorProductById: vendorProductById.value,
    rentalDays,
    markupFactor: quoteMarkupFactor(quotesStore.settings),
  })
})

const companyDisplayName = computed(() => {
  const selected = companiesStore.companies.find(company => company.id === (form.value.company_id || currentJob.value?.company_id))
  return selected?.name || form.value.company_name || currentJob.value?.company_name || t('jobs.unassigned')
})

const venueDisplayName = computed(() => {
  const selected = venuesStore.venues.find(venue => venue.id === (form.value.venue_id || currentJob.value?.venue_id))
  return selected?.name || form.value.venue_name || currentJob.value?.venue_name || t('jobs.unassigned')
})

const projectDisplayName = computed(() => (
  projectsStore.projects.find(project => project.id === (form.value.project_id || currentJob.value?.project_id))?.name || t('jobs.unassigned')
))

const formattedDateRange = computed(() => `${formatDate(form.value.start_date || currentJob.value?.start_date)} ${t('jobs.to')} ${formatDate(form.value.end_date || currentJob.value?.end_date)}`)

const selectedVenueLocationQuery = computed(() => {
  if (form.value.venue_id) {
    const venue = venuesStore.venues.find(v => v.id === form.value.venue_id)
    return locationQueryFromParts(venue || {})
  }
  return ''
})

const selectedVenueMapLink = computed(() => googleMapsSearchUrl(selectedVenueLocationQuery.value))
const selectedVenueMapEmbedUrl = computed(() => googleMapsEmbedUrl(selectedVenueLocationQuery.value))

function customFieldLabel(label) {
  return translateMaybePrefillCustomFieldLabel(label, t)
}

function formatFieldValue(field) {
  if (field.value == null) return '—'
  if (field.value_type === 'boolean') return field.value === 'true' || field.value === true ? t('common.true') : t('common.false')
  return String(field.value)
}

function productNameForId(id) {
  const p = inventoryStore.products.find(p => p.id === id)
  return p ? `${p.sku} · ${p.name}` : `#${id}`
}

async function loadFieldRows() {
  if (!currentJob.value?.id) {
    jobFieldRows.value = []
    return
  }
  try {
    const data = await customFieldsStore.fetchEntityValues('job', currentJob.value.id)
    jobFieldRows.value = Array.isArray(data?.values) ? data.values.map(v => ({ ...v })) : []
  } catch {
    jobFieldRows.value = []
  }
}

function reloadFieldRows() {
  void loadFieldRows()
}

async function loadCrewData() {
  if (!currentJob.value?.id) return
  try {
    crewRequirementRows.value = await crewStore.fetchJobCrewRequirements(currentJob.value.id)
  } catch {
    crewRequirementRows.value = []
  }
  try {
    crewAssignmentRows.value = await crewStore.fetchJobCrewAssignments(currentJob.value.id)
  } catch {
    crewAssignmentRows.value = []
  }
}

async function deleteCrewRequirement(req) {
  $q.dialog({
    title: t('crew.deleteRequirement'),
    message: t('crew.deleteRequirementConfirm', { name: req.crew_role_name || req.custom_role_name || t('crew.unknownRole') }),
    cancel: t('app.actions.cancel'),
    ok: t('app.actions.delete'),
    persistent: true,
  }).onOk(async () => {
    try {
      await crewStore.deleteJobCrewRequirement(currentJob.value.id, req.id)
      await loadCrewData()
      $q.notify(isOnline()
        ? { type: 'positive', message: t('crew.requirementDeleted') }
        : { type: 'warning', message: t('app.offlineQueueHint') })
    } catch (err) {
      $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('crew.failedToDelete') })
    }
  })
}

async function unassignCrew(assignment) {
  $q.dialog({
    title: t('crew.unassign'),
    message: t('crew.unassignConfirm', { member: assignment.crew_member_name, role: assignment.crew_role_name }),
    cancel: t('app.actions.cancel'),
    ok: t('app.actions.delete'),
    persistent: true,
  }).onOk(async () => {
    try {
      await crewStore.deleteCrewAssignment(assignment.id)
      await loadCrewData()
      $q.notify(isOnline()
        ? { type: 'positive', message: t('crew.memberUnassigned') }
        : { type: 'warning', message: t('app.offlineQueueHint') })
    } catch (err) {
      $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('crew.failedToUnassign') })
    }
  })
}

function openCrewAssignment(requirementId) {
  selectedCrewRequirementId.value = requirementId
  crewAssignmentDialogOpen.value = true
}

function onCrewAssignmentSaved() {
  selectedCrewRequirementId.value = null
  loadCrewData()
}

function onCompanySelected(company) {
  form.value.company_id = company.id
  form.value.company_name = company.name
}

function onCompanyCreated(company) {
  form.value.company_id = company.id
}

function onPersonCreated(person) {
  form.value.contact_person_id = person.id
}

function onVenueSelected(venue) {
  form.value.venue_id = venue.id
  form.value.venue_name = venue.name
}

function onVenueCreated(venue) {
  form.value.venue_id = venue.id
  form.value.venue_name = venue.name
}

async function generateJobCode(force = false) {
  if (!force && form.value.job_code) return
  generatingJobCode.value = true
  try {
    const code = await jobsStore.generateJobCode('JOB-')
    if (code) form.value.job_code = code
  } finally {
    generatingJobCode.value = false
  }
}

function syncFromJob(job) {
  // Persist any pending requirement auto-save before these local rows are
  // replaced (e.g. the user switched jobs mid-debounce), so the edit is not lost.
  flushRequirementAutoSave()

  if (!job) {
    form.value = emptyForm()
    requirementRows.value = []
    rentalRequirementRows.value = []
    jobFieldRows.value = []
    isDirty.value = false
    return
  }

  movedEnd = null
  form.value = {
    job_code: job.job_code ?? '',
    status: job.status ?? 'draft',
    description: job.description ?? '',
    company_id: job.company_id ?? null,
    company_name: job.company_name ?? '',
    contact_person_id: job.contact_person_id ?? null,
    owner_id: job.owner_id ?? null,
    venue_id: job.venue_id ?? null,
    site_id: job.site_id ?? null,
    venue_name: job.venue_name ?? '',
    project_id: job.project_id ?? null,
    location_in_venue: job.location_in_venue ?? '',
    start_date: normalizeDate(job.start_date),
    end_date: normalizeDate(job.end_date),
    sales_price: job.sales_price == null ? null : Number(job.sales_price),
    invoice_paid: Boolean(job.invoice_paid),
    invoice_paid_at: normalizeDate(job.invoice_paid_at),
    email_notifications_enabled: job.email_notifications_enabled !== false,
    notes: job.notes ?? '',
  }

  syncRequirementRows(job.id)
  autoBaseline.value = { ...form.value }

  isDirty.value = false
  void loadFieldRows()
  void loadCrewData()
}

function setRequirementQty(productId, value) {
  const qty = Math.max(0, Number(value || 0))
  const row = requirementRows.value.find(item => item.product_id === productId)
  if (row) {
    row.quantity_required = qty
    if (qty === 0) {
      removeRequirementRow(productId)
    } else {
      scheduleRequirementAutoSave()
    }
    return
  }
  if (qty > 0) {
    requirementRows.value.push({ product_id: productId, quantity_required: qty, quantity_picked: 0, notes: null })
    scheduleRequirementAutoSave()
  }
}

function removeRequirementRow(productId) {
  const row = requirementRows.value.find(item => item.product_id === productId)
  if (!row) return
  
  // Preserve rows with any picked quantity by setting quantity_required to 0
  if ((row.quantity_picked ?? 0) > 0) {
    row.quantity_required = 0
  } else {
    requirementRows.value = requirementRows.value.filter(item => item.product_id !== productId)
  }
  scheduleRequirementAutoSave()
}

async function loadData() {
  pageLoading.value = true
  try {
    await Promise.all([
      jobsStore.fetchAll(),
      inventoryStore.fetchAll(),
      companiesStore.fetchAll(),
      personsStore.fetchAll(),
      venuesStore.fetchAll(),
      projectsStore.fetchAll(),
      settingsStore.fetchCompanyProfile(),
      settingsStore.fetchIntegrations(),
      settingsStore.fetchTwentyConfig().then(data => { twentyConfig.value = data }).catch(() => { twentyConfig.value = null }),
    ])

    if (isNewJob.value) {
      const companyId = Number(route.query.companyId || 0)
      const venueId = Number(route.query.venueId || 0)
      const projectId = Number(route.query.projectId || 0)
      const company = companyId > 0 ? companiesStore.companies.find(c => c.id === companyId) : null
      const venue = venueId > 0 ? venuesStore.venues.find(v => v.id === venueId) : null
      form.value = emptyForm()
      generateJobCode()
      if (company) {
        form.value.company_id = company.id
        form.value.company_name = company.name
      }
      if (venue) {
        form.value.venue_id = venue.id
        form.value.venue_name = venue.name
      }
      if (projectId > 0) {
        form.value.project_id = projectId
      }
    } else {
      syncFromJob(currentJob.value)
      void caseSuggestionsStore.refreshJob(currentJob.value?.id || 0)
    }
  } finally {
    pageLoading.value = false
  }

  if (!isNewJob.value && Object.keys(eventoryBookingIds()).length > 0) {
    verifyEventoryJobs()
  }
}

async function createJob() {
  if (!authStore.canEdit) return

  const valid = await formRef.value?.validate()
  if (!valid || datesWrong.value) return

  saving.value = true
  try {
    const selectedCompany = companiesStore.companies.find(company => company.id === form.value.company_id)
    const selectedVenue = venuesStore.venues.find(venue => venue.id === form.value.venue_id)

    const payload = {
      ...form.value,
      company_name: selectedCompany?.name || form.value.company_name || '',
      venue_name: selectedVenue?.name || form.value.venue_name || '',
      start_date: normalizeDate(form.value.start_date),
      end_date: normalizeDate(form.value.end_date),
      sales_price: form.value.sales_price == null || form.value.sales_price === '' ? null : Number(form.value.sales_price),
      invoice_paid: Boolean(form.value.invoice_paid),
      invoice_paid_at: form.value.invoice_paid ? normalizeDate(form.value.invoice_paid_at) : null,
      email_notifications_enabled: !!form.value.email_notifications_enabled,
    }

    const savedJob = await jobsStore.createJob(payload)
    // A new job has no id yet, so requirements added in the dialog stay local
    // until the job is created — persist them as soon as it exists.
    if (savedJob.id > 0 && (requirementRows.value.length || rentalRequirementRows.value.length)) {
      await jobsStore.persistJobRequirements(savedJob.id, [
        ...requirementRows.value,
        ...rentalRequirementRows.value,
      ])
    }
    $q.notify({ type: 'positive', message: t('jobs.jobCreated') })
    await router.replace(`/jobs/${savedJob.id}`)
  } catch (err) {
    console.error('Failed to create job:', err)
    $q.notify({ type: 'negative', message: err?.response ? formatApiError(err) : t('jobs.createFailed') })
  } finally {
    saving.value = false
  }
}

// The page has no Save button: form fields persist through the auto-save
// coordinator and requirement rows through their own debounced auto-save.
// Enter in the form flushes whatever is still pending (or creates a new job).
async function onFormSubmit() {
  if (isNewJob.value) {
    await createJob()
    return
  }
  await autoForm.flush('submit')
  flushRequirementAutoSave()
}

function goBack() {
  router.push('/jobs')
}

// ── Purchase orders ───────────────────────────────────────────────────────────
const poBuilderOpen = ref(false)
const poBuilderJobIds = ref([])
const poBuilderPoId = ref(null)
const poBuilderSupplier = ref(null)

const addToPoOpen = ref(false)
const poList = ref([])
const poListLoading = ref(false)
const pickedPo = ref([])

const poPickerColumns = computed(() => [
  { name: 'po_number', label: t('purchasing.poNumber'), field: 'po_number', align: 'left' },
  { name: 'supplier_name', label: t('purchasing.supplier'), field: 'supplier_name', align: 'left' },
  { name: 'status', label: t('purchasing.status'), field: 'status', align: 'left' },
  {
    name: 'total_base',
    label: t('purchasing.total'),
    field: (row) => (row.total_base != null ? `${row.total_base} ${row.report_currency}` : '—'),
    align: 'right',
  },
])

const stagewireReady = ref(false)

async function loadStagewireReady() {
  try {
    const { data } = await api.get('/api/v1/settings/integrations/stagewire-instances')
    stagewireReady.value = (data || []).some((i) => i.enabled && i.api_url && i.has_api_key)
  } catch {
    stagewireReady.value = false
  }
}

async function openInStagewire() {
  if (!currentJob.value?.id) return
  try {
    const { data } = await api.get(`/api/v1/settings/integrations/stagewire/job-link/${currentJob.value.id}`)
    window.open(data.url, '_blank')
  } catch (err) {
    const detail = err?.response?.data?.detail || err?.message || 'Could not open Stagewire'
    $q.notify({ type: 'negative', message: detail })
  }
}

function openJobPo() {
  poBuilderJobIds.value = [currentJobId.value]
  poBuilderPoId.value = null
  poBuilderSupplier.value = null
  poBuilderOpen.value = true
}

function openAddToPo() {
  pickedPo.value = []
  poListLoading.value = true
  purchasingStore
    .fetchPurchaseOrders()
    .then(() => {
      poList.value = purchasingStore.purchaseOrders
    })
    .catch(() => {
      poList.value = []
    })
    .finally(() => {
      poListLoading.value = false
    })
  addToPoOpen.value = true
}

function startAddToPo() {
  if (!pickedPo.value.length) return
  const po = pickedPo.value[0]
  addToPoOpen.value = false
  poBuilderJobIds.value = [currentJobId.value]
  poBuilderPoId.value = po.id
  poBuilderSupplier.value = po.supplier_company_id
  poBuilderOpen.value = true
}

function onPoBuilderDone() {
  $q.notify({ type: 'positive', message: t('purchasing.createPo') })
}

onMounted(() => {
  loadStagewireReady()
})

onMounted(async () => {
  await loadData()
  if (!crewStore.members.length) crewStore.fetchMembers().catch(() => {})
  // The quote markup prices purchased items in the summary; non-fatal.
  if (authStore.canSeeFinances && !Object.keys(quotesStore.settings || {}).length) quotesStore.fetchSettings().catch(() => {})
})

// Persist a pending requirement auto-save before the page goes away so an edit
// made right before navigating is not dropped.
onBeforeUnmount(() => {
  flushRequirementAutoSave()
})

watch(currentJob, (job) => {
  if (isNewJob.value) return
  const hasPendingEdits = Object.keys(autoForm.session.value?.pending || {}).length > 0
  if (!isDirty.value && !hasPendingEdits) syncFromJob(job)
})

watch(() => route.params.jobId, async (next, prev) => {
  if (next === prev) return
  await loadData()
})
</script>

<style scoped>
.eventory-highlight-field {
  animation: eventory-pulse 0.6s ease-in-out 3;
  border-radius: 4px;
}

@keyframes eventory-pulse {
  0%, 100% { box-shadow: none; }
  50% { box-shadow: 0 0 0 3px rgba(255, 193, 7, 0.6); }
}
</style>

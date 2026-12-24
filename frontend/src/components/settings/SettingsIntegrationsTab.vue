<template>
   <q-card class="ec-card q-pa-md">
     <div class="ec-card-title q-mb-sm">{{ t('settings.integrations.title') }}</div>
     <div class="text-body2 q-mb-md">{{ t('settings.integrations.description') }}</div>
   </q-card>

   <StagewireInstancesCard />

   <q-card class="ec-card q-pa-md q-mt-md">
     <div class="row items-center justify-between q-mb-sm">
       <div class="ec-card-title">{{ t('settings.integrations.eventoryInstances') }}</div>
       <q-btn color="secondary" icon="add" :label="t('settings.integrations.addInstance')" dense unelevated @click="addEventoryInstance" />
     </div>
     <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.integrations.eventoryInstancesHint') }}</div>

     <div
       v-for="(instance, index) in integrationsDraft.eventory_instances"
       :key="instance._draftKey || index"
       class="ec-card ec-card--inset q-pa-md q-mb-md"
     >
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-md-4">
          <q-input
            v-model="instance.name"
            :label="t('settings.integrations.instanceName')"
            outlined
            dense
            @update:model-value="value => onEventoryInstanceNameInput(index, value)"
          />
        </div>
        <div class="col-12 col-md-4">
          <q-input
            v-model="instance.id"
            :label="t('settings.integrations.instanceKey')"
            outlined
            dense
            :hint="t('settings.integrations.instanceKeyHint')"
            @update:model-value="value => onEventoryInstanceIdInput(index, value)"
            @blur="() => onEventoryInstanceIdBlur(index)"
          />
        </div>
        <div class="col-12 col-md-4 row items-center justify-end">
          <q-toggle v-model="instance.enabled" :label="t('settings.sso.enabled')" color="primary" class="q-mr-sm" />
          <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" :disable="integrationsDraft.eventory_instances.length <= 1" @click="removeEventoryInstance(index)" />
        </div>
      </div>
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-md-3">
          <q-select
            v-model="instance.sync_interval_minutes"
            :options="integrationSyncIntervalOptions"
            :label="t('settings.integrations.syncInterval')"
            outlined
            dense
            emit-value
            map-options
          />
        </div>
        <div class="col-12 col-md-3">
          <q-input v-model="instance.supplier_name" :label="t('settings.integrations.supplierName')" :hint="t('settings.integrations.supplierNameHint')" outlined dense />
        </div>
        <div class="col-12 col-md-3">
          <q-input v-model="instance.api_url" :label="t('settings.integrations.apiUrl')" outlined dense :placeholder="t('settings.integrations.apiUrlPlaceholder')" />
        </div>
        <div class="col-12 col-md-3">
          <q-input v-model="instance.api_key" :label="t('settings.integrations.apiKey')" outlined dense type="password" autocomplete="new-password" :placeholder="instance.has_api_key && !instance.api_key ? t('settings.secretSaved') : ''" />
        </div>
        <div class="col-12 col-md-3">
          <q-input v-model="instance.username" :label="t('settings.integrations.username')" outlined dense />
        </div>
        <div class="col-12 col-md-3">
          <q-input v-model="instance.password" :label="t('settings.integrations.password')" outlined dense type="password" autocomplete="new-password" :placeholder="instance.has_password && !instance.password ? t('settings.secretSaved') : ''" />
        </div>
        <div class="col-12 col-md-3">
          <q-input v-model="instance.token_endpoint" :label="t('settings.integrations.tokenEndpoint')" outlined dense :placeholder="t('settings.integrations.tokenEndpointPlaceholder')" />
        </div>
        <div class="col-12 col-md-3">
          <CalcInput live nullable v-model="instance.price_margin_percent" :min="0" :label="t('settings.integrations.priceMarginPercent')" outlined dense />
        </div>
      </div>
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-md-3">
          <q-toggle v-model="instance.create_jobs" :label="t('settings.integrations.createEventoryJobs')" color="primary" />
        </div>
        <div v-if="instance.create_jobs" class="col-12 col-md-4">
          <q-input v-model="instance.rental_customer_id" :label="t('settings.integrations.rentalCustomerId')" :hint="t('settings.integrations.rentalCustomerIdHint')" outlined dense />
        </div>
      </div>
      <div class="row items-center q-gutter-sm">
        <q-btn
          color="secondary"
          icon="wifi_tethering"
          :label="t('settings.integrations.testConnection')"
          unelevated
          :loading="isIntegrationTesting('eventory', instance.id)"
          @click="testIntegration('eventory', instance, instance.id)"
        />
        <q-btn
          color="primary"
          icon="preview"
          :label="t('settings.integrations.previewProducts')"
          unelevated
          :loading="isEventoryPreviewLoading(instance.id)"
          @click="previewEventoryProducts(instance.id)"
        />
        <q-btn
          color="accent"
          icon="sync"
          :label="t('settings.integrations.syncNow')"
          unelevated
          :loading="isEventorySyncLoading(instance.id)"
          @click="syncEventoryProducts(instance.id)"
        />
        <q-badge
          :class="integrationHealth('eventory', instance.id).chipClass"
          :label="integrationHealth('eventory', instance.id).label"
        />
        <span v-if="integrationResult('eventory', instance.id)" class="text-caption ec-text-muted">
          {{ integrationResult('eventory', instance.id).message }}
        </span>
      </div>
      <div v-if="eventoryPreviewResult(instance.id)" class="text-caption ec-text-muted q-mt-xs">
        {{ t('settings.integrations.previewCount', { count: eventoryPreviewResult(instance.id).count }) }}
      </div>
      <q-table
        v-if="eventoryPreviewResult(instance.id)?.products?.length"
        :rows="eventoryPreviewResult(instance.id).products.slice(0, 8)"
        :columns="eventoryPreviewColumns"
        row-key="id"
        dense
        flat
        bordered
        hide-pagination
        class="q-mt-sm"
      />
      <div v-if="eventorySyncResult(instance.id)" class="text-caption ec-text-muted q-mt-xs">
        {{ eventorySyncResult(instance.id).message }}
      </div>
      <q-banner
        v-if="isEventorySyncLoading(instance.id)"
        class="bg-info text-white rounded-borders q-mt-sm"
        dense
      >
        <div class="text-caption q-mb-xs">{{ eventorySyncProgressLabel(instance.id) }}</div>
        <q-linear-progress
          :value="eventorySyncProgress(instance.id) / 100"
          color="white"
          track-color="rgba(255,255,255,0.35)"
        />
      </q-banner>
      <div class="text-caption ec-text-muted q-mt-xs">
        {{ t('settings.integrations.lastSync') }}: {{ eventorySyncStamp(instance) }}
      </div>
    </div>

     <div class="row justify-end q-mt-sm">
       <q-btn color="positive" :label="t('settings.integrations.eventory.save')" unelevated :loading="integrationsSaving" @click="saveIntegrations" />
     </div>
   </q-card>

   <q-card class="ec-card q-pa-md q-mt-md">
     <div class="row items-center justify-between q-mb-sm">
       <div class="ec-card-title">{{ t('settings.integrations.productionplanner.title') }}</div>
       <q-toggle
         v-model="integrationsDraft.productionplanner.enabled"
         :label="t('settings.integrations.productionplanner.enabled')"
         color="primary"
       />
     </div>
     <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.integrations.productionplanner.description') }}</div>

      <div class="row q-col-gutter-sm q-mb-sm">
         <div class="col-12 col-md-6">
           <q-input
             v-model="integrationsDraft.productionplanner.api_key"
            :label="t('settings.integrations.productionplanner.apiKey')"
            :placeholder="integrationsDraft.productionplanner.has_api_key && !integrationsDraft.productionplanner.api_key ? t('settings.integrations.productionplanner.apiKeySaved') : t('settings.integrations.productionplanner.apiKeyPlaceholder')"
            :hint="integrationsDraft.productionplanner.has_api_key && !integrationsDraft.productionplanner.api_key ? t('settings.integrations.productionplanner.apiKeySavedHint') : t('settings.integrations.productionplanner.apiKeyHint')"
            outlined
            dense
            type="password"
          />
        </div>
        <div class="col-12 col-md-6">
          <q-input
            v-model="integrationsDraft.productionplanner.base_url"
            :label="t('settings.integrations.productionplanner.baseUrl')"
            :placeholder="t('settings.integrations.productionplanner.baseUrlDefault')"
            outlined
            dense
          />
        </div>
      </div>
      <div v-if="integrationsDraft.productionplanner.enabled" class="row items-center q-gutter-sm">
        <q-btn
          color="secondary"
          icon="wifi_tethering"
          :label="t('settings.integrations.productionplanner.connectionTest')"
          unelevated
          :loading="isIntegrationTesting('productionplanner', 'productionplanner')"
          @click="testIntegration('productionplanner', integrationsDraft.productionplanner, 'productionplanner')"
        />
        <q-badge
          :class="integrationHealth('productionplanner', 'productionplanner').chipClass"
          :label="integrationHealth('productionplanner', 'productionplanner').label"
        />
        <span v-if="integrationResult('productionplanner', 'productionplanner')" class="text-caption ec-text-muted">
          {{ integrationResult('productionplanner', 'productionplanner').message }}
        </span>
      </div>
       <div class="row justify-end q-mt-sm">
         <q-btn color="positive" :label="t('settings.integrations.productionplanner.save')" unelevated :loading="integrationsSaving" @click="saveProductionPlanner" />
       </div>
   </q-card>

   <q-card class="ec-card q-pa-md q-mt-md">
     <div class="row items-center justify-between q-mb-sm">
       <div class="ec-card-title">{{ t('settings.integrations.twenty.title') }}</div>
       <q-toggle
         v-model="twentyDraft.enabled"
         :label="t('settings.integrations.twenty.enabled')"
         color="primary"
       />
     </div>
     <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.integrations.twenty.description') }}</div>

      <div class="row q-col-gutter-sm q-mb-sm">
         <div class="col-12 col-md-5">
           <q-input
             v-model="twentyDraft.api_key"
            :label="t('settings.integrations.twenty.apiKey')"
            :placeholder="twentyDraft.has_api_key && !twentyDraft.api_key ? t('settings.integrations.twenty.apiKeySaved') : t('settings.integrations.twenty.apiKeyPlaceholder')"
            :hint="twentyDraft.has_api_key && !twentyDraft.api_key ? t('settings.integrations.twenty.apiKeySavedHint') : t('settings.integrations.twenty.apiKeyHint')"
            outlined
            dense
            type="password"
          />
        </div>
        <div class="col-12 col-md-5">
          <q-input
            v-model="twentyDraft.base_url"
            :label="t('settings.integrations.twenty.baseUrl')"
            :placeholder="t('settings.integrations.twenty.baseUrlDefault')"
            outlined
            dense
          />
        </div>
        <div class="col-12 col-md-2">
          <q-select
            v-model="twentyDraft.sync_interval_minutes"
            :options="integrationSyncIntervalOptions"
            :label="t('settings.integrations.twenty.syncInterval')"
            outlined
            dense
            emit-value
            map-options
          />
        </div>
      </div>
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-md-6">
          <q-input
            v-model="twentyDraft.webhook_secret"
            :label="t('settings.integrations.twenty.webhookSecret')"
            :placeholder="twentyDraft.has_webhook_secret && !twentyDraft.webhook_secret ? t('settings.integrations.twenty.webhookSecretSaved') : t('settings.integrations.twenty.webhookSecretPlaceholder')"
            :hint="twentyDraft.has_webhook_secret && !twentyDraft.webhook_secret ? t('settings.integrations.twenty.webhookSecretSavedHint') : t('settings.integrations.twenty.webhookSecretHint')"
            outlined
            dense
            type="password"
          >
            <template #append>
              <q-btn flat dense icon="autorenew" size="sm" color="secondary" @click="generateWebhookSecret" :title="t('settings.integrations.twenty.generateSecret')" />
            </template>
          </q-input>
        </div>
        <div class="col-12 col-md-6">
          <q-input
            v-model="twentyDraft.webhook_base_url"
            :label="t('settings.integrations.twenty.webhookBaseUrl')"
            :placeholder="twentyDraft.default_webhook_base_url || t('settings.integrations.twenty.webhookBaseUrlPlaceholder')"
            :hint="twentyDraft.webhook_base_url_is_env ? t('settings.integrations.twenty.webhookBaseUrlLockedHint') : t('settings.integrations.twenty.webhookBaseUrlHint')"
            :disable="twentyDraft.webhook_base_url_is_env"
            outlined
            dense
            clearable
          />
        </div>
      </div>
      <div v-if="twentyDraft.enabled" class="row items-center q-gutter-sm q-mb-sm">
        <q-btn
          color="secondary"
          icon="wifi_tethering"
          :label="t('settings.integrations.twenty.testConnection')"
          unelevated
          :loading="twentyTesting"
          @click="testTwentyConnection"
        />
        <q-badge
          :class="integrationHealth('twenty', 'twenty').chipClass"
          :label="integrationHealth('twenty', 'twenty').label"
        />
        <span v-if="twentyTestResult" class="text-caption ec-text-muted">
          {{ twentyTestResult.message }}
          <template v-if="twentyTestResult.workspace_name"> — {{ twentyTestResult.workspace_name }}</template>
        </span>
      </div>

      <template v-if="twentyDraft.enabled">
        <q-separator class="q-my-sm" />

        <div class="text-subtitle2 q-mb-sm">{{ t('settings.integrations.twenty.syncStatus') }}</div>
        <div v-if="twentySyncStatus" class="row q-col-gutter-sm q-mb-sm">
          <div class="col-12 col-md-4">
            <div class="text-caption ec-text-muted">{{ t('settings.integrations.twenty.lastSync') }}</div>
            <div>{{ twentySyncStatus.last_sync_at ? new Date(twentySyncStatus.last_sync_at).toLocaleString(displayLocale()) : t('settings.integrations.twenty.never') }}</div>
          </div>
          <div class="col-12 col-md-4">
            <div class="text-caption ec-text-muted">{{ t('settings.integrations.twenty.totalSynced') }}</div>
            <div>{{ twentySyncStatus.total_synced }}</div>
          </div>
          <div class="col-12 col-md-4">
            <div class="text-caption ec-text-muted">{{ t('settings.integrations.twenty.totalFailed') }}</div>
            <div :class="twentySyncStatus.total_failed > 0 ? 'text-negative' : ''">{{ twentySyncStatus.total_failed }}</div>
          </div>
          <div v-if="twentySyncStatus.next_sync_at" class="col-12">
            <div class="text-caption ec-text-muted">{{ t('settings.integrations.twenty.nextSync') }}</div>
            <div>{{ new Date(twentySyncStatus.next_sync_at).toLocaleString(displayLocale()) }}</div>
          </div>
        </div>
        <div class="row items-center q-gutter-sm q-mb-sm">
          <q-btn
            color="accent"
            icon="sync"
            :label="t('settings.integrations.twenty.syncNow')"
            unelevated
            :loading="twentySyncing"
            :disable="twentySyncJob?.status === 'running'"
            @click="triggerTwentySync"
          />
          <q-btn
            v-if="twentyDraft.enabled"
            color="secondary"
            icon="schema"
            :label="t('settings.integrations.twenty.runSchemaSetup')"
            unelevated
            :loading="twentySchemaProvisioning"
            :disable="twentySchemaJob?.status === 'running' || twentySchemaJob?.status === 'pending'"
            @click="provisionTwentySchema"
          />
          <q-badge
            v-if="twentyDraft.schema_provisioned"
            color="positive"
            :label="t('settings.integrations.twenty.schemaProvisioned')"
          />
        </div>
        <div v-if="twentySchemaJob && ['pending', 'running'].includes(twentySchemaJob.status)" class="q-mb-sm">
          <q-linear-progress
            :value="twentySchemaJob.total ? twentySchemaJob.processed / twentySchemaJob.total : 0"
            :indeterminate="!twentySchemaJob.total"
            color="secondary"
            class="q-mt-xs"
          />
          <div class="text-caption ec-text-muted q-mt-xs">
            {{ t('settings.integrations.twenty.schemaProvisioning', {
              stage: twentySchemaJob.stage || t('settings.integrations.twenty.syncQueued'),
              processed: twentySchemaJob.processed ?? 0,
              total: twentySchemaJob.total ?? '?'
            }) }}
            <span v-if="twentySchemaJob.message"> — {{ twentySchemaJob.message }}</span>
          </div>
        </div>
        <div v-if="twentySyncJob && ['pending', 'running'].includes(twentySyncJob.status)" class="q-mb-sm">
          <q-linear-progress
            :value="twentySyncJob.total ? twentySyncJob.processed / twentySyncJob.total : 0"
            color="accent"
            class="q-mt-xs"
            :indeterminate="!twentySyncJob.total"
          />
          <div class="text-caption ec-text-muted q-mt-xs">
            {{ t('settings.integrations.twenty.syncProgress', {
              stage: twentySyncJob.stage || t('settings.integrations.twenty.syncQueued'),
              processed: twentySyncJob.processed ?? 0,
              total: twentySyncJob.total ?? '?'
            }) }}
            <span v-if="twentySyncJob.synced || twentySyncJob.failed">
              — {{ t('settings.integrations.twenty.syncCounts', {
                synced: twentySyncJob.synced ?? 0,
                failed: twentySyncJob.failed ?? 0
              }) }}
            </span>
          </div>
        </div>
        <div v-if="twentySyncStatus?.recent_logs?.length" class="q-mt-sm">
          <div class="text-caption ec-text-muted q-mb-xs">{{ t('settings.integrations.twenty.recentLogs') }}</div>
          <q-table
            :rows="twentySyncStatus.recent_logs.slice(0, 10)"
            :columns="twentyLogColumns"
            row-key="id"
            dense
            flat
            bordered
            hide-pagination
          />
        </div>
      </template>

       <div class="row justify-end q-mt-sm">
         <q-btn color="positive" :label="t('settings.integrations.twenty.save')" unelevated :loading="integrationsSaving" @click="saveTwentyConfig" />
       </div>
   </q-card>

   <q-card class="ec-card q-pa-md q-mt-md">
     <div class="row items-center justify-between q-mb-sm">
       <div class="ec-card-title">{{ t('settings.integrations.stockwire.title') }}</div>
       <div class="row q-gutter-xs">
         <q-btn color="primary" icon="person_add" :label="t('settings.integrations.stockwire.pairing.inviteButton')" dense unelevated no-caps @click="openPairing('invite')" />
         <q-btn color="primary" outline icon="link" :label="t('settings.integrations.stockwire.pairing.connectButton')" dense no-caps @click="openPairing('connect')" />
         <q-btn color="secondary" icon="add" :label="t('settings.integrations.stockwire.addInstance')" dense unelevated @click="addStockwireInstance" />
       </div>
     </div>
     <div class="text-caption ec-text-muted q-mb-sm">{{ t('settings.integrations.stockwire.description') }}</div>

    <div
      v-for="(instance, index) in integrationsDraft.stockwire_instances"
      :key="instance.id || index"
      class="ec-card ec-card--inset q-pa-md q-mb-md"
    >
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-md-4">
          <q-input
            v-model="instance.name"
            :label="t('settings.integrations.stockwire.instanceName')"
            outlined
            dense
          />
        </div>
        <div class="col-12 col-md-4">
          <q-input
            v-model="instance.id"
            :label="t('settings.integrations.stockwire.instanceKey')"
            outlined
            dense
            :hint="t('settings.integrations.stockwire.instanceKeyHint')"
          />
        </div>
        <div class="col-12 col-md-4 row items-center justify-end">
          <q-toggle v-model="instance.enabled" :label="t('settings.sso.enabled')" color="primary" class="q-mr-sm" />
          <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeStockwireInstance(index)" />
        </div>
      </div>
      <div class="row q-col-gutter-sm q-mb-sm">
        <div class="col-12 col-md-6">
          <q-input
            v-model="instance.api_url"
            :label="t('settings.integrations.stockwire.apiUrl')"
            outlined
            dense
            :placeholder="t('settings.integrations.stockwire.apiUrlPlaceholder')"
          />
        </div>
        <div class="col-12 col-md-6">
          <q-input
            v-model="instance.api_key"
            :label="t('settings.integrations.stockwire.apiKey')"
            :hint="t('settings.integrations.stockwire.apiKeyHint')"
            outlined
            dense
            type="password"
          />
        </div>
        <div class="col-12 col-md-6">
          <q-select
            v-model="instance.supplier_company_id"
            :options="companiesStore.companies.map(c => ({ label: c.name, value: c.id }))"
            :label="t('settings.integrations.stockwire.supplierCustomer')"
            :hint="t('settings.integrations.stockwire.supplierCustomerHint')"
            outlined
            dense
            emit-value
            map-options
            clearable
          />
        </div>
        <div class="col-12 col-md-6">
          <q-input
            v-model="instance.remote_customer_id"
            :label="t('settings.integrations.stockwire.remoteCustomerId')"
            :hint="t('settings.integrations.stockwire.remoteCustomerIdHint')"
            outlined
            dense
          />
        </div>
      </div>
      <div class="row q-col-gutter-md q-mb-sm">
        <div class="col-12">
          <q-toggle
            :model-value="!!(instance.create_subrent_jobs && instance.accept_subrent_jobs)"
            :label="t('settings.integrations.stockwire.subrentBothWays')"
            color="primary"
            @update:model-value="setSubrentBothWays(instance, $event)"
          />
        </div>
        <div class="col-12 col-md-6">
          <q-toggle v-model="instance.create_subrent_jobs" :label="t('settings.integrations.stockwire.createSubrentJobs')" color="primary" />
        </div>
        <div class="col-12 col-md-6">
          <q-toggle v-model="instance.accept_subrent_jobs" :label="t('settings.integrations.stockwire.acceptSubrentJobs')" color="primary" />
        </div>
        <div class="col-12 text-caption ec-text-muted">
          {{ t('settings.integrations.stockwire.subrentPermissionHint') }}
        </div>
      </div>
      <div class="q-mb-sm">
        <div class="row items-center q-mb-xs">
          <div class="text-caption ec-text-muted col">{{ t('settings.integrations.stockwire.productMappings') }}</div>
          <q-btn
            dense
            unelevated
            no-caps
            color="primary"
            icon="auto_fix_high"
            :disable="!instance.has_api_key || !instance.api_url"
            :label="t('settings.integrations.stockwire.mapping.open')"
            @click="openMapping(instance)"
          />
        </div>
        <div
          v-for="(mapping, mappingIndex) in instance.product_mappings"
          :key="`${instance.id}-mapping-${mappingIndex}`"
          class="row q-col-gutter-sm items-center q-mb-xs"
        >
          <div class="col-12 col-md-5">
            <q-select
              v-model="mapping.local_product_id"
              :options="stockwireMappingProductOptions(instance, mapping)"
              :label="t('settings.integrations.stockwire.localProduct')"
              outlined
              dense
              emit-value
              map-options
              clearable
            />
          </div>
          <div class="col-10 col-md-5">
            <q-input
              v-model="mapping.remote_product_sku"
              :label="t('settings.integrations.stockwire.remoteRentalSku')"
              outlined
              dense
            />
          </div>
          <div class="col-2 col-md-2">
            <q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeStockwireProductMapping(instance, mappingIndex)" />
          </div>
        </div>
        <q-btn
          flat
          dense
          no-caps
          icon="add"
          color="secondary"
          :label="t('settings.integrations.stockwire.addProductMapping')"
          @click="addStockwireProductMapping(instance)"
        />
      </div>
      <div class="row items-center q-gutter-sm q-mb-sm">
        <q-btn
          color="secondary"
          icon="wifi_tethering"
          :label="t('settings.integrations.stockwire.testConnection')"
          unelevated
          :loading="isStockwireTesting(instance.id)"
          @click="testStockwireConnection(instance, instance.id)"
        />
        <q-badge
          v-if="instance.link_status"
          :class="partnerLinkBadge(instance).chipClass"
          :label="partnerLinkBadge(instance).label"
        />
        <q-badge
          v-else
          :class="integrationHealth('stockwire', instance.id).chipClass"
          :label="integrationHealth('stockwire', instance.id).label"
        />
        <span v-if="stockwireTestResult(instance.id)" class="text-caption ec-text-muted">
          {{ stockwireTestResult(instance.id).message }}
        </span>
        <span v-if="instance.link_last_ok_at" class="text-caption ec-text-muted">
          {{ t('settings.integrations.stockwire.link.lastContact', { when: formatLinkTime(instance.link_last_ok_at) }) }}
        </span>
      </div>
      <div class="row items-center q-gutter-sm q-mb-sm">
        <q-btn
          color="accent"
          icon="sync"
          unelevated
          :label="t('settings.integrations.stockwire.catalogSync.button')"
          :disable="!instance.has_api_key || !instance.api_url"
          :loading="!!partnerSyncing[instance.id]"
          @click="syncPartnerCatalog(instance)"
        />
        <q-select
          v-model="instance.catalog_sync_interval_minutes"
          :options="partnerSyncIntervalOptions"
          :label="t('settings.integrations.stockwire.catalogSync.interval')"
          outlined
          dense
          emit-value
          map-options
          style="min-width: 190px"
        />
        <span class="text-caption ec-text-muted">
          <template v-if="partnerSyncing[instance.id]">{{ instance.catalog_sync_message || t('settings.integrations.stockwire.catalogSync.running') }}</template>
          <template v-else-if="instance.catalog_last_sync_at">
            {{ t('settings.integrations.stockwire.catalogSync.last', {
              when: formatLinkTime(instance.catalog_last_sync_at),
              total: instance.catalog_last_total,
              imported: instance.catalog_last_imported,
              updated: instance.catalog_last_updated,
              skipped: instance.catalog_last_skipped,
            }) }}
          </template>
          <template v-else>{{ instance.catalog_sync_message || t('settings.integrations.stockwire.catalogSync.never') }}</template>
        </span>
      </div>
      <div class="q-mb-sm">
        <div class="text-caption ec-text-muted q-mb-xs">{{ t('settings.integrations.stockwire.searchRemoteCustomers') }}</div>
        <div class="row q-col-gutter-sm">
          <div class="col-12 col-md-8">
            <q-input
              v-model="stockwireSearchQuery[instance.id]"
              :placeholder="t('settings.integrations.stockwire.searchPlaceholder')"
              outlined
              dense
              @keyup.enter="searchStockwireCustomers(instance.id, stockwireSearchQuery[instance.id])"
            >
              <template #append>
                <q-btn
                  flat
                  dense
                  round
                  icon="search" :aria-label="t('app.actions.search')"
                  :loading="stockwireSearchLoading[instance.id]"
                  @click="instance.api_url ? searchStockwireCustomers(instance.id, stockwireSearchQuery[instance.id]) : $q.notify({ type: 'warning', message: t('settings.integrations.stockwire.noApiUrl') })"
                />
              </template>
            </q-input>
          </div>
        </div>
        <div v-if="stockwireSearchResults[instance.id]" class="q-mt-sm">
          <div v-if="!stockwireSearchResults[instance.id].customers.length" class="text-caption ec-text-muted">
            {{ t('settings.integrations.stockwire.noSearchResults') }}
          </div>
          <div v-else class="text-caption ec-text-muted q-mb-xs">
            {{ t('settings.integrations.stockwire.searchResults', { count: stockwireSearchResults[instance.id].count }) }}
          </div>
          <q-list v-if="stockwireSearchResults[instance.id].customers.length" dense bordered separator class="rounded-borders">
            <q-item
              v-for="customer in stockwireSearchResults[instance.id].customers.slice(0, 10)"
              :key="customer.id"
              clickable
              @click="instance.remote_customer_id = String(customer.id)"
            >
              <q-item-section>
                <q-item-label>{{ customer.name }}</q-item-label>
                <q-item-label caption>{{ [customer.email, customer.city, customer.country].filter(Boolean).join(' · ') }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-btn flat dense size="sm" icon="person_pin" :label="t('settings.integrations.stockwire.selectAsMyId')" @click.stop="instance.remote_customer_id = String(customer.id)" />
              </q-item-section>
            </q-item>
          </q-list>
        </div>
      </div>
    </div>

    <div v-if="integrationsDraft.stockwire_instances.length" class="row justify-end q-mt-sm">
      <q-btn
        color="positive"
        :label="t('settings.integrations.stockwire.save')"
        unelevated
        :loading="integrationsSaving"
        :disable="hasIncompleteStockwireMappings"
        @click="saveStockwireInstances"
      />
    </div>
  </q-card>
  <PartnerPairingDialog
    v-model="partnerPairingOpen"
    :mode="partnerPairingMode"
    @connected="onPartnerConnected"
  />
  <PartnerProductMappingDialog
    v-model="partnerMappingOpen"
    :instance="partnerMappingInstance"
    @update:mappings="onPartnerMappingsChanged"
  />
</template>

<script setup>
// Settings > Integrations: Eventory, ProductionPlanner, Stockwire partners, Stagewire and Twenty.
import CalcInput from '../CalcInput.vue'
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from 'vue'
import { subscribeRealtime } from '../../services/realtime/client'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../../utils/display-locale'
import { api } from '../../boot/axios'
import { useInventoryStore } from '../../stores/inventory'
import { useJobsStore } from '../../stores/jobs'
import { DEFAULT_INTEGRATIONS, useSettingsStore } from '../../stores/settings'
import { useCompaniesStore } from '../../stores/companies'
import { isOnline } from '../../services/offline/orbitSync'
import StagewireInstancesCard from '../StagewireInstancesCard.vue'
import PartnerPairingDialog from '../PartnerPairingDialog.vue'
import PartnerProductMappingDialog from '../PartnerProductMappingDialog.vue'

const $q = useQuasar()
const { t } = useI18n()

const inventoryStore = useInventoryStore()
const jobsStore = useJobsStore()
const settingsStore = useSettingsStore()
const companiesStore = useCompaniesStore()
const hasIncompleteStockwireMappings = computed(() => (
  (integrationsDraft.value.stockwire_instances || []).some(instance => (
    (instance.product_mappings || []).some(mapping => (
      !Number(mapping.local_product_id)
      || !String(mapping.remote_product_sku || '').trim()
    ))
  ))
))

const integrationsDraft = ref({
  eventory_instances: DEFAULT_INTEGRATIONS.eventory_instances.map(instance => ({ ...instance })),
  productionplanner: { ...DEFAULT_INTEGRATIONS.productionplanner },
  stockwire_instances: [],
})

const integrationsSaving = ref(false)
const integrationTesting = ref({
  eventoryInstances: {},
  productionplanner: false,
})
const integrationTestResults = ref({
  eventoryInstances: {},
  productionplanner: null,
})
const eventoryPreviewLoading = ref({})
const eventoryPreviewResults = ref({})
const eventorySyncLoading = ref({})
const eventorySyncResults = ref({})
const eventorySyncPollTimers = ref({})
const eventoryDraftCounter = ref(0)

const twentyDraft = ref({
  enabled: false,
  api_key: '',
  base_url: 'https://api.twenty.com',
  has_api_key: false,
  sync_interval_minutes: 0,
  webhook_secret: '',
  has_webhook_secret: false,
  webhook_base_url: '',
  webhook_base_url_is_env: false,
  default_webhook_base_url: '',
  schema_provisioned: false,
})
const twentySchemaProvisioning = ref(false)
const twentySchemaJob = ref(null)
const twentySchemaPollInterval = ref(null)
const twentySchemaUnsubscribe = ref(null)
const twentyTesting = ref(false)
const twentyTestResult = ref(null)
const twentySyncing = ref(false)
const twentySyncJob = ref(null)
const twentySyncPollInterval = ref(null)
const twentySyncUnsubscribe = ref(null)
const twentySyncStatus = ref(null)
const twentyLogColumns = [
  { name: 'direction', label: t('settings.integrations.twenty.logDirection'), field: 'direction', align: 'left', sortable: true },
  { name: 'entity_type', label: t('settings.integrations.twenty.logEntity'), field: 'entity_type', align: 'left', sortable: true },
  { name: 'operation', label: t('settings.integrations.twenty.logOperation'), field: 'operation', align: 'left', sortable: true },
  { name: 'status', label: t('settings.integrations.twenty.logStatus'), field: 'status', align: 'left', sortable: true },
  { name: 'created_at', label: t('settings.integrations.twenty.logDate'), field: 'created_at', align: 'left', sortable: true, format: v => v ? new Date(v).toLocaleString(displayLocale()) : '' },
]

const integrationSyncIntervalOptions = [
  { label: 'Disabled', value: 0 },
  { label: '15 minutes', value: 15 },
  { label: '30 minutes', value: 30 },
  { label: '1 hour', value: 60 },
  { label: '2 hours', value: 120 },
  { label: '4 hours', value: 240 },
  { label: '8 hours', value: 480 },
  { label: '24 hours', value: 1440 },
]

const eventoryPreviewColumns = [
  { name: 'name', label: 'Name', field: 'name', align: 'left' },
  { name: 'category', label: 'Category', field: 'category', align: 'left' },
  { name: 'price', label: 'Daily Rate', field: row => Number(row.price || 0).toFixed(2), align: 'right' },
]

function normalizeEventoryInstanceKey(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '')
}

function nextEventoryDraftKey() {
  eventoryDraftCounter.value += 1
  return `eventory-draft-${eventoryDraftCounter.value}`
}

function prefillEventoryInstanceKey(nameValue, index) {
  return normalizeEventoryInstanceKey(nameValue) || `eventory-${index + 1}`
}

function withEventoryDraftMeta(instances) {
  return (instances || []).map((instance, index) => {
    const normalizedId = normalizeEventoryInstanceKey(instance.id)
    const normalizedName = String(instance.name || '').trim() || `Eventory ${index + 1}`
    const defaultId = `eventory-${index + 1}`
    const generatedFromName = prefillEventoryInstanceKey(normalizedName, index)
    const hasManualKey = !!normalizedId && normalizedId !== defaultId && normalizedId !== generatedFromName
    return {
      ...instance,
      id: normalizedId || prefillEventoryInstanceKey(normalizedName, index),
      name: normalizedName,
      _draftKey: instance._draftKey || nextEventoryDraftKey(),
      _keyManuallyEdited: Boolean(instance._keyManuallyEdited || hasManualKey),
    }
  })
}

function onEventoryInstanceNameInput(index, value) {
  const current = integrationsDraft.value.eventory_instances || []
  const instance = current[index]
  if (!instance) return

  const nextName = String(value || '')
  const nextInstances = [...current]
  const nextInstance = {
    ...instance,
    name: nextName,
  }

  if (!nextInstance._keyManuallyEdited || !String(nextInstance.id || '').trim()) {
    nextInstance.id = prefillEventoryInstanceKey(nextName, index)
  }

  nextInstances[index] = nextInstance
  integrationsDraft.value = {
    ...integrationsDraft.value,
    eventory_instances: nextInstances,
  }
}

function onEventoryInstanceIdInput(index, value) {
  const current = integrationsDraft.value.eventory_instances || []
  const instance = current[index]
  if (!instance) return

  const nextRaw = String(value || '')
  const nextInstances = [...current]
  nextInstances[index] = {
    ...instance,
    id: nextRaw,
    _keyManuallyEdited: nextRaw.trim().length > 0,
  }
  integrationsDraft.value = {
    ...integrationsDraft.value,
    eventory_instances: nextInstances,
  }
}

function onEventoryInstanceIdBlur(index) {
  const current = integrationsDraft.value.eventory_instances || []
  const instance = current[index]
  if (!instance) return

  const sanitized = normalizeEventoryInstanceKey(instance.id)
  const fallback = prefillEventoryInstanceKey(instance.name, index)
  const nextId = sanitized || fallback
  const nextInstances = [...current]
  nextInstances[index] = {
    ...instance,
    id: nextId,
    _keyManuallyEdited: Boolean(sanitized),
  }
  integrationsDraft.value = {
    ...integrationsDraft.value,
    eventory_instances: nextInstances,
  }
}

function addEventoryInstance() {
  const nextIndex = (integrationsDraft.value.eventory_instances || []).length + 1
  const name = `Eventory ${nextIndex}`
  integrationsDraft.value.eventory_instances = [
    ...(integrationsDraft.value.eventory_instances || []),
    {
      id: prefillEventoryInstanceKey(name, nextIndex - 1),
      name,
      enabled: false,
      api_url: 'https://api.eventory.se',
      api_key: '',
      username: '',
      password: '',
      token_endpoint: '',
      supplier_name: 'Eventory',
      sync_interval_minutes: 0,
      price_margin_percent: 0,
      create_jobs: false,
      rental_customer_id: '',
      last_sync_at: null,
      last_sync_imported: 0,
      last_sync_updated: 0,
      last_sync_skipped: 0,
      last_sync_total: 0,
      sync_running: false,
      sync_started_at: null,
      sync_finished_at: null,
      sync_progress_current: 0,
      sync_progress_total: 0,
      sync_progress_percent: 0,
      sync_message: null,
      _draftKey: nextEventoryDraftKey(),
      _keyManuallyEdited: false,
    },
  ]
}

function removeEventoryInstance(index) {
  const current = [...(integrationsDraft.value.eventory_instances || [])]
  if (current.length <= 1) return
  current.splice(index, 1)
  integrationsDraft.value.eventory_instances = current
}

function addStockwireInstance() {
  const nextIndex = (integrationsDraft.value.stockwire_instances || []).length + 1
  const name = `Stockwire ${nextIndex}`
  const id = name.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || `stockwire-${nextIndex}`
  integrationsDraft.value.stockwire_instances = [
    ...(integrationsDraft.value.stockwire_instances || []),
    {
      id,
      name,
      enabled: false,
      api_url: null,
      api_key: null,
      has_api_key: false,
      supplier_company_id: null,
      remote_customer_id: null,
      create_subrent_jobs: false,
      accept_subrent_jobs: false,
      catalog_sync_interval_minutes: 0,
      product_mappings: [],
    },
  ]
}

function removeStockwireInstance(index) {
  const current = [...(integrationsDraft.value.stockwire_instances || [])]
  current.splice(index, 1)
  integrationsDraft.value.stockwire_instances = current
}

function stockwireMappingProductOptions(instance, currentMapping) {
  const mappedProductIds = new Set(
    (instance.product_mappings || [])
      .filter(mapping => mapping !== currentMapping)
      .map(mapping => Number(mapping.local_product_id))
      .filter(Boolean),
  )
  return inventoryStore.products
    .filter(product => !mappedProductIds.has(Number(product.id)))
    .map(product => ({
      label: `${product.sku} - ${product.name}`,
      value: product.id,
    }))
}

const partnerSyncing = ref({})
const partnerSyncIntervalOptions = computed(() => [
  { label: t('settings.integrations.stockwire.catalogSync.off'), value: 0 },
  { label: t('settings.integrations.stockwire.catalogSync.every', { n: 15, unit: t('settings.integrations.stockwire.catalogSync.minutes') }), value: 15 },
  { label: t('settings.integrations.stockwire.catalogSync.every', { n: 1, unit: t('settings.integrations.stockwire.catalogSync.hour') }), value: 60 },
  { label: t('settings.integrations.stockwire.catalogSync.every', { n: 6, unit: t('settings.integrations.stockwire.catalogSync.hours') }), value: 360 },
  { label: t('settings.integrations.stockwire.catalogSync.every', { n: 24, unit: t('settings.integrations.stockwire.catalogSync.hours') }), value: 1440 },
])
const partnerSyncTimers = {}

function stopPartnerSyncPolling(instanceId) {
  if (partnerSyncTimers[instanceId]) clearInterval(partnerSyncTimers[instanceId])
  delete partnerSyncTimers[instanceId]
}

async function pollPartnerSync(instance, notifyWhenDone) {
  try {
    const { data } = await api.get(`/api/v1/partner-links/${encodeURIComponent(instance.id)}/sync-catalog`)
    instance.catalog_sync_message = data.message
    if (data.running) return
    stopPartnerSyncPolling(instance.id)
    partnerSyncing.value = { ...partnerSyncing.value, [instance.id]: false }
    instance.catalog_last_sync_at = data.finished_at
    instance.catalog_last_imported = data.imported
    instance.catalog_last_updated = data.updated
    instance.catalog_last_skipped = data.skipped
    instance.catalog_last_total = data.total
    await inventoryStore.fetchAll()
    if (notifyWhenDone) {
      const failed = String(data.message || '').startsWith('Sync failed')
      $q.notify({
        type: failed ? 'negative' : 'positive',
        message: failed ? data.message : t('settings.integrations.stockwire.catalogSync.done', { total: data.total, imported: data.imported }),
      })
    }
  } catch {
    stopPartnerSyncPolling(instance.id)
    partnerSyncing.value = { ...partnerSyncing.value, [instance.id]: false }
  }
}

function startPartnerSyncPolling(instance, notifyWhenDone = true) {
  stopPartnerSyncPolling(instance.id)
  partnerSyncing.value = { ...partnerSyncing.value, [instance.id]: true }
  partnerSyncTimers[instance.id] = setInterval(() => pollPartnerSync(instance, notifyWhenDone), 2000)
}

async function syncPartnerCatalog(instance) {
  if (!isOnline()) {
    $q.notify({ type: 'warning', message: t('settings.integrations.stockwire.catalogSync.requiresConnection') })
    return
  }
  try {
    const { data } = await api.post(`/api/v1/partner-links/${encodeURIComponent(instance.id)}/sync-catalog`)
    $q.notify({ type: 'info', message: data.started ? t('settings.integrations.stockwire.catalogSync.started') : data.message })
    startPartnerSyncPolling(instance)
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.stockwire.catalogSync.failed') })
  }
}

onBeforeUnmount(() => {
  Object.keys(partnerSyncTimers).forEach(stopPartnerSyncPolling)
})

const partnerPairingOpen = ref(false)
const partnerPairingMode = ref('invite')
const partnerMappingOpen = ref(false)
const partnerMappingInstance = ref(null)

function openPairing(mode) {
  partnerPairingMode.value = mode
  partnerPairingOpen.value = true
}

// Pairing writes the partner config on the server, so reload the draft from it.
async function onPartnerConnected() {
  await settingsStore.fetchIntegrations()
  integrationsDraft.value = {
    ...integrationsDraft.value,
    stockwire_instances: (settingsStore.integrations?.stockwire_instances || []).map(instance => ({ ...instance })),
  }
  await checkAllPartnerLinks()
}

// A partner that pairs with us (realtime `settings.updated`) shows up without a reload;
// existing draft instances are left untouched so unsaved edits aren't lost.
watch(
  () => settingsStore.integrations?.stockwire_instances,
  (instances) => {
    const known = new Set((integrationsDraft.value.stockwire_instances || []).map(instance => instance.id))
    const added = (instances || []).filter(instance => !known.has(instance.id))
    if (!added.length) return
    integrationsDraft.value = {
      ...integrationsDraft.value,
      stockwire_instances: [...integrationsDraft.value.stockwire_instances, ...added.map(instance => ({ ...instance }))],
    }
  },
)

function openMapping(instance) {
  partnerMappingInstance.value = instance
  partnerMappingOpen.value = true
}

function onPartnerMappingsChanged(mappings) {
  if (partnerMappingInstance.value) partnerMappingInstance.value.product_mappings = mappings
}

function addStockwireProductMapping(instance) {
  if (!Array.isArray(instance.product_mappings)) instance.product_mappings = []
  instance.product_mappings.push({ local_product_id: null, remote_product_sku: '' })
}

function removeStockwireProductMapping(instance, index) {
  instance.product_mappings = (instance.product_mappings || []).filter((_, itemIndex) => itemIndex !== index)
}

async function saveStockwireInstances() {
  if (hasIncompleteStockwireMappings.value) {
    $q.notify({ type: 'negative', message: t('settings.integrations.stockwire.incompleteProductMapping') })
    return
  }
  integrationsSaving.value = true
  try {
    const stockwireInstances = (integrationsDraft.value.stockwire_instances || []).map(instance => ({
      id: String(instance.id || '').trim() || `stockwire-${Date.now()}`,
      name: String(instance.name || '').trim() || 'Stockwire',
      enabled: Boolean(instance.enabled),
      api_url: String(instance.api_url || '').trim() || null,
      api_key: String(instance.api_key || '').trim() || null,
      supplier_company_id: instance.supplier_company_id != null ? Number(instance.supplier_company_id) : null,
      remote_customer_id: String(instance.remote_customer_id || '').trim() || null,
      create_subrent_jobs: Boolean(instance.create_subrent_jobs),
      accept_subrent_jobs: Boolean(instance.accept_subrent_jobs),
      catalog_sync_interval_minutes: Math.max(0, Number(instance.catalog_sync_interval_minutes || 0)),
      product_mappings: (instance.product_mappings || []).map(mapping => ({
        local_product_id: Number(mapping.local_product_id),
        remote_product_sku: String(mapping.remote_product_sku || '').trim(),
      })),
    }))
    const saved = await settingsStore.updateIntegrations({
      eventory_instances: (integrationsDraft.value.eventory_instances || []).map((instance, index) => {
        const { _draftKey, _keyManuallyEdited, ...persistedFields } = instance
        return {
          ...persistedFields,
          id: normalizeEventoryInstanceKey(instance.id) || prefillEventoryInstanceKey(instance.name, index),
          name: String(instance.name || '').trim() || `Eventory ${index + 1}`,
        }
      }),
      productionplanner: integrationsDraft.value.productionplanner ? {
        enabled: Boolean(integrationsDraft.value.productionplanner.enabled),
        api_key: String(integrationsDraft.value.productionplanner.api_key || ''),
        base_url: String(integrationsDraft.value.productionplanner.base_url || DEFAULT_INTEGRATIONS.productionplanner.base_url),
      } : { ...DEFAULT_INTEGRATIONS.productionplanner },
      stockwire_instances: stockwireInstances,
    })
    integrationsDraft.value = {
      ...integrationsDraft.value,
      stockwire_instances: saved.stockwire_instances || [],
    }
    $q.notify({ type: 'positive', message: t('settings.integrations.stockwire.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.stockwire.failedSave') })
  } finally {
    integrationsSaving.value = false
  }
}

const LINK_STATUS_CHIPS = {
  connected: 'ec-chip ec-chip--success',
  key_rejected: 'ec-chip ec-chip--danger',
  unreachable: 'ec-chip ec-chip--danger',
  not_configured: 'ec-chip ec-chip--warning',
}

function partnerLinkBadge(instance) {
  const status = instance.link_status
  return {
    label: t(`settings.integrations.stockwire.link.status.${status}`),
    chipClass: LINK_STATUS_CHIPS[status] || 'ec-chip ec-chip--neutral',
  }
}

function formatLinkTime(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString(displayLocale())
}

// "Both ways" is a shortcut for the two directional permissions below it.
function setSubrentBothWays(instance, value) {
  instance.create_subrent_jobs = !!value
  instance.accept_subrent_jobs = !!value
}

// Probe a saved partner with the server-held key and show the persisted health.
async function checkPartnerLink(instance) {
  const { data } = await api.post(`/api/v1/partner-links/${encodeURIComponent(instance.id)}/check`)
  instance.link_status = data.status
  instance.link_message = data.message
  instance.link_checked_at = data.checked_at
  instance.link_last_ok_at = data.last_ok_at
  return data
}

async function checkAllPartnerLinks() {
  if (!isOnline()) return
  const saved = (integrationsDraft.value.stockwire_instances || []).filter(
    instance => instance.enabled && instance.has_api_key && instance.api_url,
  )
  await Promise.allSettled(saved.map(instance => checkPartnerLink(instance)))
}

function usesSavedStockwireKey(instance) {
  return !!instance.has_api_key && !String(instance.api_key || '').trim() && isOnline()
}

async function testStockwireConnection(instance, instanceId) {
  if (usesSavedStockwireKey(instance)) {
    integrationTesting.value = {
      ...integrationTesting.value,
      stockwireInstances: { ...(integrationTesting.value.stockwireInstances || {}), [instanceId]: true },
    }
    try {
      const data = await checkPartnerLink(instance)
      const message = t(`settings.integrations.stockwire.link.status.${data.status}`)
      integrationTestResults.value = {
        ...integrationTestResults.value,
        stockwireInstances: {
          ...(integrationTestResults.value.stockwireInstances || {}),
          [instanceId]: { ok: data.status === 'connected', message: data.message || message },
        },
      }
      $q.notify({ type: data.status === 'connected' ? 'positive' : 'warning', message: `${instance.name || instanceId}: ${message}` })
    } catch (error) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.stockwire.connectionTestFailed') })
    } finally {
      integrationTesting.value = {
        ...integrationTesting.value,
        stockwireInstances: { ...(integrationTesting.value.stockwireInstances || {}), [instanceId]: false },
      }
    }
    return
  }
  const config = {
    api_url: String(instance.api_url || '').trim() || null,
    api_key: String(instance.api_key || '').trim() || null,
  }
  integrationTesting.value = {
    ...integrationTesting.value,
    stockwireInstances: {
      ...(integrationTesting.value.stockwireInstances || {}),
      [instanceId]: true,
    },
  }
  try {
    const result = await settingsStore.testIntegrationConnection('stockwire', config)
    integrationTestResults.value = {
      ...integrationTestResults.value,
      stockwireInstances: {
        ...(integrationTestResults.value.stockwireInstances || {}),
        [instanceId]: result,
      },
    }
    $q.notify({
      type: result.ok ? 'positive' : 'warning',
      message: t('settings.integrations.connectionTestResult', {
        plugin: 'Stockwire',
        target: ` (${instance.name || instanceId})`,
        message: result.message,
      }),
    })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.stockwire.connectionTestFailed')
    integrationTestResults.value = {
      ...integrationTestResults.value,
      stockwireInstances: {
        ...(integrationTestResults.value.stockwireInstances || {}),
        [instanceId]: { ok: false, message },
      },
    }
    $q.notify({ type: 'negative', message })
  } finally {
    integrationTesting.value = {
      ...integrationTesting.value,
      stockwireInstances: {
        ...(integrationTesting.value.stockwireInstances || {}),
        [instanceId]: false,
      },
    }
  }
}

function stockwireTestResult(instanceId) {
  return integrationTestResults.value.stockwireInstances?.[instanceId] || null
}

function isStockwireTesting(instanceId) {
  return !!integrationTesting.value.stockwireInstances?.[instanceId]
}

const stockwireSearchQuery = ref({})
const stockwireSearchResults = ref({})
const stockwireSearchLoading = ref({})

async function searchStockwireCustomers(instanceId, query) {
  const key = String(instanceId || '').trim()
  if (!key) return
  stockwireSearchLoading.value = { ...stockwireSearchLoading.value, [key]: true }
  try {
    const result = await settingsStore.searchStockwireCustomers(key, query)
    stockwireSearchResults.value = { ...stockwireSearchResults.value, [key]: result }
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.stockwire.searchFailed')
    $q.notify({ type: 'negative', message })
    stockwireSearchResults.value = { ...stockwireSearchResults.value, [key]: { customers: [], count: 0 } }
  } finally {
    stockwireSearchLoading.value = { ...stockwireSearchLoading.value, [key]: false }
  }
}

function integrationResult(plugin, target = 'default') {
  if (plugin === 'eventory') {
    return integrationTestResults.value.eventoryInstances?.[target] || null
  }
  return integrationTestResults.value[plugin] || null
}

function isIntegrationTesting(plugin, target = 'default') {
  if (plugin === 'eventory') {
    return !!integrationTesting.value.eventoryInstances?.[target]
  }
  return !!integrationTesting.value[plugin]
}

function integrationEnabled(plugin, target = 'default') {
  if (plugin === 'eventory') {
    const instance = (integrationsDraft.value.eventory_instances || []).find(i => String(i?.id || '').trim() === String(target || '').trim())
    return !!instance?.enabled
  }
  if (plugin === 'productionplanner') return !!integrationsDraft.value.productionplanner?.enabled
  if (plugin === 'twenty') return !!twentyDraft.value.enabled
  if (plugin === 'stockwire') {
    const instance = (integrationsDraft.value.stockwire_instances || []).find(i => String(i?.id || '').trim() === String(target || '').trim())
    return !!instance?.enabled
  }
  return false
}

function integrationConnectedLabel(plugin) {
  if (plugin === 'productionplanner') return t('settings.integrations.productionplanner.connected')
  if (plugin === 'twenty') return t('settings.integrations.twenty.connected')
  if (plugin === 'stockwire') return t('settings.integrations.stockwire.connected')
  return t('settings.integrations.connected')
}

function integrationFailedLabel(plugin) {
  if (plugin === 'productionplanner') return t('settings.integrations.productionplanner.failed')
  if (plugin === 'twenty') return t('settings.integrations.twenty.failed')
  if (plugin === 'stockwire') return t('settings.integrations.stockwire.failed')
  return t('settings.integrations.failed')
}

function integrationHealth(plugin, target = 'default') {
  let res = integrationResult(plugin, target)
  if (plugin === 'twenty' && twentyTestResult.value) {
    res = { ok: !!twentyTestResult.value.success, message: twentyTestResult.value.message }
  }
  if (res) {
    return {
      ok: res.ok,
      label: res.ok ? integrationConnectedLabel(plugin) : integrationFailedLabel(plugin),
      chipClass: res.ok ? 'ec-chip ec-chip--success' : 'ec-chip ec-chip--danger',
    }
  }
  if (integrationEnabled(plugin, target)) {
    return { ok: null, label: t('settings.integrations.notTested'), chipClass: 'ec-chip ec-chip--warning' }
  }
  return { ok: null, label: t('settings.integrations.disabled'), chipClass: 'ec-chip ec-chip--neutral' }
}

function isEventoryPreviewLoading(instanceId) {
  return !!eventoryPreviewLoading.value[String(instanceId || '').trim()]
}

function isEventorySyncLoading(instanceId) {
  const key = String(instanceId || '').trim()
  if (!key) return false
  if (eventorySyncLoading.value[key]) return true
  const instance = (integrationsDraft.value.eventory_instances || []).find(item => String(item?.id || '').trim() === key)
  return Boolean(instance?.sync_running)
}

function eventoryPreviewResult(instanceId) {
  return eventoryPreviewResults.value[String(instanceId || '').trim()] || null
}

function eventorySyncResult(instanceId) {
  return eventorySyncResults.value[String(instanceId || '').trim()] || null
}

function eventorySyncStamp(instance) {
  const ts = String(instance?.last_sync_at || '').trim()
  if (!ts) return 'never'

  const parsed = new Date(ts)
  const dateText = Number.isNaN(parsed.getTime()) ? ts : parsed.toLocaleString(displayLocale())
  const imported = Number(instance?.last_sync_imported || 0)
  const updated = Number(instance?.last_sync_updated || 0)
  const skipped = Number(instance?.last_sync_skipped || 0)
  const total = Number(instance?.last_sync_total || 0)
  return `${dateText} (${imported} imported, ${updated} updated, ${skipped} skipped, ${total} total)`
}

function eventorySyncProgress(instanceId) {
  const key = String(instanceId || '').trim()
  if (!key) return 0
  const instance = (integrationsDraft.value.eventory_instances || []).find(item => String(item?.id || '').trim() === key)
  if (!instance) return 0

  const current = Math.max(0, Number(instance.sync_progress_current || 0))
  const total = Math.max(0, Number(instance.sync_progress_total || 0))
  const percent = Math.max(0, Math.min(100, Number(instance.sync_progress_percent || 0)))
  if (total > 0) {
    return Math.max(percent, Math.min(100, Math.round((current / total) * 100)))
  }
  return percent
}

function eventorySyncProgressLabel(instanceId) {
  const key = String(instanceId || '').trim()
  const instance = (integrationsDraft.value.eventory_instances || []).find(item => String(item?.id || '').trim() === key)
  if (!instance) return 'Sync in progress...'

  const current = Math.max(0, Number(instance.sync_progress_current || 0))
  const total = Math.max(0, Number(instance.sync_progress_total || 0))
  const percent = eventorySyncProgress(key)
  const message = String(instance.sync_message || '').trim()
  const suffix = total > 0 ? `${current}/${total}` : `${current}`
  if (message) {
    return `${message} (${percent}% • ${suffix})`
  }
  return `Sync in progress (${percent}% • ${suffix})`
}

function stopEventorySyncPolling(instanceId) {
  const key = String(instanceId || '').trim()
  if (!key) return
  const timer = eventorySyncPollTimers.value[key]
  if (timer) {
    clearInterval(timer)
    eventorySyncPollTimers.value = {
      ...eventorySyncPollTimers.value,
      [key]: null,
    }
  }
}

function applyEventorySyncStatus(instanceId, status) {
  const key = String(instanceId || '').trim()
  const currentInstances = integrationsDraft.value.eventory_instances || []
  integrationsDraft.value = {
    ...integrationsDraft.value,
    eventory_instances: currentInstances.map(instance => {
      if (String(instance?.id || '').trim() !== key) return instance
      return {
        ...instance,
        sync_running: Boolean(status?.running),
        sync_started_at: status?.started_at || instance.sync_started_at || null,
        sync_finished_at: status?.finished_at || null,
        sync_progress_current: Math.max(0, Number(status?.progress_current || 0)),
        sync_progress_total: Math.max(0, Number(status?.progress_total || 0)),
        sync_progress_percent: Math.max(0, Math.min(100, Number(status?.progress_percent || 0))),
        sync_message: status?.message || null,
        last_sync_imported: Math.max(0, Number(status?.imported || instance.last_sync_imported || 0)),
        last_sync_updated: Math.max(0, Number(status?.updated || instance.last_sync_updated || 0)),
        last_sync_skipped: Math.max(0, Number(status?.skipped || instance.last_sync_skipped || 0)),
        last_sync_total: Math.max(0, Number(status?.total || instance.last_sync_total || 0)),
        last_sync_at: status?.finished_at || instance.last_sync_at || null,
      }
    }),
  }

  if (!status?.running && status?.message) {
    eventorySyncResults.value = {
      ...eventorySyncResults.value,
      [key]: {
        imported: Math.max(0, Number(status?.imported || 0)),
        updated: Math.max(0, Number(status?.updated || 0)),
        skipped: Math.max(0, Number(status?.skipped || 0)),
        total: Math.max(0, Number(status?.total || 0)),
        message: String(status?.message || '').trim(),
      },
    }
  }
}

async function refreshEventorySyncStatus(instanceId, options = {}) {
  const key = String(instanceId || '').trim()
  if (!key) return

  try {
    const status = await settingsStore.getEventorySyncStatus(key)
    applyEventorySyncStatus(key, status)

    if (!status.running) {
      stopEventorySyncPolling(key)
      eventorySyncLoading.value = {
        ...eventorySyncLoading.value,
        [key]: false,
      }
      if (options.notifyWhenDone) {
        $q.notify({ type: 'positive', message: status.message || t('settings.integrations.syncCompleted') })
      }
    }
  } catch (error) {
    stopEventorySyncPolling(key)
    eventorySyncLoading.value = {
      ...eventorySyncLoading.value,
      [key]: false,
    }
    if (options.notifyErrors !== false) {
      const message = error?.response?.data?.detail || error?.message || t('settings.integrations.failedFetchSyncStatus')
      $q.notify({ type: 'negative', message })
    }
  }
}

function startEventorySyncPolling(instanceId, options = {}) {
  const key = String(instanceId || '').trim()
  if (!key) return
  stopEventorySyncPolling(key)

  refreshEventorySyncStatus(key, { notifyWhenDone: false, notifyErrors: options.notifyErrors !== false })

  const timer = setInterval(() => {
    refreshEventorySyncStatus(key, {
      notifyWhenDone: Boolean(options.notifyWhenDone),
      notifyErrors: options.notifyErrors !== false,
    })
  }, 2000)

  eventorySyncPollTimers.value = {
    ...eventorySyncPollTimers.value,
    [key]: timer,
  }
}

async function saveProductionPlanner() {
  integrationsSaving.value = true
  try {
    const productionplanner = integrationsDraft.value.productionplanner ? {
      enabled: Boolean(integrationsDraft.value.productionplanner.enabled),
      api_key: String(integrationsDraft.value.productionplanner.api_key || ''),
      base_url: String(integrationsDraft.value.productionplanner.base_url || DEFAULT_INTEGRATIONS.productionplanner.base_url),
    } : { ...DEFAULT_INTEGRATIONS.productionplanner }

    const saved = await settingsStore.updateIntegrations({
      eventory_instances: (integrationsDraft.value.eventory_instances || []).map((instance, index) => {
        const { _draftKey, _keyManuallyEdited, ...persistedFields } = instance
        return {
          ...persistedFields,
          id: normalizeEventoryInstanceKey(instance.id) || prefillEventoryInstanceKey(instance.name, index),
          name: String(instance.name || '').trim() || `Eventory ${index + 1}`,
        }
      }),
      productionplanner,
      stockwire_instances: integrationsDraft.value.stockwire_instances || [],
    })
    integrationsDraft.value = {
      eventory_instances: withEventoryDraftMeta((saved.eventory_instances || DEFAULT_INTEGRATIONS.eventory_instances).map(instance => ({ ...instance }))),
      productionplanner: saved.productionplanner || { ...DEFAULT_INTEGRATIONS.productionplanner },
      stockwire_instances: saved.stockwire_instances || [],
    }
    $q.notify({ type: 'positive', message: t('settings.integrations.productionplanner.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.failedSave') })
  } finally {
    integrationsSaving.value = false
  }
}

async function saveIntegrations(options = {}) {
  const silent = Boolean(options?.silent)
  const normalizedInstances = (integrationsDraft.value.eventory_instances || []).map((instance, index) => {
    const { _draftKey, _keyManuallyEdited, ...persistedFields } = instance
    return {
      ...persistedFields,
      id: normalizeEventoryInstanceKey(instance.id) || prefillEventoryInstanceKey(instance.name, index),
      name: String(instance.name || '').trim() || `Eventory ${index + 1}`,
    }
  })

  const productionplanner = integrationsDraft.value.productionplanner ? {
    enabled: Boolean(integrationsDraft.value.productionplanner.enabled),
    api_key: String(integrationsDraft.value.productionplanner.api_key || ''),
    base_url: String(integrationsDraft.value.productionplanner.base_url || DEFAULT_INTEGRATIONS.productionplanner.base_url),
  } : { ...DEFAULT_INTEGRATIONS.productionplanner }

  integrationsSaving.value = true
  try {
    const saved = await settingsStore.updateIntegrations({
      eventory_instances: normalizedInstances.length ? normalizedInstances : [{ ...DEFAULT_INTEGRATIONS.eventory_instances[0] }],
      productionplanner,
      stockwire_instances: integrationsDraft.value.stockwire_instances || [],
    })
    integrationsDraft.value = {
      eventory_instances: withEventoryDraftMeta((saved.eventory_instances || DEFAULT_INTEGRATIONS.eventory_instances).map(instance => ({ ...instance }))),
      productionplanner: saved.productionplanner || { ...DEFAULT_INTEGRATIONS.productionplanner },
      stockwire_instances: saved.stockwire_instances || [],
    }
    if (!silent) {
      $q.notify({ type: 'positive', message: t('settings.integrations.updated') })
    }
    return true
  } catch (error) {
    if (!silent) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.failedSave') })
    }
    return false
  } finally {
    integrationsSaving.value = false
  }
}

function findEventoryInstanceByKey(instanceId) {
  const raw = String(instanceId || '').trim()
  const normalized = normalizeEventoryInstanceKey(raw)
  return (integrationsDraft.value.eventory_instances || []).find((instance) => {
    const candidate = String(instance.id || '').trim()
    return candidate === raw || normalizeEventoryInstanceKey(candidate) === normalized
  }) || null
}

async function ensureEventoryInstancePersisted(instanceId) {
  const instance = findEventoryInstanceByKey(instanceId)
  if (!instance) return normalizeEventoryInstanceKey(instanceId)

  const normalizedKey = normalizeEventoryInstanceKey(instance.id)
  if (!normalizedKey) return ''

  if (String(instance.id || '').trim() !== normalizedKey) {
    instance.id = normalizedKey
  }

  const ok = await saveIntegrations({ silent: true })
  if (!ok) {
    throw new Error('Please save integration settings before previewing or syncing products')
  }

  return normalizedKey
}

async function testIntegration(plugin, config = null, target = 'default') {
  const pluginKey = String(plugin || '').trim().toLowerCase()
  if (!pluginKey) return

  let sourceConfig = config || integrationsDraft.value[pluginKey]
  if (!sourceConfig) return

  if (pluginKey === 'productionplanner' && !sourceConfig.api_url) {
    sourceConfig = {
      ...sourceConfig,
      api_url: sourceConfig.base_url || DEFAULT_INTEGRATIONS.productionplanner.base_url,
    }
  }

  if (pluginKey === 'eventory') {
    integrationTesting.value = {
      ...integrationTesting.value,
      eventoryInstances: {
        ...(integrationTesting.value.eventoryInstances || {}),
        [target]: true,
      },
    }
  } else {
    integrationTesting.value = {
      ...integrationTesting.value,
      [pluginKey]: true,
    }
  }

  try {
    const result = await settingsStore.testIntegrationConnection(pluginKey, sourceConfig)
    if (pluginKey === 'eventory') {
      integrationTestResults.value = {
        ...integrationTestResults.value,
        eventoryInstances: {
          ...(integrationTestResults.value.eventoryInstances || {}),
          [target]: result,
        },
      }
    } else {
      integrationTestResults.value = {
        ...integrationTestResults.value,
        [pluginKey]: result,
      }
    }
    $q.notify({
      type: result.ok ? 'positive' : 'warning',
      message: `${pluginKey}${pluginKey === 'eventory' ? ` (${target})` : ''} test: ${result.message}`,
    })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.connectionTestFailed')
    if (pluginKey === 'eventory') {
      integrationTestResults.value = {
        ...integrationTestResults.value,
        eventoryInstances: {
          ...(integrationTestResults.value.eventoryInstances || {}),
          [target]: { ok: false, message },
        },
      }
    } else {
      integrationTestResults.value = {
        ...integrationTestResults.value,
        [pluginKey]: { ok: false, message },
      }
    }
    $q.notify({ type: 'negative', message })
  } finally {
    if (pluginKey === 'eventory') {
      integrationTesting.value = {
        ...integrationTesting.value,
        eventoryInstances: {
          ...(integrationTesting.value.eventoryInstances || {}),
          [target]: false,
        },
      }
    } else {
      integrationTesting.value = {
        ...integrationTesting.value,
        [pluginKey]: false,
      }
    }
  }
}

async function loadTwentyConfig() {
  try {
    const data = await settingsStore.fetchTwentyConfig()
    if (data) {
      twentyDraft.value = {
        enabled: data.is_active ?? true,
        api_key: '',
        base_url: data.base_url || 'https://api.twenty.com',
        has_api_key: data.has_api_key ?? false,
        sync_interval_minutes: data.sync_interval_minutes ?? 0,
        webhook_secret: '',
        has_webhook_secret: data.has_webhook_secret ?? false,
        webhook_base_url: data.webhook_base_url || '',
        webhook_base_url_is_env: data.webhook_base_url_is_env ?? false,
        default_webhook_base_url: data.default_webhook_base_url || '',
        schema_provisioned: data.schema_provisioned ?? false,
      }
    }
  } catch {
    twentyDraft.value = { enabled: false, api_key: '', base_url: 'https://api.twenty.com', has_api_key: false, sync_interval_minutes: 0, webhook_secret: '', has_webhook_secret: false, webhook_base_url: '', webhook_base_url_is_env: false, default_webhook_base_url: '', schema_provisioned: false }
  }
}

async function loadTwentySyncStatus() {
  try {
    twentySyncStatus.value = await settingsStore.fetchTwentySyncStatus()
  } catch {
    twentySyncStatus.value = null
  }
}

function generateWebhookSecret() {
  const array = new Uint8Array(32)
  crypto.getRandomValues(array)
  const secret = Array.from(array, b => b.toString(16).padStart(2, '0')).join('')
  twentyDraft.value.webhook_secret = secret
}

async function saveTwentyConfig() {
  const payload = {
    base_url: twentyDraft.value.base_url,
    is_active: twentyDraft.value.enabled,
    sync_interval_minutes: twentyDraft.value.sync_interval_minutes ?? 0,
  }
  if (!twentyDraft.value.webhook_base_url_is_env) {
    payload.webhook_base_url = twentyDraft.value.webhook_base_url || null
  }
  if (twentyDraft.value.api_key) {
    payload.api_key = twentyDraft.value.api_key
  } else if (!twentyDraft.value.has_api_key) {
    payload.clear_api_key = true
  }
  if (twentyDraft.value.webhook_secret) {
    payload.webhook_secret = twentyDraft.value.webhook_secret
  } else if (!twentyDraft.value.has_webhook_secret) {
    payload.clear_webhook_secret = true
  }
  try {
    const data = await settingsStore.saveTwentyConfig(payload)
    twentyDraft.value.has_api_key = data?.has_api_key ?? true
    twentyDraft.value.api_key = ''
    twentyDraft.value.has_webhook_secret = data?.has_webhook_secret ?? true
    twentyDraft.value.webhook_secret = ''
    $q.notify({ type: 'positive', message: t('settings.integrations.twenty.saved') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.twenty.saveFailed') })
  }
}

async function testTwentyConnection() {
  twentyTesting.value = true
  twentyTestResult.value = null
  try {
    const existing = await settingsStore.fetchTwentyConfig().catch(() => null)
    if (existing) {
      const updatePayload = { base_url: twentyDraft.value.base_url }
      if (twentyDraft.value.api_key) {
        updatePayload.api_key = twentyDraft.value.api_key
      }
      await settingsStore.saveTwentyConfig(updatePayload)
    } else {
      await settingsStore.saveTwentyConfig({
        api_key: twentyDraft.value.api_key || '',
        base_url: twentyDraft.value.base_url,
      })
    }
    const result = await settingsStore.testTwentyConnection()
    twentyTestResult.value = result
    if (result.success) {
      twentyDraft.value.has_api_key = true
      twentyDraft.value.api_key = ''
    }
    $q.notify({ type: result.success ? 'positive' : 'warning', message: result.message })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.twenty.testFailed')
    twentyTestResult.value = { success: false, message }
    $q.notify({ type: 'negative', message })
  } finally {
    twentyTesting.value = false
  }
}

function watchTwentyJob(jobRef, intervalRef, unsubscribeRef, jobType, { onUpdate, onComplete, onFailed }) {
  const jobId = jobRef.value?.job_id
  if (!jobId) return

  const topic = `twenty.job.${jobId}`
  let lastReceivedAt = Date.now()

  const unsubscribe = subscribeRealtime((event) => {
    if (event?.topic !== topic) return
    lastReceivedAt = Date.now()
    const payload = event?.payload || {}
    jobRef.value = { ...jobRef.value, ...payload }
    if (onUpdate) onUpdate(payload)
    if (payload.status === 'completed') {
      if (intervalRef.value) {
        clearInterval(intervalRef.value)
        intervalRef.value = null
      }
      if (onComplete) onComplete(payload)
    } else if (payload.status === 'failed') {
      if (intervalRef.value) {
        clearInterval(intervalRef.value)
        intervalRef.value = null
      }
      if (onFailed) onFailed(payload)
    }
  })
  unsubscribeRef.value = unsubscribe

  intervalRef.value = setInterval(async () => {
    if (!jobRef.value || !['pending', 'running'].includes(jobRef.value.status)) {
      if (intervalRef.value) {
        clearInterval(intervalRef.value)
        intervalRef.value = null
      }
      return
    }
    // Skip poll if we got a websocket update recently (within 5s)
    if (Date.now() - lastReceivedAt < 5000) return
    try {
      const job = await settingsStore.fetchTwentySyncJob(jobRef.value.job_id)
      jobRef.value = job
      if (job.status === 'completed') {
        clearInterval(intervalRef.value)
        intervalRef.value = null
        if (onComplete) onComplete(job)
      } else if (job.status === 'failed') {
        clearInterval(intervalRef.value)
        intervalRef.value = null
        if (onFailed) onFailed(job)
      }
    } catch (pollError) {
      console.warn('Failed to poll Twenty job', pollError)
    }
  }, 3000)
}

async function triggerTwentySync() {
  twentySyncing.value = true
  twentySyncJob.value = null
  if (twentySyncPollInterval.value) {
    clearInterval(twentySyncPollInterval.value)
    twentySyncPollInterval.value = null
  }
  if (twentySyncUnsubscribe.value) {
    twentySyncUnsubscribe.value()
    twentySyncUnsubscribe.value = null
  }
  try {
    await saveTwentyConfig()
    const startResult = await settingsStore.triggerTwentySync('both')
    twentySyncJob.value = { ...startResult, synced: 0, failed: 0, processed: 0, total: null, stage: null }
    $q.notify({ type: 'info', message: t('settings.integrations.twenty.syncQueued') })

    watchTwentyJob(twentySyncJob, twentySyncPollInterval, twentySyncUnsubscribe, 'sync', {
      onComplete: async (job) => {
        $q.notify({
          type: job.failed > 0 ? 'warning' : 'positive',
          message: t('settings.integrations.twenty.syncComplete', { synced: job.synced, failed: job.failed }),
        })
        await loadTwentySyncStatus()
      },
      onFailed: (job) => {
        $q.notify({ type: 'negative', message: job.error || t('settings.integrations.twenty.syncFailed') })
      },
    })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.twenty.syncFailed') })
  } finally {
    twentySyncing.value = false
  }
}

async function provisionTwentySchema() {
  twentySchemaProvisioning.value = true
  twentySchemaJob.value = null
  if (twentySchemaPollInterval.value) {
    clearInterval(twentySchemaPollInterval.value)
    twentySchemaPollInterval.value = null
  }
  if (twentySchemaUnsubscribe.value) {
    twentySchemaUnsubscribe.value()
    twentySchemaUnsubscribe.value = null
  }
  try {
    await saveTwentyConfig()
    const startResult = await api.post('/api/v1/integrations/twenty/provision-schema')
    twentySchemaJob.value = { ...startResult.data, type: 'provision-schema' }

    watchTwentyJob(twentySchemaJob, twentySchemaPollInterval, twentySchemaUnsubscribe, 'schema', {
      onComplete: (job) => {
        twentyDraft.value.schema_provisioned = true
        const result = job.result || {}
        const total = (result.custom_fields_created?.length || 0) + (result.custom_objects_created?.length || 0) + (result.webhooks_created?.length || 0)
        const errors = result.errors || []
        if (errors.length && total === 0) {
          twentyDraft.value.schema_provisioned = false
          $q.notify({ type: 'negative', message: t('settings.integrations.twenty.schemaProvisionFailed') + ': ' + errors[0] })
        } else {
          const msg = total > 0
            ? t('settings.integrations.twenty.schemaProvisionedSuccess', { count: total })
            : t('settings.integrations.twenty.schemaProvisionedNoop')
          $q.notify({ type: errors.length ? 'warning' : 'positive', message: msg + (errors.length ? ` (${errors.length} errors)` : '') })
        }
      },
      onFailed: (job) => {
        twentyDraft.value.schema_provisioned = false
        $q.notify({ type: 'negative', message: job.error || t('settings.integrations.twenty.schemaProvisionFailed') })
      },
    })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.integrations.twenty.schemaProvisionFailed') })
  } finally {
    twentySchemaProvisioning.value = false
  }
}

async function previewEventoryProducts(instanceId) {
  const key = await ensureEventoryInstancePersisted(instanceId)
  if (!key) return

  eventoryPreviewLoading.value = {
    ...eventoryPreviewLoading.value,
    [key]: true,
  }

  try {
    const result = await settingsStore.previewEventoryProducts(key)
    eventoryPreviewResults.value = {
      ...eventoryPreviewResults.value,
      [key]: result,
    }
    $q.notify({ type: 'positive', message: t('settings.integrations.previewLoaded', { count: result.count }) })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.failedPreviewProducts')
    $q.notify({ type: 'negative', message })
  } finally {
    eventoryPreviewLoading.value = {
      ...eventoryPreviewLoading.value,
      [key]: false,
    }
  }
}

async function syncEventoryProducts(instanceId) {
  const key = await ensureEventoryInstancePersisted(instanceId)
  if (!key) return

  eventorySyncLoading.value = {
    ...eventorySyncLoading.value,
    [key]: true,
  }

  try {
    const result = await settingsStore.syncEventoryProducts(key)

    if (!result.started) {
      eventorySyncLoading.value = {
        ...eventorySyncLoading.value,
        [key]: false,
      }
      await refreshEventorySyncStatus(key, { notifyWhenDone: false })
      $q.notify({ type: 'info', message: result.message || t('settings.integrations.syncAlreadyRunning') })
      return
    }

    startEventorySyncPolling(key, { notifyWhenDone: true, notifyErrors: true })
    $q.notify({ type: 'info', message: result.message || t('settings.integrations.syncStarted') })
  } catch (error) {
    const message = error?.response?.data?.detail || error?.message || t('settings.integrations.failedSyncProducts')
    $q.notify({ type: 'negative', message })
    eventorySyncLoading.value = {
      ...eventorySyncLoading.value,
      [key]: false,
    }
  } finally {
    // loading is cleared by polling when sync completes
  }
}

onMounted(async () => {
  await Promise.allSettled([
    settingsStore.fetchIntegrations(),
    inventoryStore.fetchAll(),
    jobsStore.fetchAll(),
    companiesStore.fetchAll(),
  ])
  integrationsDraft.value = {
    eventory_instances: withEventoryDraftMeta((settingsStore.integrations?.eventory_instances || DEFAULT_INTEGRATIONS.eventory_instances).map(instance => ({ ...instance }))),
    productionplanner: settingsStore.integrations?.productionplanner ? { ...settingsStore.integrations.productionplanner } : { ...DEFAULT_INTEGRATIONS.productionplanner },
    stockwire_instances: (settingsStore.integrations?.stockwire_instances || []).map(instance => ({ ...instance })),
  }
  loadTwentyConfig()
  void checkAllPartnerLinks()
  for (const instance of integrationsDraft.value.stockwire_instances || []) {
    if (instance.catalog_sync_running) startPartnerSyncPolling(instance, false)
  }
  loadTwentySyncStatus()
  for (const instance of integrationsDraft.value.eventory_instances || []) {
    if (instance?.sync_running) {
      const key = String(instance?.id || '').trim()
      if (!key) continue
      eventorySyncLoading.value = {
        ...eventorySyncLoading.value,
        [key]: true,
      }
      startEventorySyncPolling(key, { notifyWhenDone: false, notifyErrors: false })
    }
  }
})

onBeforeUnmount(() => {
  for (const timer of Object.values(eventorySyncPollTimers.value || {})) {
    if (timer) clearInterval(timer)
  }
  if (twentySyncPollInterval.value) {
    clearInterval(twentySyncPollInterval.value)
    twentySyncPollInterval.value = null
  }
  if (twentySchemaPollInterval.value) {
    clearInterval(twentySchemaPollInterval.value)
    twentySchemaPollInterval.value = null
  }
  if (twentySyncUnsubscribe.value) {
    twentySyncUnsubscribe.value()
    twentySyncUnsubscribe.value = null
  }
  if (twentySchemaUnsubscribe.value) {
    twentySchemaUnsubscribe.value()
    twentySchemaUnsubscribe.value = null
  }
})
</script>

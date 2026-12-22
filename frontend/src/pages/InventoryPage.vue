<template>
  <q-page class="q-pa-md ec-page">
    <div class="row items-center q-mb-md">
      <div class="ec-page-title col">{{ t('app.nav.inventory') }}</div>
      <q-btn v-if="authStore.canEdit" class="q-mr-sm" color="secondary" :label="t('inventory.importData')" icon="upload_file" @click="openImportDialog" />
      <q-btn color="primary" :label="t('finance.reload')" icon="refresh" unelevated @click="loadAll" :loading="store.loading" />
    </div>

    <q-banner
      v-if="showCachedOfflineBanner"
      class="bg-warning text-dark rounded-borders q-mb-md"
      dense
    >
      {{ t('inventory.cachedOfflineBanner') }}
    </q-banner>

    <q-tabs v-model="tab" inline-label align="left" class="q-mb-md">
      <q-tab name="overview" icon="dashboard" :label="t('inventory.tabs.overview')" />
      <q-tab name="products" icon="inventory_2" :label="t('inventory.tabs.products')" />
      <q-tab name="rentals" icon="sell" :label="t('inventory.tabs.rentals')" />
      <q-tab name="devices" icon="memory" :label="t('inventory.tabs.devices')" />
      <q-tab name="categories" icon="account_tree" :label="t('inventory.tabs.categories')" />
      <q-tab name="locations" icon="warehouse" :label="t('inventory.tabs.locations')" />
      <q-tab name="map" icon="map" :label="t('inventory.tabs.map')" />
      <q-tab name="map3d" icon="view_in_ar" :label="t('inventory.tabs.map3d')" />
    </q-tabs>

    <q-tab-panels v-model="tab" animated>
      <q-tab-panel name="overview" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <div class="row q-col-gutter-sm">
            <div class="col-12 col-sm-6 col-md-3">
              <div class="ec-metric-label">{{ t('inventory.overview.productsLabel') }}</div>
              <div class="ec-metric-value">{{ inventoryProductCount }}</div>
            </div>
            <div class="col-12 col-sm-6 col-md-3">
              <div class="ec-metric-label">{{ t('inventory.overview.rentalsLabel') }}</div>
              <div class="ec-metric-value">{{ rentalProducts.length }}</div>
            </div>
            <div class="col-12 col-sm-6 col-md-3">
              <div class="ec-metric-label">{{ t('inventory.overview.devicesLabel') }}</div>
              <div class="ec-metric-value">{{ store.devices.length }}</div>
            </div>
            <div class="col-12 col-sm-6 col-md-3">
              <div class="ec-metric-label">{{ t('inventory.overview.categoriesLabel') }}</div>
              <div class="ec-metric-value">{{ categoryOverviewCount }}</div>
            </div>
            <div class="col-12 col-sm-6 col-md-3">
              <div class="ec-metric-label">{{ t('inventory.overview.storageLocationsLabel') }}</div>
              <div class="ec-metric-value">{{ store.zones.length }}</div>
            </div>
            <div class="col-12 col-sm-6 col-md-3">
              <div class="ec-metric-label">{{ t('inventory.overview.maintenancePendingLabel') }}</div>
              <div class="ec-metric-value" :class="overviewMaintenancePendingCount > 0 ? 'ec-text-warning' : ''">{{ overviewMaintenancePendingCount }}</div>
            </div>
            <div class="col-12 col-sm-6 col-md-3">
              <div class="ec-metric-label">{{ t('inventory.overview.mostUsedDeviceLabel') }}</div>
              <div class="ec-metric-value text-body2" style="font-size: 1rem">{{ overviewMostUsedDeviceLabel }}</div>
            </div>
            <div class="col-12 col-sm-6 col-md-3">
              <div class="ec-metric-label">{{ t('inventory.overview.mostUsedProductByDaysLabel') }}</div>
              <div class="ec-metric-value text-body2" style="font-size: 1rem">{{ overviewMostUsedProductByUsageDaysLabel }}</div>
            </div>
          </div>
        </q-card>

        <q-card v-if="store.lowStockItems.length" class="ec-card q-pa-md q-mt-md">
          <div class="row items-center q-mb-sm">
            <div class="text-subtitle1 text-negative">
              <q-icon name="warning" class="q-mr-xs" />
              {{ t('inventory.overview.lowStock') }}
            </div>
            <q-badge color="negative" class="q-ml-sm" :label="store.lowStockItems.length" />
          </div>
          <q-list bordered separator class="rounded-borders">
            <q-item v-for="item in store.lowStockItems" :key="item.product_id">
              <q-item-section>
                <q-item-label>{{ item.name }}</q-item-label>
                <q-item-label caption>
                  {{ item.sku }} · {{ translateProductType(item.product_type, t) }}
                  · {{ t('inventory.overview.currentStock') }}: {{ item.current_count }}
                  · {{ t('inventory.overview.minimumStock') }}: {{ item.min_stock_level }}
                  <span v-if="item.primary_supplier_name"> · {{ item.primary_supplier_name }}</span>
                </q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-badge color="warning" :label="`${item.current_count}/${item.min_stock_level}`" />
              </q-item-section>
            </q-item>
          </q-list>
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="products" class="q-pa-none">
        <div class="row items-center q-mb-sm">
          <q-input v-model="productSearch" dense outlined clearable :placeholder="t('inventory.searchProducts')" class="col">
            <template #prepend><q-icon name="search" /></template>
          </q-input>
          <q-btn-dropdown class="q-ml-sm" color="secondary" icon="download" :label="isPhone ? undefined : t('inventory.exportData')" :aria-label="t('inventory.exportData')" unelevated>
            <q-list dense>
              <q-item clickable v-close-popup @click="exportProducts('csv', 'all')">
                <q-item-section>{{ t('inventory.exportAllCsv') }}</q-item-section>
              </q-item>
              <q-item clickable v-close-popup @click="exportProducts('json', 'all')">
                <q-item-section>{{ t('inventory.exportAllJson') }}</q-item-section>
              </q-item>
              <q-separator />
              <q-item clickable v-close-popup :disable="!selectedProducts.length" @click="exportProducts('csv', 'selected')">
                <q-item-section>{{ t('inventory.exportSelectedCsv') }}</q-item-section>
              </q-item>
              <q-item clickable v-close-popup :disable="!selectedProducts.length" @click="exportProducts('json', 'selected')">
                <q-item-section>{{ t('inventory.exportSelectedJson') }}</q-item-section>
              </q-item>
            </q-list>
          </q-btn-dropdown>
          <q-btn v-if="authStore.canEdit" class="q-ml-sm" color="primary" icon="add" :label="isPhone ? undefined : t('inventory.newProduct')" :aria-label="t('inventory.newProduct')" data-tour="inventory-new" unelevated @click="openCreateProduct" />
        </div>

        <div v-if="selectedProducts.length" class="row items-center q-gutter-sm q-mb-sm">
          <q-badge color="primary" :label="t('inventory.selectedCount', { count: selectedProducts.length })" />
          <q-btn v-if="modulesStore.isOn('labels')" :color="bulkPrintActionColor" :text-color="bulkPrintActionTextColor" icon="print" :label="t('inventory.bulkPrintLabels')" unelevated @click="openBulkPrintLabels('product', selectedProducts)" />
          <q-btn v-if="authStore.canEdit" color="secondary" icon="edit" :label="t('inventory.bulkEdit')" unelevated @click="openBulkEditProducts" />
          <q-btn v-if="authStore.canEdit" color="negative" icon="delete" :label="t('inventory.bulkDelete')" unelevated @click="runBulkDeleteProducts" />
          <q-btn flat :label="t('scan.clear')" @click="selectedProducts = []" />
        </div>

        <div class="row q-col-gutter-sm q-mb-sm">
          <div class="col-12 col-md-3">
            <q-select v-model="productCategoryFilter" :options="productCategoryOptions" :label="t('inventory.category')" outlined dense clearable emit-value map-options />
          </div>
          <div class="col-12 col-md-2">
            <q-select v-model="productTypeFilter" :options="productTypeOptions" :label="t('inventory.type')" outlined dense clearable emit-value map-options />
          </div>
          <div class="col-12 col-md-2">
            <q-select v-model="productBrandFilter" :options="productBrandOptions" :label="t('inventory.brand')" outlined dense clearable emit-value map-options />
          </div>
          <div class="col-12 col-md-2">
            <q-select v-model="productManufacturerFilter" :options="productManufacturerOptions" :label="t('inventory.manufacturer')" outlined dense clearable emit-value map-options />
          </div>
          <div class="col-12 col-md-3">
            <q-select v-model="productOwnerFilter" :options="ownerCrewSearch.options.value" use-input input-debounce="0" @filter="ownerCrewSearch.onFilter" :label="t('inventory.owner')" outlined dense clearable emit-value map-options>
              <template #option="{ itemProps, opt }">
                <q-item v-bind="itemProps">
                  <q-item-section>
                    <q-item-label>{{ opt.label }}</q-item-label>
                    <q-item-label v-if="opt.company" caption>{{ opt.company }}</q-item-label>
                  </q-item-section>
                </q-item>
              </template>
            </q-select>
          </div>
          <div class="col-12 col-md-3">
            <q-select v-model="productSort" :options="productSortOptions" :label="t('inventory.sort')" outlined dense emit-value map-options />
          </div>
        </div>

        <q-table
          :rows="filteredProducts"
          :columns="productColumns"
          row-key="id"
          data-tour="inventory-list"
          selection="multiple"
          v-model:selected="selectedProducts"
          :grid="compactGrid"
          :hide-header="compactGrid"
          flat
          bordered
          :loading="store.loading"
          :pagination="{ 
            rowsPerPage: 200
            }"
          :rows-per-page-options="[10, 25, 50, 100, 200, 0]"
          :no-data-label="t('inventory.noProducts')"
          class="ec-card inventory-products-table"
          @row-dblclick="(evt, row) => openProductInfo(row)"
        >
          <template #body-cell-sku="props">
            <q-td :props="props">
              <div class="inventory-cell-ellipsis" :title="props.row.sku || ''">{{ props.row.sku || '—' }}</div>
            </q-td>
          </template>
          <template #body-cell-category="props">
            <q-td :props="props">
              <div class="inventory-cell-ellipsis" :title="translatePrefillCategoryLine(props.row.category, t)">{{ translatePrefillCategoryLine(props.row.category, t) || '—' }}</div>
            </q-td>
          </template>
          <template #body-cell-product_type="props">
            <q-td :props="props">
              <div class="inventory-cell-ellipsis">{{ translateProductType(props.row.product_type, t) }}</div>
            </q-td>
          </template>
          <template #body-cell-brand="props">
            <q-td :props="props">
              <a
                v-if="getBrandLink(props.row.brand)"
                :href="getBrandLink(props.row.brand)"
                target="_blank"
                rel="noopener noreferrer"
                class="text-primary"
              >
                {{ props.row.brand || '—' }}
              </a>
              <span v-else>{{ props.row.brand || '—' }}</span>
            </q-td>
          </template>
          <template #body-cell-manufacturer="props">
            <q-td :props="props">
              <a
                v-if="getManufacturerLink(props.row.manufacturer)"
                :href="getManufacturerLink(props.row.manufacturer)"
                target="_blank"
                rel="noopener noreferrer"
                class="text-primary"
              >
                {{ props.row.manufacturer || '—' }}
              </a>
              <span v-else>{{ props.row.manufacturer || '—' }}</span>
            </q-td>
          </template>
          <template #body-cell-owner="props">
            <q-td :props="props">
              <span v-if="props.row.owner">{{ props.row.owner.name }}</span>
              <span v-else class="text-grey-6">—</span>
            </q-td>
          </template>
          <template #body-cell-availability_now="props">
            <q-td :props="props">
              <q-badge
                :color="productAvailableNow(props.row.id) > 0 ? 'positive' : 'negative'"
                text-color="white"
                :label="t('inventory.availableCount', { count: productAvailableNow(props.row.id) })"
              />
            </q-td>
          </template>
          <template #body-cell-daily_rate="props">
            <q-td :props="props" class="text-right">{{ formatMoney(props.value) }}</q-td>
          </template>
          <template #body-cell-actions="props">
            <q-td :props="props" auto-width>
              <q-btn v-if="authStore.canEdit && !isBulkProduct(props.row)" flat dense round icon="add_box" :aria-label="t('receiving.addDevice')" color="positive" class="q-mr-xs" @click="openQuickCreateDevices(props.row)" />
              <q-btn flat dense round icon="info" :aria-label="t('app.actions.info')" :color="infoActionColor" class="q-mr-xs inventory-action-contrast" @click="openProductInfo(props.row)" />
              <q-btn flat dense round icon="calendar_month" :aria-label="t('inventory.columnAvailability')" :color="calendarActionColor" class="q-mr-xs inventory-action-contrast" @click="openProductAvailabilityCalendar(props.row)" />
              <MoveToSiteButton v-if="!isRentalProductRow(props.row)" flat dense color="primary" class="q-mr-xs" :product-id="props.row.id" />
              <q-btn v-if="authStore.canEdit" flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="openEditProduct(props.row)" />
              <q-btn v-if="authStore.canEdit" flat dense round icon="content_copy" :aria-label="t('inventory.clone')" color="grey-8" class="q-ml-xs" :loading="cloningId === props.row.id" @click="duplicateProduct(props.row)">
                <q-tooltip>{{ t('inventory.clone') }}</q-tooltip>
              </q-btn>
              <q-btn flat dense round icon="description" :aria-label="t('reports.export')" color="secondary" @click="productExportTarget = props.row; productExportDialogOpen = true" />
            </q-td>
          </template>
          <template #item="props">
            <div class="q-pa-xs col-12">
              <q-card flat bordered>
                <q-card-section class="q-pb-sm">
                  <div class="row items-center no-wrap">
                    <q-checkbox v-model="props.selected" dense class="q-mr-sm" />
                    <div class="col ellipsis">
                      <div class="text-subtitle2">{{ props.row.sku }} · {{ props.row.name }}</div>
                      <div class="text-caption text-grey-7">{{ props.row.brand || t('inventory.noBrand') }} · {{ props.row.manufacturer || t('inventory.noManufacturer') }}</div>
                    </div>
                  </div>
                </q-card-section>
                <q-card-section class="q-pt-none q-pb-sm">
                  <div class="row q-col-gutter-xs">
                    <div class="col-6"><q-badge :color="productAvailableNow(props.row.id) > 0 ? 'positive' : 'negative'" text-color="white" :label="t('inventory.availableLabelCount', { count: productAvailableNow(props.row.id) })" /></div>
                    <div class="col-6"><q-badge color="grey-8" text-color="white" :label="t('inventory.inStoreLabelCount', { count: productCounts(props.row).inStore })" /></div>
                    <div class="col-6"><q-badge color="info" text-color="white" :label="t('inventory.onSiteLabelCount', { count: productCounts(props.row).onSite })" /></div>
                    <div class="col-6"><q-badge color="negative" text-color="white" :label="t('inventory.damagedLabelCount', { count: props.row.damaged_devices || 0 })" /></div>
                    <div class="col-6"><q-badge color="primary" text-color="white" :label="t('inventory.totalLabelCount', { count: productCounts(props.row).total })" /></div>
                  </div>
                </q-card-section>
                <q-card-actions align="right">
                  <q-btn v-if="authStore.canEdit && !isBulkProduct(props.row)" flat dense icon="add_box" :aria-label="t('receiving.addDevice')" color="positive" @click="openQuickCreateDevices(props.row)" />
                  <q-btn flat dense icon="info" :aria-label="t('app.actions.info')" :color="infoActionColor" class="inventory-action-contrast" @click="openProductInfo(props.row)" />
                  <q-btn flat dense icon="calendar_month" :aria-label="t('inventory.columnAvailability')" :color="calendarActionColor" class="inventory-action-contrast" @click="openProductAvailabilityCalendar(props.row)" />
                  <MoveToSiteButton v-if="!isRentalProductRow(props.row)" flat dense color="primary" :product-id="props.row.id" />
                  <q-btn v-if="authStore.canEdit" flat dense icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="openEditProduct(props.row)" />
                  <q-btn v-if="authStore.canEdit" flat dense icon="content_copy" :aria-label="t('inventory.clone')" color="grey-8" @click="duplicateProduct(props.row)">
                    <q-tooltip>{{ t('inventory.clone') }}</q-tooltip>
                  </q-btn>
                </q-card-actions>
              </q-card>
            </div>
          </template>
        </q-table>
      </q-tab-panel>

      <q-tab-panel name="rentals" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <div class="row items-center q-mb-sm">
            <div class="text-subtitle2 col">{{ t('inventory.rentalProducts') }}</div>
            <q-btn color="primary" icon="add" :label="t('inventory.newRentalProduct')" unelevated @click="openCreateRentalProduct" />
          </div>
          <div class="text-caption text-grey-7 q-mb-sm">{{ t('inventory.rentalProductsHint') }}</div>

          <div class="row items-center q-mb-sm">
            <div class="text-subtitle2 col">{{ t('inventory.rentalShortagesTitle') }}</div>
            <q-badge v-if="rentalShortages.length" color="negative" :label="rentalShortages.length" />
          </div>
          <q-banner v-if="rentalShortagesError" dense class="bg-negative text-white rounded-borders q-mb-sm">
            {{ rentalShortagesError }}
          </q-banner>
          <div v-if="rentalShortagesLoading" class="row justify-center q-pa-md">
            <q-spinner color="primary" size="24px" />
          </div>
          <div v-else-if="!rentalShortages.length && !rentalShortagesError" class="text-caption text-grey-7 q-mb-md">
            {{ t('inventory.noRentalShortages') }}
          </div>
          <q-card
            v-for="shortage in rentalShortages"
            :key="`${shortage.job_id}:${shortage.product_id}`"
            flat
            bordered
            class="q-mb-sm"
          >
            <q-card-section class="q-pb-sm">
              <div class="row items-center q-col-gutter-sm">
                <div class="col">
                  <q-btn
                    flat
                    dense
                    no-caps
                    color="primary"
                    :label="shortage.job_code"
                    :to="`/jobs/${shortage.job_id}`"
                  />
                </div>
                <div class="col-auto">
                  <q-badge color="negative" :label="t('inventory.shortageQuantity', { quantity: shortage.shortage_quantity })" />
                </div>
              </div>
              <div class="text-body2">{{ shortage.sku }} · {{ shortage.name }}</div>
              <div class="text-caption text-grey-7">
                {{ t('inventory.shortageQuantities', {
                  required: shortage.required_quantity,
                  available: shortage.available_quantity,
                  start: shortage.buffered_start_date,
                  end: shortage.buffered_end_date,
                }) }}
              </div>
            </q-card-section>
            <ShortageSiteHints :hints="shortage.other_sites" />
            <q-card-section
              v-if="subrentalPartners(shortage.product_id).length"
              class="q-pt-none"
            >
              <div class="text-caption text-grey-7 q-mb-xs">{{ t('inventory.subrentalPartners') }}</div>
              <div class="row q-gutter-sm">
                <q-btn
                  v-for="partner in subrentalPartners(shortage.product_id)"
                  :key="partner.id"
                  color="primary"
                  dense
                  no-caps
                  unelevated
                  icon="send"
                  :label="t('inventory.requestSubrental', { partner: partner.name })"
                  :loading="subrentalSendingKey === `${shortage.job_id}:${shortage.product_id}:${partner.id}`"
                  :disable="!!subrentalSendingKey"
                  @click="requestSubrental(shortage, partner)"
                />
              </div>
              <div class="q-mt-xs">
                <div
                  v-for="partner in subrentalPartners(shortage.product_id)"
                  :key="`avail-${partner.id}`"
                  class="text-caption"
                  :class="partnerAvailabilityFor(shortage, partner) != null && partnerAvailabilityFor(shortage, partner) < shortage.shortage_quantity ? 'text-negative' : 'text-grey-7'"
                >
                  <template v-if="partnerAvailabilityFor(shortage, partner) != null">
                    {{ partner.name }}: {{ t('inventory.partnerAvailable', { count: partnerAvailabilityFor(shortage, partner) }) }}
                  </template>
                </div>
              </div>
            </q-card-section>
            <q-card-section v-if="shortage.eventory_suggestions.length" class="q-pt-none">
              <div class="text-caption text-grey-7 q-mb-xs">{{ t('inventory.eventorySuggestions') }}</div>
              <div
                v-for="suggestion in shortage.eventory_suggestions"
                :key="suggestion.product_id"
                class="row items-center q-col-gutter-sm q-mb-xs"
              >
                <div class="col">
                  <div class="text-body2">{{ suggestion.sku }} · {{ suggestion.name }}</div>
                  <div class="text-caption text-grey-7">
                    {{ suggestion.category }} · {{ t('inventory.eventoryAvailableQuantity', { quantity: suggestion.available_quantity }) }}
                  </div>
                </div>
                <div class="col-auto">
                  <q-btn
                    color="secondary"
                    dense
                    no-caps
                    unelevated
                    icon="add"
                    :label="t('inventory.addSuggestionToJob')"
                    :loading="suggestionAddingKey === `${shortage.job_id}:${suggestion.product_id}`"
                    :disable="!!suggestionAddingKey"
                    @click="addEventorySuggestion(shortage, suggestion)"
                  />
                </div>
              </div>
            </q-card-section>
          </q-card>

          <div class="row q-col-gutter-sm q-mb-sm">
            <div class="col-12 col-md-4">
              <q-input v-model="rentalProductSearch" dense outlined clearable :placeholder="t('inventory.searchRentalProducts')">
                <template #prepend><q-icon name="search" /></template>
              </q-input>
            </div>
            <div class="col-12 col-md-3">
              <q-select
                v-model="rentalProductSupplierFilter"
                :options="rentalSupplierOptions"
                :label="t('jobs.noSupplier')"
                outlined
                dense
                clearable
                emit-value
                map-options
              />
            </div>
            <div class="col-12 col-sm-6 col-md-3">
              <q-select
                v-model="rentalProductCategoryFilter"
                :options="rentalCategoryOptions"
                :label="t('inventory.category')"
                outlined
                dense
                clearable
                emit-value
                map-options
              />
            </div>
            <div class="col-12 col-md-2">
              <q-select
                v-model="rentalProductSyncFilter"
                :options="rentalSyncFilterOptions"
                :label="t('inventory.sync')"
                outlined
                dense
                emit-value
                map-options
              />
            </div>
            <div class="col-12 col-md-3">
              <q-select
                v-model="rentalProductSort"
                :options="rentalProductSortOptions"
                :label="t('inventory.sort')"
                outlined
                dense
                emit-value
                map-options
              />
            </div>
          </div>

          <q-table
            :rows="filteredRentalProducts"
            :columns="rentalProductColumns"
            row-key="id"
            flat
            bordered
            dense
            :grid="compactGrid"
            :hide-header="compactGrid"
            :pagination="{ rowsPerPage: 50 }"
            :rows-per-page-options="[10, 25, 50, 100, 200]"
            :no-data-label="t('inventory.noRentalProducts')"
          >
            <template #body-cell-eventory_available_qty="props">
              <q-td :props="props" class="text-right">
                {{ Math.max(0, Number(props.row.eventory_available_qty || 0)) }}
              </q-td>
            </template>
            <template #body-cell-external_reference="props">
              <q-td :props="props">
                <q-badge
                  v-if="isSyncedEventoryProduct(props.row)"
                  color="info"
                  text-color="white"
                  :label="`Synced: ${eventoryInstanceLabelById(props.row.external_reference)}`"
                />
                <span v-else class="text-grey-6">{{ t('home.manual') }}</span>
              </q-td>
            </template>
            <template #body-cell-rental_price="props">
              <q-td :props="props" class="text-right">{{ formatMoney(props.value) }}</q-td>
            </template>
            <template #body-cell-daily_rate="props">
              <q-td :props="props" class="text-right">{{ formatMoney(props.value) }}</q-td>
            </template>
            <template #body-cell-category="props">
              <q-td :props="props">{{ translatePrefillCategoryLine(props.value, t) || '—' }}</q-td>
            </template>
            <template #body-cell-actions="props">
              <q-td :props="props" auto-width>
                <q-btn flat dense round icon="info" :aria-label="t('app.actions.info')" :color="infoActionColor" class="q-mr-xs inventory-action-contrast" @click="openRentalProductInfo(props.row)" />
                <q-btn v-if="authStore.canEdit" flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="openEditRentalProduct(props.row)" />
              </q-td>
            </template>
            <template #item="props">
              <div class="q-pa-xs col-12">
                <q-card flat bordered>
                  <q-card-section class="q-pb-sm">
                    <div class="text-subtitle2">{{ props.row.sku }} · {{ props.row.name }}</div>
                    <div class="text-caption text-grey-7">
                      {{ translatePrefillCategoryLine(props.row.category, t) || '—' }}
                      <span v-if="props.row.supplier_name"> · {{ props.row.supplier_name }}</span>
                    </div>
                  </q-card-section>
                  <q-card-section class="q-pt-none q-pb-sm">
                    <div class="row q-col-gutter-xs">
                      <div class="col-auto">
                        <q-badge color="teal-7" text-color="white" :label="`${t('inventory.columnQty')}: ${Math.max(0, Number(props.row.eventory_available_qty || 0))}`" />
                      </div>
                      <div v-if="authStore.canSeeFinances && props.row.rental_price != null" class="col-auto">
                        <q-badge color="grey-8" text-color="white" :label="`${t('inventory.columnSupplierPrice')}: ${formatMoney(props.row.rental_price)}`" />
                      </div>
                      <div v-if="authStore.canSeeFinances && props.row.daily_rate != null" class="col-auto">
                        <q-badge color="primary" text-color="white" :label="`${t('inventory.columnClientPrice')}: ${formatMoney(props.row.daily_rate)}`" />
                      </div>
                      <div class="col-auto">
                        <q-badge
                          v-if="isSyncedEventoryProduct(props.row)"
                          color="info"
                          text-color="white"
                          :label="t('inventory.linkedEventoryInstance', { instance: eventoryInstanceLabelById(props.row.external_reference) })"
                        />
                        <q-badge v-else color="grey-6" text-color="white" :label="t('home.manual')" />
                      </div>
                    </div>
                  </q-card-section>
                  <q-card-actions align="right">
                    <q-btn flat dense icon="info" :color="infoActionColor" class="inventory-action-contrast" :aria-label="t('inventory.openRentalProductInfo')" @click="openRentalProductInfo(props.row)" />
                    <q-btn v-if="authStore.canEdit" flat dense icon="edit" color="primary" :aria-label="t('inventory.editRentalProduct')" @click="openEditRentalProduct(props.row)" />
                  </q-card-actions>
                </q-card>
              </div>
            </template>
          </q-table>
        </q-card>
      </q-tab-panel>

      

      <q-tab-panel name="devices" class="q-pa-none">
        <div class="row items-center q-mb-sm">
          <q-input v-model="deviceSearch" dense outlined clearable :placeholder="t('inventory.searchDevices')" class="col">
            <template #prepend><q-icon name="search" /></template>
          </q-input>
          <q-btn-dropdown class="q-ml-sm" color="secondary" icon="download" :label="t('inventory.exportData')" unelevated>
            <q-list dense>
              <q-item clickable v-close-popup @click="exportDevices('csv', 'all')">
                <q-item-section>{{ t('inventory.exportAllCsv') }}</q-item-section>
              </q-item>
              <q-item clickable v-close-popup @click="exportDevices('json', 'all')">
                <q-item-section>{{ t('inventory.exportAllJson') }}</q-item-section>
              </q-item>
              <q-separator />
              <q-item clickable v-close-popup :disable="!selectedDevices.length" @click="exportDevices('csv', 'selected')">
                <q-item-section>{{ t('inventory.exportSelectedCsv') }}</q-item-section>
              </q-item>
              <q-item clickable v-close-popup :disable="!selectedDevices.length" @click="exportDevices('json', 'selected')">
                <q-item-section>{{ t('inventory.exportSelectedJson') }}</q-item-section>
              </q-item>
            </q-list>
          </q-btn-dropdown>
          <q-btn class="q-ml-sm" color="primary" icon="add" :label="t('inventory.newDevice')" unelevated @click="openCreateDevice" />
        </div>
        <div v-if="deviceZoneFilter" class="row items-center q-mb-sm">
          <q-chip removable icon="filter_list" color="primary" text-color="white" @remove="deviceZoneFilter = null">
            {{ t('inventory.filteringByZone') }}: {{ deviceZoneFilter.length }} {{ deviceZoneFilter.length === 1 ? t('inventory.zoneCount') : t('inventory.zoneCountPlural') }}
          </q-chip>
        </div>

        <div class="row q-col-gutter-sm q-mb-sm">
          <div class="col-12 col-md-3">
            <q-select v-model="deviceProductFilter" :options="deviceProductOptions" :label="t('inventory.columnProduct')" outlined dense clearable emit-value map-options />
          </div>
          <div class="col-12 col-md-3">
            <q-select v-model="deviceStatusFilter" :options="statusOptions" :label="t('inventory.columnStatus')" outlined dense clearable emit-value map-options />
          </div>
          <div class="col-12 col-md-3">
            <q-select v-model="deviceConditionFilter" :options="conditionOptions" :label="t('inventory.columnCondition')" outlined dense clearable emit-value map-options />
          </div>
          <div class="col-12 col-md-3">
            <q-select v-model="deviceLocationFilter" :options="locationSelectOptions" :label="t('inventory.columnLocation')" outlined dense clearable clear-value="undefined" emit-value map-options />
          </div>
          <div class="col-12 col-md-3">
            <q-select
              v-model="deviceOwnerFilter"
              :options="ownerCrewSearch.options.value" use-input input-debounce="0" @filter="ownerCrewSearch.onFilter"
              :label="t('inventory.owner')" outlined dense clearable emit-value map-options
            >
              <template #option="{ itemProps, opt }">
                <q-item v-bind="itemProps">
                  <q-item-section>
                    <q-item-label>{{ opt.label }}</q-item-label>
                    <q-item-label v-if="opt.company" caption>{{ opt.company }}</q-item-label>
                  </q-item-section>
                </q-item>
              </template>
            </q-select>
          </div>
        </div>

        <div v-if="selectedDevices.length" class="row items-center q-gutter-sm q-mb-sm">
          <q-badge color="primary" :label="t('inventory.selectedCount', { count: selectedDevices.length })" />
          <q-btn v-if="modulesStore.isOn('labels')" :color="bulkPrintActionColor" :text-color="bulkPrintActionTextColor" icon="print" :label="t('inventory.bulkPrintLabels')" unelevated @click="openBulkPrintLabels('device', selectedDevices)" />
          <q-btn v-if="authStore.canEdit" color="secondary" icon="edit" :label="t('inventory.bulkEdit')" unelevated @click="openBulkEditDevices" />
          <q-btn v-if="authStore.canEdit" color="negative" icon="delete" :label="t('inventory.bulkDelete')" unelevated @click="runBulkDeleteDevices" />
          <q-btn flat :label="t('scan.clear')" @click="selectedDevices = []" />
        </div>

        <q-table
          :rows="filteredDevices"
          :columns="deviceColumns"
          row-key="id"
          selection="multiple"
          v-model:selected="selectedDevices"
          :grid="compactGrid"
          :hide-header="compactGrid"
          flat
          bordered
          :loading="store.loading"
          :pagination="{ rowsPerPage: 50 }"
          :rows-per-page-options="[10, 25, 50, 100, 200]"
          :no-data-label="t('inventory.noDevices')"
          class="ec-card"
          @row-dblclick="(evt, row) => { deviceInfoTarget = row; deviceInfoDialogOpen = true }"
        >
          <template #body-cell-status="props">
            <q-td :props="props"><q-badge :label="statusLabel(props.value)" :color="deviceStatusColor(props.value)" /></q-td>
          </template>
          <template #body-cell-condition="props">
            <q-td :props="props"><q-badge :label="conditionLabel(props.value)" :color="conditionColor(props.value)" /></q-td>
          </template>
          <template #body-cell-current_job_code="props">
            <q-td :props="props">
              <q-badge v-if="props.row.current_job_code" color="info" text-color="white" :label="props.row.current_job_code" />
              <span v-else class="text-grey-6">-</span>
            </q-td>
          </template>
          <template #body-cell-owner="props">
            <q-td :props="props">
              <template v-if="props.row.effective_owner">
                <q-badge color="deep-purple" text-color="white" :label="props.row.effective_owner.name">
                  <q-tooltip v-if="props.row.owner_source === 'product'">{{ t('inventory.ownerInheritedFromProduct') }}</q-tooltip>
                  <q-tooltip v-else-if="props.row.owner_source === 'device'">{{ t('inventory.ownerSetOnDevice') }}</q-tooltip>
                </q-badge>
              </template>
              <span v-else class="text-grey-6">-</span>
            </q-td>
          </template>
          <template #body-cell-location_zone_id="props">
            <q-td :props="props">{{ props.row.case_asset_tag ? t('inventory.infoDialogs.caseLocation', { assetTag: props.row.case_asset_tag }) : (zonePathById(props.value) || t('inventory.infoDialogs.unassigned')) }}</q-td>
          </template>
          <template #body-cell-actions="props">
            <q-td :props="props" auto-width>
              <q-btn flat dense round icon="info" :aria-label="t('app.actions.info')" :color="infoActionColor" class="q-mr-xs inventory-action-contrast" @click="deviceInfoTarget = props.row; deviceInfoDialogOpen = true" />
              <q-btn v-if="authStore.canEdit" flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="openEditDevice(props.row)" />
              <q-btn flat dense round icon="description" :aria-label="t('reports.export')" color="secondary" @click="deviceExportTarget = props.row; deviceExportDialogOpen = true" />
            </q-td>
          </template>
          <template #item="props">
            <div class="q-pa-xs col-12">
              <q-card flat bordered>
                <q-card-section class="q-pb-sm">
                  <div class="row items-center no-wrap">
                    <q-checkbox v-model="props.selected" dense class="q-mr-sm" />
                    <div class="col ellipsis">
                      <div class="text-subtitle2">{{ props.row.asset_tag }}</div>
                      <div class="text-caption text-grey-7">{{ store.products.find(item => item.id === props.row.product_id)?.name || `Product #${props.row.product_id}` }}</div>
                    </div>
                  </div>
                </q-card-section>
                <q-card-section class="q-pt-none q-pb-sm">
                  <div class="row q-col-gutter-xs">
                    <div class="col-6"><q-badge :color="deviceStatusColor(props.row.status)" :label="statusLabel(props.row.status)" /></div>
                    <div class="col-6"><q-badge color="grey-7" :label="conditionLabel(props.row.condition)" /></div>
                    <div class="col-12" v-if="props.row.serial_number"><div class="text-caption">{{ t('inventory.infoDialogs.serialNumber') }}: {{ props.row.serial_number }}</div></div>
                    <div class="col-12" v-if="props.row.current_job_code"><div class="text-caption">{{ t('inventory.infoDialogs.currentJob') }}: {{ props.row.current_job_code }}</div></div>
                    <div class="col-12"><div class="text-caption">{{ t('inventory.infoDialogs.location') }}: {{ props.row.case_asset_tag ? t('inventory.infoDialogs.caseLocation', { assetTag: props.row.case_asset_tag }) : (zonePathById(props.row.location_zone_id) || t('inventory.infoDialogs.unassigned')) }}</div></div>
                  </div>
                </q-card-section>
                <q-card-actions align="right">
                  <q-btn flat dense icon="info" :aria-label="t('app.actions.info')" :color="infoActionColor" class="inventory-action-contrast" @click="deviceInfoTarget = props.row; deviceInfoDialogOpen = true" />
                  <q-btn v-if="authStore.canEdit" flat dense icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click="openEditDevice(props.row)" />
                </q-card-actions>
              </q-card>
            </div>
          </template>
        </q-table>
      </q-tab-panel>

      <q-tab-panel name="categories" class="q-pa-none">
        <div class="row items-center q-mb-sm">
          <q-btn v-if="authStore.canEdit" color="primary" icon="add" :label="t('inventory.newCategory')" unelevated @click="openCreateCategory" />
          <q-btn v-if="authStore.canEdit" class="q-ml-sm" color="secondary" icon="playlist_add" :label="t('settings.inventory.resetCategoryDefaults')" @click="prefillCategories" />
        </div>

        <q-card class="ec-card q-pa-md">
          <div class="text-subtitle1 q-mb-sm">{{ t('inventory.categoryTree') }}</div>
          <div class="q-pa-sm q-mb-sm bg-grey-2 text-dark rounded-borders text-caption" @dragover.prevent @drop="onCategoryDropToRoot">
            {{ t('inventory.dropCategoryToRoot') }}
          </div>
          <q-tree :nodes="categoryTreeNodes" node-key="id" label-key="label" children-key="children" default-expand-all :no-nodes-label="t('inventory.noCategoriesYet')">
            <template #default-header="prop">
              <div
                class="row items-center no-wrap full-width"
                :draggable="authStore.canEdit ? 'true' : 'false'"
                @dragstart="onCategoryDragStart(prop.node)"
                @dragend="onCategoryDragEnd"
                @dragover.prevent
                @drop="onCategoryDropOnRow(prop.node)"
              >
                <q-icon name="drag_indicator" size="16px" class="q-mr-xs text-grey-6" />
                <div class="col ellipsis">{{ prop.node.label }}</div>
                <q-badge
                  size="sm"
                  class="q-mr-xs"
                  :color="prop.node.is_active ? 'positive' : 'grey'"
                  :label="prop.node.is_active ? t('settings.auth.active') : t('settings.auth.inactive')"
                />
                <template v-if="authStore.canEdit">
                <q-btn flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" class="q-mr-xs" @click.stop="openEditCategory(prop.node)" />
                <q-btn flat dense round icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click.stop="confirmDeleteCategory(prop.node)" />
                </template>
              </div>
            </template>
          </q-tree>
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="locations" class="q-pa-none">
        <div class="row items-center q-mb-sm">
          <q-btn v-if="authStore.canEdit" color="primary" icon="add" :label="t('inventory.newLocation')" unelevated @click="openCreateLocation" />
        </div>
        <div v-if="selectedLocationIds.length" class="row items-center q-gutter-sm q-mb-sm">
          <q-badge color="primary" :label="t('inventory.selectedCount', { count: selectedLocationIds.length })" />
          <q-btn v-if="authStore.canEdit" color="secondary" icon="edit" :label="t('inventory.bulkEditZones')" unelevated @click="openBulkEditFromTree" />
          <q-btn
            v-if="authStore.canEdit && selectedLocationIds.length >= 1 && selectedLocationZones.every(z => z.zone_type === 'rack' || z.zone_type === 'shelf')"
            color="secondary" icon="auto_awesome" :label="t('inventory.generateShelves')" unelevated @click="openGenerateShelvesFromTree"
          />
          <q-btn v-if="modulesStore.isOn('labels')" :color="bulkPrintActionColor" :text-color="bulkPrintActionTextColor" icon="print" :label="t('inventory.bulkPrintLabels')" unelevated @click="openBulkPrintLabels('location', selectedLocationIds)" />
          <q-btn v-if="authStore.canEdit" color="negative" icon="delete" :label="t('inventory.bulkDelete')" unelevated @click="bulkDeleteDialogOpen = true" />
          <q-btn flat :label="t('scan.clear')" @click="selectedLocationIds = []" />
        </div>
        <q-card class="ec-card q-pa-md">
          <div class="text-subtitle1 q-mb-sm">{{ t('inventory.storageTree') }}</div>
          <div class="q-pa-sm q-mb-sm bg-grey-2 text-dark rounded-borders text-caption" @dragover.prevent @drop="onLocationDropToRoot">
            {{ t('inventory.dropLocationToRoot') }}
          </div>
          <q-tree
            :nodes="locationTreeNodes"
            node-key="id"
            label-key="label"
            children-key="children"
            default-expand-all
            :no-nodes-label="t('inventory.noLocationsYet')"
            tick-strategy="strict"
            v-model:ticked="selectedLocationIds"
          >
            <template #default-header="prop">
              <div
                class="row items-center no-wrap full-width"
                :draggable="authStore.canEdit ? 'true' : 'false'"
                @dragstart="onLocationDragStart(prop.node)"
                @dragend="onLocationDragEnd"
                @dragover.prevent
                @drop="onLocationDropOnRow(prop.node)"
              >
                <q-icon name="drag_indicator" size="16px" class="q-mr-xs text-grey-6" />
                <div class="col ellipsis">
                  {{ prop.node.name }}
                  <span class="text-caption text-grey-7">({{ prop.node.code }})</span>
                </div>
                <q-badge size="sm" class="q-mr-xs" color="primary" :label="zoneTypeLabel(prop.node.zone_type)" />
                <q-badge
                  size="sm"
                  class="q-mr-xs"
                  :color="prop.node.is_active ? 'positive' : 'grey'"
                  :label="prop.node.is_active ? t('app.general.active') : t('app.general.inactive')"
                />
                <q-btn v-if="authStore.canEdit" flat dense round icon="playlist_add" :aria-label="tr('inventory.bulkCreateSubzones.addButton', 'Add multiple subzones')" class="q-mr-xs inventory-action-contrast" @click.stop="openBulkCreateSubzones(prop.node)">
                  <q-tooltip>{{ tr('inventory.bulkCreateSubzones.addButton', 'Add multiple subzones') }}</q-tooltip>
                </q-btn>
                <q-btn flat dense round icon="select_all" :aria-label="tr('inventory.selectNodeAndChildren', 'Select node and children')" class="q-mr-xs inventory-action-contrast" @click.stop="selectNodeAndChildren(prop.node)">
                  <q-tooltip>{{ tr('inventory.selectNodeAndChildren', 'Select node and children') }}</q-tooltip>
                </q-btn>
                <q-btn v-if="authStore.canEdit" flat dense round icon="edit" :aria-label="t('app.actions.edit')" color="primary" @click.stop="openEditLocation(prop.node)" />
              </div>
            </template>
          </q-tree>
        </q-card>
      </q-tab-panel>

      <q-tab-panel name="map3d" class="q-pa-none">
        <Warehouse3DTab @open-zone="openZoneById" @open-product="openProductEditorById" />
      </q-tab-panel>

      <q-tab-panel name="map" class="q-pa-none">
        <WarehouseMap
          :zones="store.zones"
          :zone-tree="store.zoneTree"
          :devices="store.devices"
          :highlight-zone-ids="mapHighlightZoneIds"
          :selected-zone-ids="mapSelectedZoneIds"
          :focus-zone-id="mapFocusZoneId"
          :breadcrumb="mapBreadcrumb"
          @zone-click="onMapZoneClick"
          @zone-dblclick="onMapZoneDblClick"
          @zone-move="onMapZoneMove"
          @zone-resize="onMapZoneResize"
          @drill-down="onMapDrillDown"
          @drill-up="onMapDrillUp"
          @zone-properties="openZoneProperties"
          @align-zones="onAlignZones"
          @distribute-zones="onDistributeZones"
          @selection-change="onMapSelectionChange"
          @search-devices-in-zone="onSearchDevicesInZone"
        />
        <div class="row items-center q-mt-sm q-gutter-sm">
          <q-input
            v-model="mapSearchQuery"
            dense
            outlined
            clearable
            :placeholder="t('inventory.searchZones')"
            class="col"
          >
            <template #prepend><q-icon name="search" /></template>
          </q-input>
          <q-btn
            v-if="mapHighlightZoneIds.length > 0"
            flat
            dense
            icon="clear_all"
            :label="t('inventory.clearHighlight')"
            @click="mapHighlightZoneIds = []"
          />
          <template v-if="mapSelectedZoneIds.length > 0">
            <q-separator vertical />
            <q-btn v-if="authStore.canEdit" flat dense icon="edit" :label="t('inventory.bulkEditZones')" @click="openBulkEditFromMap" />
            <q-btn
              v-if="authStore.canEdit && mapSelectedZoneIds.length >= 1 && mapSelectedZones.every(z => z.zone_type === 'rack' || z.zone_type === 'shelf')"
              flat dense icon="auto_awesome" :label="t('inventory.generateShelves')" @click="openGenerateShelvesFromMap"
            />
            <q-btn
              v-if="authStore.canEdit && mapSelectedZoneIds.length === 1 && mapSelectedZones[0]?.zone_type === 'shelf'"
              flat dense icon="add_box" :label="t('inventory.addBin')" @click="addBinToShelf(mapSelectedZones[0])"
            />
            <q-btn
              v-if="authStore.canEdit && mapSelectedZoneIds.length === 1 && mapSelectedZones[0]?.zone_type === 'bin'"
              flat dense icon="place" :label="t('inventory.placeOnShelf')" @click="placeBinOnShelf(mapSelectedZones[0])"
            />
            <div class="text-caption text-grey-6">{{ mapSelectedZoneIds.length }} selected</div>
          </template>
        </div>
        <div v-if="filteredMapZones.length > 0 && mapSearchQuery" class="q-mt-sm">
          <div class="text-caption text-grey-7 q-mb-xs">{{ filteredMapZones.length }} zone{{ filteredMapZones.length !== 1 ? 's' : '' }}</div>
          <q-list dense bordered separator class="rounded-borders">
            <q-item
              v-for="zone in filteredMapZones"
              :key="zone.id"
              clickable
              v-ripple
              @click="highlightMapZone(zone)"
            >
              <q-item-section avatar>
                <q-badge :label="zone.zone_type" color="primary" />
              </q-item-section>
              <q-item-section>
                <q-item-label>{{ zone.name }}</q-item-label>
                <q-item-label caption>{{ zone.code }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-btn flat dense round icon="visibility" :aria-label="t('app.actions.view')" size="sm" @click.stop="highlightMapZone(zone)" />
              </q-item-section>
            </q-item>
          </q-list>
        </div>
      </q-tab-panel>
    </q-tab-panels>

    <RentalProductDialog
      v-model="rentalProductDialogOpen"
      :product="rentalProductEditing"
      @saved="onRentalProductDialogSaved"
    />

    <BulkDeleteDialog
      v-model="bulkDeleteDialogOpen"
      :delete-target="{ ids: selectedLocationIds, count: selectedLocationIds.length }"
      @deleted="onBulkDeleteLocationsDone"
    />

    <ProductDialog
      v-model="productDialogOpen"
      :product="productEditing"
      @saved="onProductDialogSaved"
      @deleted="onProductDialogDeleted"
      @edit-device="openDeviceEditorFromLink"
      @view-device="openDeviceInfoFromLink"
      @edit-product="openProductEditorFromLink"
    />

    <DeviceDialog
      v-model="deviceDialogOpen"
      :device="deviceEditing"
      :is-phone="isPhone"
      @saved="onDeviceDialogSaved"
      @deleted="onDeviceDialogDeleted"
    />

    <CategoryDialog v-model="categoryDialogOpen" :category="categoryEditing" @saved="categoryDialogOpen = false" />

    <ZoneDialog v-model="zoneDialogOpen" :zone="zoneDialogTarget" @saved="zoneDialogOpen = false" />

    <BulkCreateDialog v-model="bulkCreateDialogOpen" :parent-zone="bulkCreateParent" @saved="bulkCreateDialogOpen = false" />

    <DeleteCategoryDialog v-model="deleteCategoryDialogOpen" :category="deleteCategoryTarget" @deleted="deleteCategoryDialogOpen = false" />

    <QuickCreateDialog
      v-model="quickCreateDialogOpen"
      :product="quickCreateTargetProduct"
      @saved="onQuickCreateDone"
    />

    <BulkProductDialog v-model="bulkProductDialogOpen" :selected-products="selectedProducts" @saved="onBulkProductsSaved" />

    <BulkDeviceDialog v-model="bulkDeviceDialogOpen" :selected-devices="selectedDevices" @saved="onBulkDevicesSaved" />

    <DeviceInfoDialog
      v-model="deviceInfoDialogOpen"
      :device="deviceInfoTarget"
      :is-phone="isPhone"
      @edit-device="openDeviceEditorFromLink"
      @edit-product="openProductEditorFromLink"
      @view-device="openDeviceInfoFromLink"
      @open-job="openJobFromLink"
      @report-defect="(id) => openDefectDialog(id)"
      @create-maintenance="(id, mode) => goToMaintenance('create', { deviceId: id, mode })"
      @edit-maintenance="(item) => goToMaintenance('edit', { id: item?.id })"
      @complete-maintenance="(item) => goToMaintenance('complete', { id: item?.id })"
      @delete-device="onDeviceInfoDeleted"
    />

    <ProductInfoDialog
      v-model="productInfoDialogOpen"
      :product="productInfoTarget"
      @edit-product="openEditProductFromInfo"
      @view-device="openDeviceInfoFromLink"
      @edit-device="openDeviceEditorFromLink"
      @open-job="openJobFromLink"
      @delete-product="onProductInfoDeleted"
    />

    <RentalProductInfoDialog
      v-model="rentalProductInfoDialogOpen"
      :product="rentalProductInfoTarget"
      @edit-product="openEditRentalProductFromInfo"
      @open-job="openJobFromLink"
    />

    <ProductAvailabilityDialog
      v-model="productAvailabilityDialogOpen"
      :product="productAvailabilityTarget"
      :date-buffers="caseSuggestionsStore.settings.dateBuffers"
    />

    <ImportDialog
      v-model="importDialogOpen"
      @saved="onImportDone"
    />
    <DefectReportDialog
      v-model="defectDialogOpen"
      :device-id="selectedDeviceId"
    />
    <BulkZoneDialog
      v-model="bulkZoneDialogOpen"
      :selected-zones="bulkEditTargetZones"
      @saved="onBulkZonesSaved"
    />

    <GenerateShelvesDialog
      v-model="generateShelvesDialogOpen"
      :selected-racks="generateShelvesTargetRacks"
      @saved="onGenerateShelvesSaved"
    />

    <ReportExportDialog
      v-if="productExportTarget"
      v-model="productExportDialogOpen"
      entity-type="product"
      :entity-id="productExportTarget.id"
    />
    <ReportExportDialog
      v-if="deviceExportTarget"
      v-model="deviceExportDialogOpen"
      entity-type="device"
      :entity-id="deviceExportTarget.id"
    />

    <q-dialog v-model="printDialogOpen" persistent>
      <q-card style="min-width: 360px" class="ec-card">
        <q-card-section class="row items-center q-pb-none">
          <div class="text-h6">{{ t('labels.printLabelsTitle') }}</div>
        </q-card-section>
        <q-card-section>
          <div class="text-body2 q-mb-sm">
            {{ t('labels.printLabelsCount', { count: printDialogCount, entity: printDialogEntity }) }}
          </div>
          <q-select
            v-model="printDialogTemplateId"
            :options="labelTemplatesForEntity"
            :label="t('labels.chooseTemplate')"
            outlined
            dense
            emit-value
            map-options
            :option-label="opt => opt.name"
            :option-value="opt => opt.id"
          >
            <template v-slot:no-option>
              <q-item>
                <q-item-section class="text-grey-7">
                  {{ t('labels.noTemplatesForEntity') }}
                </q-item-section>
              </q-item>
            </template>
          </q-select>
          <div class="text-caption q-mt-sm q-mb-xs">{{ t('labels.printTarget') }}</div>
          <q-btn-toggle
            v-model="printDialogTarget"
            spread
            unelevated
            toggle-color="primary"
            :options="printTargetOptions"
            :disable="printingLabels"
          />
          <div v-if="printDialogTarget === 'brother'" class="q-mt-sm">
            <div v-if="printerConnected" class="text-positive text-caption">
              <q-icon name="check_circle" /> {{ t('labels.brotherConnected') }}
            </div>
            <div v-else class="row items-center q-gutter-sm">
              <div class="text-warning text-caption">
                <q-icon name="warning" /> {{ t('labels.noBrotherPrinter') }}
              </div>
              <q-btn
                dense
                flat
                color="primary"
                :label="t('labels.connectPrinter')"
                :loading="connectingPrinter"
                @click="connectDialogPrinter"
              />
            </div>
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat :label="t('labels.cancel')" color="primary" @click="closePrintDialog" />
          <q-btn
            flat
            :label="t('labels.openEditor')"
            color="secondary"
            @click="customizePrintLabels"
          />
          <q-btn
            unelevated
            :label="printingLabels ? t('labels.printing') : t('labels.print')"
            color="positive"
            icon="print"
            :disable="!canPrintFromDialog"
            :loading="printingLabels"
            @click="confirmPrintLabels"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { isBulkProduct } from '../utils/bulk-stock'
import { useQuasar } from 'quasar'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { DEVICE_STATUSES, useInventoryStore } from '../stores/inventory'
import { useCustomFieldsStore } from '../stores/customFields'
import { useJobsStore } from '../stores/jobs'
import { useCaseSuggestionsStore } from '../stores/caseSuggestions'
import { useCrewStore } from '../stores/crew'
import { useAuthStore } from '../stores/auth'
import { useModulesStore } from '../stores/modules'
import { useSettingsStore } from '../stores/settings'
import { useSearchableOptions } from '../composables/useSearchableOptions'
import { useCompactGrid } from '../composables/useCompactGrid'
import EntityAttachmentsPanel from '../components/EntityAttachmentsPanel.vue'
import ProductDialog from '../components/ProductDialog.vue'
import ProductInfoDialog from '../components/ProductInfoDialog.vue'
import DeviceDialog from '../components/DeviceDialog.vue'
import DeviceInfoDialog from '../components/DeviceInfoDialog.vue'
import { maintenanceLocation } from '../utils/maintenance-links'
import { normalizeCurrencyCode } from '../constants/currencies'
import { enrichInventoryExportRows, serializeRowsToCsv, serializeRowsToJson } from '../utils/export-data'

import {
  countCategoryOverview,
  countPendingMaintenance,
  findMostUsedDevice,
  findMostUsedProductByUsageDays,
  isRentalProduct
} from '../utils/inventory-overview'
import { translateProductType, translateCategory, translatePrefillCategoryLine } from '../utils/translate-helpers'
import { api } from '../boot/axios'
import DefectReportDialog from '../components/DefectReportDialog.vue'
import ReportExportDialog from '../components/ReportExportDialog.vue'
import RentalProductDialog from '../components/RentalProductDialog.vue'
import RentalProductInfoDialog from '../components/RentalProductInfoDialog.vue'
import ProductAvailabilityDialog from '../components/ProductAvailabilityDialog.vue'
import BulkProductDialog from '../components/BulkProductDialog.vue'
import BulkDeviceDialog from '../components/BulkDeviceDialog.vue'
import CategoryDialog from '../components/CategoryDialog.vue'
import DeleteCategoryDialog from '../components/DeleteCategoryDialog.vue'
import ZoneDialog from '../components/ZoneDialog.vue'
import MoveToSiteButton from '../components/MoveToSiteButton.vue'
import ShortageSiteHints from '../components/ShortageSiteHints.vue'
import BulkCreateDialog from '../components/BulkCreateDialog.vue'
import QuickCreateDialog from '../components/QuickCreateDialog.vue'
import ImportDialog from '../components/ImportDialog.vue'
import BulkDeleteDialog from '../components/BulkDeleteDialog.vue'
import WarehouseMap from '../components/WarehouseMap.vue'
import Warehouse3DTab from '../components/Warehouse3DTab.vue'

import BulkZoneDialog from '../components/BulkZoneDialog.vue'
import GenerateShelvesDialog from '../components/GenerateShelvesDialog.vue'
import { isOnline } from '../services/offline/orbitSync'
import { connectPrinter, getPrinter, isWebUSBSupported } from '../utils/brother-print'
import {
  buildRowsByEntityType,
  normalizeElement,
  printRowsBrowser,
  printRowsDirect,
} from '../utils/labelPrint'
import { newScanId } from '../utils/packing'
import { columnsFor } from '../utils/finance-access'

const $q = useQuasar()
const { t } = useI18n()
const isPhone = computed(() => $q.screen.lt.md)
const productActionColor = computed(() => ($q.dark.isActive ? 'green-4' : 'secondary'))
const infoActionColor = computed(() => ($q.dark.isActive ? 'teal-4' : 'secondary'))
const calendarActionColor = computed(() => ($q.dark.isActive ? 'light-green-4' : 'secondary'))
const bulkPrintActionColor = computed(() => ($q.dark.isActive ? 'amber-5' : 'accent'))
const bulkPrintActionTextColor = computed(() => ($q.dark.isActive ? 'black' : 'white'))
const route = useRoute()
const router = useRouter()
const store = useInventoryStore()
const customFieldsStore = useCustomFieldsStore()
const jobsStore = useJobsStore()
const caseSuggestionsStore = useCaseSuggestionsStore()
const crewStore = useCrewStore()
// Viewers can browse; editing categories and locations is editor-only (#953).
const authStore = useAuthStore()
const modulesStore = useModulesStore()
const settingsStore = useSettingsStore()
const compactGrid = useCompactGrid(1024)

const ownerCrewOptions = computed(() =>
  (crewStore.members || []).map(m => ({
    label: m.name || `#${m.id}`,
    value: m.id,
    company: m.company_name || null,
  }))
)
const ownerCrewSearch = useSearchableOptions(ownerCrewOptions)
const activeCurrencyCode = computed(() => normalizeCurrencyCode(settingsStore.companyProfile?.currency, 'SEK'))
const currencyHelperText = computed(() => `${t('settings.company.currencyIso')}: ${activeCurrencyCode.value}`)

const tab = ref('products')
const saving = ref(false)
const showCachedOfflineBanner = computed(() => (
  store.fetchSource === 'snapshot' || jobsStore.fetchSource === 'snapshot'
))

const RETURN_INFO_STORAGE_KEY = 'inventory.return-info.v1'
const defectDialogOpen = ref(false)
const selectedDeviceId = ref(null)

function openDefectDialog(deviceId) {
  selectedDeviceId.value = deviceId
  defectDialogOpen.value = true
}

const productSearch = ref('')
const productCategoryFilter = ref(null)
const productTypeFilter = ref(null)
const productBrandFilter = ref(null)
const productManufacturerFilter = ref(null)
const productOwnerFilter = ref(null)
const productSort = ref('name_asc')
const deviceSearch = ref('')
const deviceProductFilter = ref(null)
const deviceStatusFilter = ref(null)
const deviceConditionFilter = ref(null)
const deviceLocationFilter = ref(undefined)
const deviceOwnerFilter = ref(null)
const deviceZoneFilter = ref(null)
const selectedProducts = ref([])
const selectedDevices = ref([])
const selectedLocationIds = ref([])
const rentalProductSearch = ref('')
const rentalProductSupplierFilter = ref(null)
const rentalProductCategoryFilter = ref(null)
const rentalProductSyncFilter = ref('all')
const rentalProductSort = ref('name_asc')
const rentalProductDialogOpen = ref(false)
const rentalProductEditing = ref(null)
const rentalShortages = ref([])
const rentalShortagesLoading = ref(false)
const rentalShortagesError = ref('')
const suggestionAddingKey = ref('')
const subrentalSendingKey = ref('')
const subrentalRequestKeys = ref({})
const partnerAvailability = ref({})

const mapHighlightZoneIds = ref([])
const mapSelectedZoneId = ref(null)
const mapSelectedZoneIds = ref([])
const mapSearchQuery = ref('')
const mapFocusZoneId = ref(null)
const mapBreadcrumb = ref([])
const zoneDialogOpen = ref(false)
const zoneDialogTarget = ref(null)
const bulkZoneDialogOpen = ref(false)
const generateShelvesDialogOpen = ref(false)
const bulkEditTargetZones = ref([])
const generateShelvesTargetRacks = ref([])

const bulkProductDialogOpen = ref(false)
const bulkDeviceDialogOpen = ref(false)

const productTypeOptions = [
  { label: t('inventory.productTypeEquipment'), value: 'equipment' },
  { label: t('inventory.productTypeAccessory'), value: 'accessory' },
  { label: t('inventory.productTypeConsumable'), value: 'consumable' },
  { label: t('inventory.productTypeCase'), value: 'case' },
]

const statusOptions = DEVICE_STATUSES.map(item => ({ label: t(item.labelKey), value: item.value }))
const conditionOptions = [
  { label: t('inventory.conditionExcellent'), value: 'excellent' },
  { label: t('inventory.conditionGood'), value: 'good' },
  { label: t('inventory.conditionFair'), value: 'fair' },
  { label: t('inventory.conditionDamaged'), value: 'damaged' },
]

const productColumns = columnsFor([
  { name: 'sku', label: t('inventory.columnSku'), field: 'sku', sortable: true, align: 'left' },
  { name: 'name', label: t('inventory.columnName'), field: 'name', sortable: true, align: 'left' },
  { name: 'brand', label: t('inventory.columnBrand'), field: 'brand', sortable: true, align: 'left' },
  { name: 'manufacturer', label: t('inventory.columnManufacturer'), field: 'manufacturer', sortable: true, align: 'left' },
  { name: 'owner', label: t('inventory.owner'), field: row => row.owner?.name || '', sortable: true, align: 'left' },
  { name: 'availability_now', label: t('inventory.columnAvailability'), field: 'availability_now', sortable: false, align: 'left' },
  { name: 'product_type', label: t('inventory.columnType'), field: 'product_type', sortable: true, align: 'left' },
  { name: 'category', label: t('inventory.columnCategory'), field: 'category', sortable: true, align: 'left' },
  { name: 'in_store_devices', label: t('inventory.columnInStore'), field: row => productCounts(row).inStore, sortable: true, align: 'left' },
  { name: 'on_site_devices', label: t('inventory.columnOnSite'), field: row => productCounts(row).onSite, sortable: true, align: 'left' },
  { name: 'damaged_devices', label: t('inventory.columnDamaged'), field: 'damaged_devices', sortable: true, align: 'left' },
  { name: 'total_devices', label: t('inventory.columnTotal'), field: row => productCounts(row).total, sortable: true, align: 'left' },
  { name: 'daily_rate', label: t('inventory.columnDailyRate'), field: 'daily_rate', sortable: true, align: 'left' },
  { name: 'replace_cost', label: t('inventory.columnReplaceCost'), field: 'replace_cost', sortable: true, align: 'left' },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
], authStore.canSeeFinances)

const rentalProductColumns = columnsFor([
  { name: 'sku', label: t('inventory.columnSku'), field: 'sku', sortable: true, align: 'left' },
  { name: 'name', label: t('inventory.columnName'), field: 'name', sortable: true, align: 'left' },
  { name: 'category', label: t('inventory.columnCategory'), field: 'category', sortable: true, align: 'left' },
  { name: 'supplier_name', label: t('inventory.columnSupplier'), field: 'supplier_name', sortable: true, align: 'left' },
  { name: 'eventory_available_qty', label: t('inventory.columnQty'), field: 'eventory_available_qty', sortable: true, align: 'right' },
  { name: 'rental_price', label: t('inventory.columnSupplierPrice'), field: 'rental_price', sortable: true, align: 'right' },
  { name: 'daily_rate', label: t('inventory.columnClientPrice'), field: 'daily_rate', sortable: true, align: 'right' },
  { name: 'external_reference', label: t('inventory.columnEventoryLink'), field: 'external_reference', sortable: false, align: 'left' },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
], authStore.canSeeFinances)

const rentalSyncFilterOptions = [
  { label: t('inventory.filterAll'), value: 'all' },
  { label: t('inventory.filterSyncedOnly'), value: 'synced' },
  { label: t('inventory.filterManualOnly'), value: 'manual' },
]

const rentalProductSortOptions = [
  { label: t('inventory.sortNameAsc'), value: 'name_asc' },
  { label: t('inventory.sortNameDesc'), value: 'name_desc' },
  { label: t('inventory.sortSkuAsc'), value: 'sku_asc' },
  { label: t('inventory.sortSkuDesc'), value: 'sku_desc' },
  { label: t('inventory.sortSupplierPriceDesc'), value: 'supplier_price_desc' },
  { label: t('inventory.sortSupplierPriceAsc'), value: 'supplier_price_asc' },
  { label: t('inventory.sortClientPriceDesc'), value: 'client_price_desc' },
  { label: t('inventory.sortClientPriceAsc'), value: 'client_price_asc' },
]

const productSortOptions = [
  { label: t('inventory.sortNameAsc'), value: 'name_asc' },
  { label: t('inventory.sortNameDesc'), value: 'name_desc' },
  { label: t('inventory.sortSkuAsc'), value: 'sku_asc' },
  { label: t('inventory.sortSkuDesc'), value: 'sku_desc' },
  { label: t('inventory.sortAvailabilityDesc'), value: 'available_desc' },
  { label: t('inventory.sortAvailabilityAsc'), value: 'available_asc' },
  { label: t('inventory.sortTotalDesc'), value: 'total_desc' },
]

const deviceColumns = [
  { name: 'asset_tag', label: t('inventory.columnAssetTag'), field: 'asset_tag', sortable: true, align: 'left' },
  { name: 'product_name', label: t('inventory.columnProduct'), field: row => productById.value.get(row.product_id)?.name || '', sortable: true, align: 'left' },
  { name: 'serial_number', label: t('inventory.columnSerial'), field: 'serial_number', sortable: true, align: 'left' },
  { name: 'status', label: t('inventory.columnStatus'), field: 'status', sortable: true, align: 'left' },
  { name: 'condition', label: t('inventory.columnCondition'), field: 'condition', sortable: true, align: 'left' },
  { name: 'current_job_code', label: t('inventory.columnCurrentJob'), field: 'current_job_code', sortable: true, align: 'left' },
  { name: 'owner', label: t('inventory.owner'), field: row => row.effective_owner?.name || '', sortable: true, align: 'left' },
  { name: 'location_zone_id', label: t('inventory.columnLocation'), field: 'location_zone_id', sortable: true, align: 'left' },
  { name: 'usage_hours', label: t('inventory.columnHours'), field: 'usage_hours', sortable: true, align: 'left' },
  { name: 'actions', label: '', field: 'actions', align: 'right' },
]

const filteredProducts = computed(() => {
  const needle = productSearch.value.trim().toLowerCase()
  const rows = store.products.filter(product => {
    if (isRentalProduct(product)) return false
    if (selectedCategoryDescendantIds.value && !selectedCategoryDescendantIds.value.has(product.category_id)) return false
    if (productTypeFilter.value && String(product.product_type || '') !== String(productTypeFilter.value)) return false
    if (productBrandFilter.value && String(product.brand || '') !== String(productBrandFilter.value)) return false
    if (productManufacturerFilter.value && String(product.manufacturer || '') !== String(productManufacturerFilter.value)) return false
    if (productOwnerFilter.value != null && (product.owner?.id ?? null) !== productOwnerFilter.value) return false
    if (!needle) return true
    return [product.sku, product.name, product.brand, product.manufacturer, product.category]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(needle))
  })

  return [...rows].sort((a, b) => {
    const sortMode = productSort.value
    const skuA = String(a.sku || '').toLowerCase()
    const skuB = String(b.sku || '').toLowerCase()
    const nameA = String(a.name || '').toLowerCase()
    const nameB = String(b.name || '').toLowerCase()
    const availA = productAvailableNow(a.id)
    const availB = productAvailableNow(b.id)
    const totalA = productCounts(a).total
    const totalB = productCounts(b).total

    if (sortMode === 'sku_desc') return skuB.localeCompare(skuA)
    if (sortMode === 'name_asc') return nameA.localeCompare(nameB)
    if (sortMode === 'name_desc') return nameB.localeCompare(nameA)
    if (sortMode === 'available_desc') return availB - availA || nameA.localeCompare(nameB)
    if (sortMode === 'available_asc') return availA - availB || nameA.localeCompare(nameB)
    if (sortMode === 'total_desc') return totalB - totalA || nameA.localeCompare(nameB)
    return skuA.localeCompare(skuB)
  })
})

const rentalProducts = computed(() =>
  (store.products || []).filter(product => isRentalProduct(product))
)

const inventoryProductCount = computed(() => (store.products || []).filter(product => !isRentalProduct(product)).length)
const categoryOverviewCount = computed(() => countCategoryOverview(store.categories, store.categoryTree))
const overviewMaintenancePendingCount = computed(() => countPendingMaintenance(store.maintenances))
const overviewMostUsedDeviceLabel = computed(() => {
  const device = findMostUsedDevice(store.devices)
  if (!device) return t('inventory.overview.noUsageData')
  const assetTag = device.asset_tag || t('inventory.overview.unknownDevice')
  return `${assetTag} (${device.usage_hours}h)`
})
const overviewMostUsedProductByUsageDaysLabel = computed(() => {
  const usage = findMostUsedProductByUsageDays(store.products, jobsStore.requirements, jobsStore.jobs)
  if (!usage) return t('inventory.overview.noProductUsageData')
  const productName = usage.product?.name || t('inventory.overview.unknownProduct')
  return `${productName} (${usage.usage_days} ${t('inventory.overview.days')})`
})

const rentalSupplierOptions = computed(() => {
  const values = [...new Set(rentalProducts.value.map(item => String(item.supplier_name || '').trim()).filter(Boolean))]
  return values.sort((a, b) => a.localeCompare(b)).map(value => ({ label: value, value }))
})

 const rentalCategoryOptions = computed(() => {
  const values = [...new Set(rentalProducts.value.map(item => String(item.category || '').trim()).filter(Boolean))]
  return values.sort((a, b) => a.localeCompare(b)).map(value => ({ label: translatePrefillCategoryLine(value, t), value }))
})

const filteredRentalProducts = computed(() => {
  const needle = rentalProductSearch.value.trim().toLowerCase()
  const rows = rentalProducts.value.filter(product => {
    if (rentalProductSupplierFilter.value && String(product.supplier_name || '') !== String(rentalProductSupplierFilter.value)) return false
    if (rentalProductCategoryFilter.value && String(product.category || '') !== String(rentalProductCategoryFilter.value)) return false
    if (rentalProductSyncFilter.value === 'synced' && !isSyncedEventoryProduct(product)) return false
    if (rentalProductSyncFilter.value === 'manual' && isSyncedEventoryProduct(product)) return false
    if (!needle) return true
    return [product.sku, product.name, product.category, product.supplier_name, product.external_reference]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(needle))
  })

  return [...rows].sort((a, b) => {
    const mode = rentalProductSort.value
    const nameA = String(a.name || '').toLowerCase()
    const nameB = String(b.name || '').toLowerCase()
    const skuA = String(a.sku || '').toLowerCase()
    const skuB = String(b.sku || '').toLowerCase()
    const supplierA = Number(a.rental_price || 0)
    const supplierB = Number(b.rental_price || 0)
    const clientA = Number(a.daily_rate || 0)
    const clientB = Number(b.daily_rate || 0)

    if (mode === 'name_desc') return nameB.localeCompare(nameA)
    if (mode === 'sku_asc') return skuA.localeCompare(skuB)
    if (mode === 'sku_desc') return skuB.localeCompare(skuA)
    if (mode === 'supplier_price_desc') return supplierB - supplierA || nameA.localeCompare(nameB)
    if (mode === 'supplier_price_asc') return supplierA - supplierB || nameA.localeCompare(nameB)
    if (mode === 'client_price_desc') return clientB - clientA || nameA.localeCompare(nameB)
    if (mode === 'client_price_asc') return clientA - clientB || nameA.localeCompare(nameB)
    return nameA.localeCompare(nameB)
  })
})

function findEventoryInstanceById(instanceId) {
  const key = String(instanceId || '').trim()
  if (!key) return null
  return (settingsStore.integrations?.eventory_instances || []).find(instance => String(instance.id || '').trim() === key) || null
}

function eventoryInstanceLabelById(instanceId) {
  const linked = findEventoryInstanceById(instanceId)
  if (!linked) return instanceId || 'Unknown'
  return linked.name || linked.id
}

function isSyncedEventoryProduct(product) {
  const source = String(product?.external_source || '').trim().toLowerCase()
  const hasExternalReference = !!String(product?.external_reference || '').trim()
  return hasExternalReference && (!source || source === 'eventory')
}

function openCreateRentalProduct() {
  rentalProductEditing.value = null
  rentalProductDialogOpen.value = true
}

function openEditRentalProduct(product) {
  rentalProductEditing.value = product
  rentalProductDialogOpen.value = true
}

 const productCategoryOptions = computed(() => {
  const flat = []
  const walk = (nodes, prefix = '') => {
    for (const node of nodes || []) {
      const translatedName = translateCategory(node.name, t)
      const label = prefix ? `${prefix} / ${translatedName}` : translatedName
      flat.push({ label, value: node.id })
      walk(node.children || [], label)
    }
  }
  walk(store.categoryTree)
  return flat
})

function collectCategoryIds(node) {
  const ids = [node.id]
  for (const child of node.children || []) {
    ids.push(...collectCategoryIds(child))
  }
  return ids
}

const selectedCategoryDescendantIds = computed(() => {
  if (!productCategoryFilter.value) return null
  const findNode = (nodes) => {
    for (const node of nodes || []) {
      if (node.id === productCategoryFilter.value) return node
      const found = findNode(node.children || [])
      if (found) return found
    }
    return null
  }
  const node = findNode(store.categoryTree)
  return node ? new Set(collectCategoryIds(node)) : new Set([productCategoryFilter.value])
})

const productBrandOptions = computed(() => {
  const values = [...new Set(store.products.map(item => String(item.brand || '').trim()).filter(Boolean))]
  return values.sort((a, b) => a.localeCompare(b)).map(value => ({ label: value, value }))
})

const productManufacturerOptions = computed(() => {
  const values = [...new Set(store.products.map(item => String(item.manufacturer || '').trim()).filter(Boolean))]
  return values.sort((a, b) => a.localeCompare(b)).map(value => ({ label: value, value }))
})

const deviceProductOptions = computed(() =>
  store.products
    .filter(p => !isRentalProduct(p))
    .sort((a, b) => String(a.name || '').localeCompare(String(b.name || '')))
    .map(p => ({ label: `${p.name}${p.sku ? ` (${p.sku})` : ''}`, value: p.id }))
)

const productAvailabilityById = computed(() => {
  const byId = new Map()
  for (const device of store.devices || []) {
    const productId = device.product_id
    if (!byId.has(productId)) {
      byId.set(productId, {
        available: 0,
        reserved: 0,
        in_use: 0,
        maintenance: 0,
        damaged: 0,
        total: 0,
      })
    }
    const counters = byId.get(productId)
    counters.total += 1

    const condition = String(device.condition || '').toLowerCase()
    const status = String(device.status || '').toLowerCase()

    if (condition === 'damaged') counters.damaged += 1
    if (status === 'available' && condition !== 'damaged') counters.available += 1
    if (status === 'reserved') counters.reserved += 1
    if (status === 'in_use') counters.in_use += 1
    if (status === 'maintenance') counters.maintenance += 1
  }
  // Bulk products have no devices: what is on the shelf is available now.
  for (const product of store.products || []) {
    if (!isBulkProduct(product)) continue
    const onHand = Number(product.on_hand_quantity || 0)
    const out = Number(product.out_quantity || 0)
    byId.set(product.id, { available: onHand, reserved: 0, in_use: out, maintenance: 0, damaged: 0, total: onHand + out })
  }
  return byId
})

// In store / on site / total for a product row: device counts, or for a bulk
// product the units on the shelf and out on jobs.
function productCounts(row) {
  if (isBulkProduct(row)) {
    const onHand = Number(row.on_hand_quantity || 0)
    const out = Number(row.out_quantity || 0)
    return { inStore: onHand, onSite: out, total: onHand + out }
  }
  return { inStore: Number(row.in_store_devices || 0), onSite: Number(row.on_site_devices || 0), total: Number(row.total_devices || 0) }
}

function productAvailableNow(productId) {
  return Number(productAvailabilityById.value.get(productId)?.available || 0)
}

const productAvailabilityDialogOpen = ref(false)
const productAvailabilityTarget = ref(null)

function openProductAvailabilityCalendar(product) {
  productAvailabilityTarget.value = product
  productAvailabilityDialogOpen.value = true
}

const filteredDevices = computed(() => {
  const needle = deviceSearch.value.trim().toLowerCase()
  const zoneIds = deviceZoneFilter.value
  return store.devices.filter(device => {
    if (deviceProductFilter.value != null && device.product_id !== deviceProductFilter.value) return false
    if (deviceStatusFilter.value != null && device.status !== deviceStatusFilter.value) return false
    if (deviceConditionFilter.value != null && device.condition !== deviceConditionFilter.value) return false
    if (deviceLocationFilter.value !== undefined && device.location_zone_id !== deviceLocationFilter.value) return false
    if (deviceOwnerFilter.value != null && (device.effective_owner?.id ?? null) !== deviceOwnerFilter.value) return false
    if (zoneIds && !zoneIds.includes(device.zone_id)) return false
    if (!needle) return true
    const productName = productById.value.get(device.product_id)?.name || ''
    return [device.asset_tag, device.serial_number, device.status, device.condition, device.barcode, device.rfid, device.current_job_code, productName]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(needle))
  })
})

const deviceInfoDialogOpen = ref(false)
const deviceInfoTarget = ref(null)
const pendingInfoReturn = ref(null)

const productInfoDialogOpen = ref(false)
const productInfoTarget = ref(null)

const rentalProductInfoDialogOpen = ref(false)
const rentalProductInfoTarget = ref(null)

function formatDateTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString()
}

function formatMoney(value) {
  const amount = Number(value || 0)
  if (!Number.isFinite(amount)) return '0.00'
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

// Sub-rentals belong to a supplier and cannot be moved between sites.
const isRentalProductRow = product => product.product_type === 'rental' || !!product.is_rental_product

function openProductInfo(product) {
  if (!product) return
  productInfoTarget.value = product
  productInfoDialogOpen.value = true
}

function openRentalProductInfo(product) {
  if (!product) return
  rentalProductInfoTarget.value = product
  rentalProductInfoDialogOpen.value = true
}

function openEditProductFromInfo() {
  if (!productInfoTarget.value) return
  productInfoDialogOpen.value = false
  openEditProduct(productInfoTarget.value)
}

async function openEditRentalProductFromInfo() {
  if (!rentalProductInfoTarget.value) return
  rentalProductInfoDialogOpen.value = false
  await openEditRentalProduct(rentalProductInfoTarget.value)
}

function getActiveInfoContext() {
  if (deviceInfoDialogOpen.value && deviceInfoTarget.value?.id) {
    return { type: 'device', id: Number(deviceInfoTarget.value.id) }
  }
  if (productInfoDialogOpen.value && productInfoTarget.value?.id) {
    return { type: 'product', id: Number(productInfoTarget.value.id) }
  }
  if (rentalProductInfoDialogOpen.value && rentalProductInfoTarget.value?.id) {
    return { type: 'rental', id: Number(rentalProductInfoTarget.value.id) }
  }
  return null
}

function rememberReturnInfoContext(context) {
  if (typeof window === 'undefined') return
  if (!context?.type || !context?.id) return
  window.sessionStorage.setItem(RETURN_INFO_STORAGE_KEY, JSON.stringify({
    type: context.type,
    id: Number(context.id),
  }))
}

function consumeReturnInfoContext() {
  if (typeof window === 'undefined') return null
  const raw = window.sessionStorage.getItem(RETURN_INFO_STORAGE_KEY)
  if (!raw) return null
  window.sessionStorage.removeItem(RETURN_INFO_STORAGE_KEY)
  try {
    const parsed = JSON.parse(raw)
    if (!parsed?.type || !parsed?.id) return null
    return { type: String(parsed.type), id: Number(parsed.id) }
  } catch {
    return null
  }
}

async function openDeviceInfoFromLink(deviceId) {
  const targetId = Number(deviceId || 0)
  if (!targetId) return
  const device = store.devices.find(item => item.id === targetId)
  if (!device) {
    try {
      const { data } = await api.get(`/api/v1/inventory/devices/${targetId}`)
      if (data) {
        deviceInfoTarget.value = data
        deviceInfoDialogOpen.value = true
      }
    } catch {
      // ignore
    }
    return
  }
  deviceInfoTarget.value = device
  deviceInfoDialogOpen.value = true
}

function goToMaintenance(action, payload) {
  const context = getActiveInfoContext()
  if (context?.type && context?.id) rememberReturnInfoContext(context)
  deviceInfoDialogOpen.value = false
  router.push(maintenanceLocation(action, payload))
}

async function openJobFromLink(jobId) {
  const targetId = Number(jobId || 0)
  if (!targetId) return

  const context = getActiveInfoContext()
  if (context?.type && context?.id) rememberReturnInfoContext(context)

  await router.push({ path: '/jobs', query: { focusJobId: String(targetId) } })
}

async function restorePendingInfoDialog() {
  const pending = pendingInfoReturn.value
  pendingInfoReturn.value = null
  if (!pending || !pending.type || !pending.id) return

  if (pending.type === 'device') {
    const device = store.devices.find(item => item.id === pending.id)
    if (device) {
      deviceInfoTarget.value = device
      deviceInfoDialogOpen.value = true
    }
    return
  }
  if (pending.type === 'product') {
    const product = store.products.find(item => item.id === pending.id)
    if (product) openProductInfo(product)
    return
  }
  if (pending.type === 'rental') {
    const rental = store.products.find(item => item.id === pending.id)
    if (rental) openRentalProductInfo(rental)
  }
}

function openProductEditorFromLink(productId) {
  const targetId = Number(productId || 0)
  if (!targetId) return
  const product = store.products.find(item => item.id === targetId)
  if (!product) return

  const context = getActiveInfoContext()
  if (context?.type && context?.id) {
    pendingInfoReturn.value = { type: context.type, id: Number(context.id) }
  }

  deviceInfoDialogOpen.value = false
  productInfoDialogOpen.value = false
  rentalProductInfoDialogOpen.value = false
  openEditProduct(product)
}

function openDeviceEditorFromLink(deviceId) {
  const targetId = Number(deviceId || 0)
  if (!targetId) return
  const device = store.devices.find(item => item.id === targetId)
  if (!device) return

  if (deviceInfoDialogOpen.value && deviceInfoTarget.value?.id) {
    pendingInfoReturn.value = { type: 'device', id: Number(deviceInfoTarget.value.id) }
  } else if (productInfoDialogOpen.value && productInfoTarget.value?.id) {
    pendingInfoReturn.value = { type: 'product', id: Number(productInfoTarget.value.id) }
  } else if (rentalProductInfoDialogOpen.value && rentalProductInfoTarget.value?.id) {
    pendingInfoReturn.value = { type: 'rental', id: Number(rentalProductInfoTarget.value.id) }
  }

  deviceInfoDialogOpen.value = false
  productInfoDialogOpen.value = false
  rentalProductInfoDialogOpen.value = false
  openEditDevice(device)
}

const categoryById = computed(() => {
  const map = new Map()
  for (const category of store.categories) map.set(category.id, category)
  return map
})

const productById = computed(() => {
  const map = new Map()
  for (const product of store.products) map.set(product.id, product)
  return map
})

const zoneById = computed(() => {
  const map = new Map()
  for (const zone of store.zones) map.set(zone.id, zone)
  return map
})

function categoryNameById(id) {
  if (!id) return null
  return categoryById.value.get(id)?.name ?? null
}

function zoneNameById(id) {
  if (!id) return null
  return zoneById.value.get(id)?.name ?? null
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

function treeToNodes(nodes, prefix = '') {
  const output = []
  for (const node of nodes || []) {
    const translatedName = translateCategory(node.name, t)
    const label = prefix ? `${prefix} / ${translatedName}` : translatedName
    output.push({ ...node, label, children: treeToNodes(node.children || [], label) })
  }
  return output
}

const categoryTreeNodes = computed(() => treeToNodes(store.categoryTree))
const locationTreeNodes = computed(() => treeToNodes(store.zoneTree))

const allCategorySelectOptions = computed(() => {
  const flat = []
  const walk = (nodes, prefix = '') => {
    for (const node of nodes || []) {
      const translatedName = translateCategory(node.name, t)
      const label = prefix ? `${prefix} / ${translatedName}` : translatedName
      flat.push({ label, value: node.id })
      walk(node.children || [], label)
    }
  }
  walk(store.categoryTree)
  return flat
})

const locationSelectOptions = computed(() => {
  const flat = [{ label: t('inventory.infoDialogs.unassigned'), value: null }]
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


const productOptions = computed(() => store.products.map(p => ({ label: `${p.sku} - ${p.name}`, value: p.id })))
const deviceSelectOptions = computed(() => store.devices.map(d => ({ label: `${d.asset_tag} (${zoneNameById(d.location_zone_id) || 'Unassigned'})`, value: d.id })))
const brandOptions = computed(() => settingsStore.brandOptions.map(value => ({ label: value, value })))
const manufacturerOptions = computed(() => settingsStore.manufacturerOptions.map(value => ({ label: value, value })))
const brandManufacturerMap = computed(() => settingsStore.brandManufacturerMap || {})
const brandLinks = computed(() => settingsStore.brandLinks || {})
const manufacturerLinks = computed(() => settingsStore.manufacturerLinks || {})
const locationTypeOptions = computed(() => {
  const values = Array.isArray(store.locationTypes) && store.locationTypes.length
    ? store.locationTypes
    : ['rack', 'shelf', 'bin', 'pallet', 'stage', 'truck', 'warehouse', 'workshop']
  return values.map(value => ({ label: value, value }))
})

async function applyFocusFromQuery() {
  const queryTab = String(route.query.tab || '').trim()
  if (queryTab) {
    tab.value = queryTab
  }

  const focusProductId = Number(route.query.focusProductId || 0)
  const focusDeviceId = Number(route.query.focusDeviceId || 0)
  const focusLocationId = Number(route.query.focusLocationId || 0)
  const deviceStatus = String(route.query.deviceStatus || '').trim().toLowerCase()
  const hasDeviceStatusFilter = DEVICE_STATUSES.some(item => item.value === deviceStatus)

  if (hasDeviceStatusFilter) {
    tab.value = 'devices'
    deviceSearch.value = deviceStatus
  }

  if (focusProductId > 0) {
    tab.value = 'products'
    let product = store.products.find(item => item.id === focusProductId)
    if (!product) {
      try {
        const { data } = await api.get(`/api/v1/inventory/products/${focusProductId}`)
        product = data
      } catch {
        product = null
      }
    }
    if (product) openProductInfo(product)
  } else if (focusDeviceId > 0) {
    tab.value = 'devices'
    const device = store.devices.find(item => item.id === focusDeviceId)
    if (device) {
      deviceInfoTarget.value = device
      deviceInfoDialogOpen.value = true
    } else {
      try {
        const { data } = await api.get(`/api/v1/inventory/devices/${focusDeviceId}`)
        if (data) {
          deviceInfoTarget.value = data
          deviceInfoDialogOpen.value = true
        }
      } catch {
        // ignore
      }
    }
  } else if (focusLocationId > 0) {
    tab.value = 'locations'
    const zone = store.zones.find(item => item.id === focusLocationId)
    if (zone) openEditLocation(zone)
  }

  if (focusProductId || focusDeviceId || focusLocationId || hasDeviceStatusFilter) {
    const nextQuery = { ...route.query }
    delete nextQuery.focusProductId
    delete nextQuery.focusDeviceId
    delete nextQuery.focusLocationId
    delete nextQuery.deviceStatus
    await router.replace({ path: '/inventory', query: nextQuery })
  }
}

async function applyReturnInfoFromQuery() {
  const returnType = String(route.query.returnInfoType || '').trim().toLowerCase()
  const returnId = Number(route.query.returnInfoId || 0)

  if (!returnType || !returnId) return

  if (returnType === 'device') {
    const device = store.devices.find(item => item.id === returnId)
    if (device) {
      tab.value = 'devices'
      deviceInfoTarget.value = device
      deviceInfoDialogOpen.value = true
    }
  } else if (returnType === 'product') {
    const product = store.products.find(item => item.id === returnId)
    if (product) {
      tab.value = 'products'
      openProductInfo(product)
    }
  } else if (returnType === 'rental') {
    const rental = store.products.find(item => item.id === returnId)
    if (rental) {
      tab.value = 'rentals'
      openRentalProductInfo(rental)
    }
  }

  const nextQuery = { ...route.query }
  delete nextQuery.returnInfoType
  delete nextQuery.returnInfoId
  await router.replace({ path: '/inventory', query: nextQuery })
}

async function applyReturnInfoFromStorage() {
  const pending = consumeReturnInfoContext()
  if (!pending || !pending.type || !pending.id) return

  if (pending.type === 'device') {
    const device = store.devices.find(item => item.id === pending.id)
    if (device) {
      tab.value = 'devices'
      deviceInfoTarget.value = device
      deviceInfoDialogOpen.value = true
    }
    return
  }

  if (pending.type === 'product') {
    const product = store.products.find(item => item.id === pending.id)
    if (product) {
      tab.value = 'products'
      openProductInfo(product)
    }
    return
  }

  if (pending.type === 'rental') {
    const rental = store.products.find(item => item.id === pending.id)
    if (rental) {
      tab.value = 'rentals'
      openRentalProductInfo(rental)
    }
  }
}

onMounted(async () => {
  await loadAll()
  await fetchRentalShortages()
  await applyFocusFromQuery()
  await applyReturnInfoFromQuery()
  await applyReturnInfoFromStorage()
})

watch(
  () => [jobsStore.jobs, jobsStore.requirements, store.products],
  () => {
    if (tab.value === 'rentals') void fetchRentalShortages()
  },
)

watch(tab, (value) => {
  if (value === 'rentals') void fetchRentalShortages()
})

watch(
  () => [route.query.focusProductId, route.query.focusDeviceId, route.query.focusLocationId, route.query.deviceStatus, route.query.tab],
  async () => {
    await applyFocusFromQuery()
  }
)

watch(
  () => route.path,
  async (nextPath) => {
    if (nextPath !== '/inventory') return
    await applyReturnInfoFromStorage()
  }
)

async function loadAll() {
  try {
    await Promise.all([
      store.fetchAll(),
      store.fetchLowStock(),
      jobsStore.fetchAll(),
      caseSuggestionsStore.fetchSettings(),
      settingsStore.fetchProductDefaults(),
      settingsStore.fetchIntegrations(),
      settingsStore.fetchCompanyProfile(),
      customFieldsStore.fetchDefinitions(),
      crewStore.fetchMembers().catch(() => {}),
    ])
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || 'Failed to load inventory' })
  }
}

async function fetchRentalShortages() {
  rentalShortagesLoading.value = true
  rentalShortagesError.value = ''
  try {
    const { data } = await api.get('/api/v1/inventory/rental-shortages')
    if (!Array.isArray(data)) throw new Error(t('inventory.invalidRentalShortageResponse'))
    rentalShortages.value = data
    void loadPartnerAvailability(data)
  } catch (error) {
    rentalShortagesError.value = error?.response?.data?.detail || error?.message || t('inventory.failedLoadRentalShortages')
  } finally {
    rentalShortagesLoading.value = false
  }
}

async function addEventorySuggestion(shortage, suggestion) {
  const key = `${shortage.job_id}:${suggestion.product_id}`
  suggestionAddingKey.value = key
  try {
    const existing = jobsStore.requirements.find((requirement) => (
      requirement.job_id === shortage.job_id
      && requirement.product_id === suggestion.product_id
    ))
    if (existing) {
      await jobsStore.updateRequirement(existing.id, {
        quantity_required: Number(existing.quantity_required || 0) + shortage.shortage_quantity,
      })
    } else {
      await jobsStore.createRequirement({
        job_id: shortage.job_id,
        product_id: suggestion.product_id,
        quantity_required: shortage.shortage_quantity,
      })
    }
    $q.notify({ type: 'positive', message: t('inventory.suggestionAddedToJob') })
    await fetchRentalShortages()
  } catch (error) {
    $q.notify({
      type: 'negative',
      message: error?.response?.data?.detail || error?.message || t('inventory.failedAddSuggestionToJob'),
    })
  } finally {
    suggestionAddingKey.value = ''
  }
}

function partnerAvailabilityFor(shortage, partner) {
  return partnerAvailability.value[`${shortage.job_id}:${shortage.product_id}:${partner.id}`] ?? null
}

// What each partner could supply for the shortage dates. A hint only; the partner validates the request.
async function loadPartnerAvailability(shortages) {
  if (!isOnline()) return
  const next = {}
  await Promise.allSettled(shortages.flatMap(shortage => subrentalPartners(shortage.product_id).map(async (partner) => {
    const { data } = await api.get(`/api/v1/partner-links/${encodeURIComponent(partner.id)}/availability`, {
      params: { start_date: shortage.start_date, end_date: shortage.end_date, product_ids: String(shortage.product_id) },
    })
    const row = data.find(item => Number(item.product_id) === Number(shortage.product_id))
    if (row) next[`${shortage.job_id}:${shortage.product_id}:${partner.id}`] = row.available_quantity
  })))
  partnerAvailability.value = next
}

function subrentalPartners(productId) {
  return (settingsStore.integrations?.stockwire_instances || []).filter((instance) => (
    instance.enabled
    && instance.create_subrent_jobs
    && instance.has_api_key
    && (instance.product_mappings || []).some((mapping) => Number(mapping.local_product_id) === Number(productId))
  ))
}

async function requestSubrental(shortage, partner) {
  if (!isOnline()) {
    $q.notify({ type: 'warning', message: t('inventory.subrentalRequiresConnection') })
    return
  }
  const key = `${shortage.job_id}:${shortage.product_id}:${partner.id}`
  subrentalSendingKey.value = key
  const requestKey = subrentalRequestKeys.value[key] || newScanId()
  subrentalRequestKeys.value[key] = requestKey
  try {
    await api.post(`/api/v1/jobs/${shortage.job_id}/subrentals`, {
      request_key: requestKey,
      instance_id: partner.id,
      product_id: shortage.product_id,
      quantity: shortage.shortage_quantity,
    })
    delete subrentalRequestKeys.value[key]
    $q.notify({
      type: 'positive',
      message: t('inventory.subrentalRequested', { partner: partner.name }),
    })
    await fetchRentalShortages()
  } catch (error) {
    $q.notify({
      type: 'negative',
      message: error?.response?.data?.detail || error?.message || t('inventory.failedRequestSubrental'),
    })
  } finally {
    subrentalSendingKey.value = ''
  }
}

async function prefillCategories() {
  try {
    await store.prefillCategories()
    $q.notify({ type: 'positive', message: t('settings.inventory.categoryPrefillUpdated') })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('settings.customFields.prefillFailed') })
  }
}

function getBrandLink(brand) {
  if (!brand) return ''
  return brandLinks.value[brand] || ''
}

function getManufacturerLink(manufacturer) {
  if (!manufacturer) return ''
  return manufacturerLinks.value[manufacturer] || ''
}

const productDialogOpen = ref(false)
const productEditing = ref(null)
const productExportDialogOpen = ref(false)
const productExportTarget = ref(null)
const deviceExportDialogOpen = ref(false)
const deviceExportTarget = ref(null)

function openCreateProduct() {
  productEditing.value = null
  productDialogOpen.value = true
}

function openEditProduct(product) {
  productEditing.value = product
  productDialogOpen.value = true
}

const cloningId = ref(null)

async function duplicateProduct(product) {
  cloningId.value = product.id
  try {
    const created = await store.cloneProduct(product.id)
    openEditProduct(created)
    $q.notify({ type: 'positive', message: t('inventory.productCloned') })
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('inventory.cloneFailed') })
  } finally {
    cloningId.value = null
  }
}

function onProductDialogSaved() {
  restorePendingInfoDialog()
}

// A product was deleted from the edit dialog: clear the editing reference so the
// table selection stays consistent (the store already refreshed the list).
function onProductDialogDeleted() {
  productEditing.value = null
  restorePendingInfoDialog()
}

function onRentalProductDialogSaved() {
  restorePendingInfoDialog()
}

watch(productDialogOpen, (open) => {
  if (!open) {
    restorePendingInfoDialog()
  }
})

const deviceDialogOpen = ref(false)
const deviceEditing = ref(null)

function onDeviceDialogSaved() {
  restorePendingInfoDialog()
}

// A device was deleted from the edit dialog: clear the editing reference.
function onDeviceDialogDeleted() {
  deviceEditing.value = null
}

// A product was deleted from the info dialog: close it and drop the stale target.
function onProductInfoDeleted() {
  productInfoDialogOpen.value = false
  productInfoTarget.value = null
}

// A device was deleted from the info dialog: close it and drop the stale target.
function onDeviceInfoDeleted() {
  deviceInfoDialogOpen.value = false
  deviceInfoTarget.value = null
}

function openCreateDevice() {
  deviceEditing.value = null
  deviceDialogOpen.value = true
}

function openEditDevice(device) {
  deviceEditing.value = device
  deviceDialogOpen.value = true
}

function normalizeOptionalDate(value) {
  return value ? value : null
}

function deviceStatusColor(status) {
  return DEVICE_STATUSES.find(item => item.value === status)?.color || 'grey'
}

function statusLabel(value) {
  const mapping = {
    available: t('inventory.deviceStatusAvailable'),
    reserved: t('inventory.deviceStatusReserved'),
    in_use: t('inventory.deviceStatusInUse'),
    in_transit: t('inventory.deviceStatusInTransit'),
    maintenance: t('inventory.deviceStatusMaintenance'),
  }
  return mapping[value] || value
}

function conditionColor(condition) {
  if (condition === 'damaged') return 'negative'
  if (condition === 'fair') return 'warning'
  if (condition === 'good') return 'positive'
  return 'grey-7'
}

function conditionLabel(value) {
  const mapping = {
    good: t('inventory.conditionGood'),
    fair: t('inventory.conditionFair'),
    damaged: t('inventory.conditionDamaged'),
  }
  return mapping[value] || value || t('inventory.infoDialogs.notAvailable')
}

function zoneTypeLabel(value) {
  const mapping = {
    rack: t('inventory.zoneTypeRack'),
    shelf: t('inventory.zoneTypeShelf'),
    bin: t('inventory.zoneTypeBin'),
    pallet: t('inventory.zoneTypePallet'),
    stage: t('inventory.zoneTypeStage'),
    truck: t('inventory.zoneTypeTruck'),
    warehouse: t('inventory.zoneTypeWarehouse'),
    workshop: t('inventory.zoneTypeWorkshop'),
  }
  return mapping[value] || value
}

function selectedRowIds(rows) {
  return [...new Set((rows || []).map(row => Number(row?.id || 0)).filter(Boolean))]
}

function downloadExportFile(content, filename, mimeType) {
  if (typeof window === 'undefined' || typeof document === 'undefined') return
  const blob = new Blob([content], { type: mimeType })
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  try {
    link.click()
  } finally {
    link.remove()
    window.setTimeout(() => {
      window.URL.revokeObjectURL(url)
    }, 0)
  }
}

function createExportTimestamp(date = new Date()) {
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, '0'),
    String(date.getDate()).padStart(2, '0'),
    '-',
    String(date.getHours()).padStart(2, '0'),
    String(date.getMinutes()).padStart(2, '0'),
    String(date.getSeconds()).padStart(2, '0'),
  ].join('')
}

async function runDataExport(entity, rows, format) {
  const baseRows = enrichInventoryExportRows(entity, rows, {
    productById: productById.value,
    zoneById: zoneById.value,
    customFieldValuesByEntityId: new Map(),
  })
  if (!baseRows.length) {
    $q.notify({ type: 'warning', message: t('inventory.noDataToExport') })
    return
  }

  let customFieldValuesByEntityId = new Map()
  if (entity === 'products' || entity === 'devices') {
    try {
      const result = await customFieldsStore.fetchAllValues('product')
      const raw = result?.values_by_entity_id ?? {}
      for (const [idStr, vals] of Object.entries(raw)) {
        customFieldValuesByEntityId.set(Number(idStr), vals)
      }
    } catch {
      // proceed without custom fields if the request fails
    }
  }

  const enrichedRows = enrichInventoryExportRows(entity, rows, {
    productById: productById.value,
    zoneById: zoneById.value,
    customFieldValuesByEntityId,
  })

  const normalizedFormat = String(format || '').toLowerCase()
  const timestamp = createExportTimestamp()
  const extension = normalizedFormat === 'json' ? 'json' : 'csv'
  const filename = `${entity}-${timestamp}.${extension}`
  const content = normalizedFormat === 'json' ? serializeRowsToJson(enrichedRows) : serializeRowsToCsv(enrichedRows)
  const mimeType = normalizedFormat === 'json' ? 'application/json;charset=utf-8' : 'text/csv;charset=utf-8'
  downloadExportFile(content, filename, mimeType)
}

function exportProducts(format, scope = 'all') {
  const rows = scope === 'selected' ? selectedProducts.value : filteredProducts.value
  runDataExport('products', rows, format)
}

function exportDevices(format, scope = 'all') {
  const rows = scope === 'selected' ? selectedDevices.value : filteredDevices.value
  runDataExport('devices', rows, format)
}

async function openBulkPrintLabels(entity, rowsOrIds) {
  const normalizedEntity = String(entity || '').trim().toLowerCase()
  if (!['product', 'device', 'location'].includes(normalizedEntity)) return

  const ids = Array.isArray(rowsOrIds)
    ? rowsOrIds.map(item => Number(typeof item === 'object' ? item?.id : item)).filter(Boolean)
    : []

  if (!ids.length) {
    $q.notify({ type: 'warning', message: 'Select at least one item to print labels' })
    return
  }

  try {
    if (!settingsStore.labelTemplates || !settingsStore.labelTemplates.length) {
      await settingsStore.fetchLabelTemplates()
    }
  } catch {
    // Ignore — dialog will simply show "no templates" and the user can create one.
  }

  const uniqueIds = [...new Set(ids)]
  printDialogEntity.value = normalizedEntity
  printDialogIds.value = uniqueIds
  printDialogCount.value = uniqueIds.length

  // Default to the first saved template for this entity type, if any.
  const templates = labelTemplatesForEntity.value
  printDialogTemplateId.value = templates.length ? templates[0].id : null
  printDialogTarget.value = isWebUSBSupported() ? 'brother' : 'system'
  printerConnected.value = !!getPrinter()?.connected
  printDialogOpen.value = true
}

const printDialogOpen = ref(false)
const printDialogEntity = ref('device')
const printDialogIds = ref([])
const printDialogTemplateId = ref(null)
const printDialogCount = ref(0)
const printDialogTarget = ref('system')
const connectingPrinter = ref(false)
const printingLabels = ref(false)

// `getPrinter()?.connected` lives on a plain module object, so a `computed`
// reading it never re-evaluates after a connect. Track the state in a ref and
// update it whenever we connect/disconnect.
const printerConnected = ref(false)

const printTargetOptions = computed(() => [
  { label: t('labels.printerBrother'), value: 'brother', disable: !isWebUSBSupported() },
  { label: t('labels.printerSystem'), value: 'system' },
])

const canPrintFromDialog = computed(() => {
  if (!printDialogTemplateId.value) return false
  if (printDialogTarget.value === 'brother' && !printerConnected.value) return false
  return true
})

const labelTemplatesForEntity = computed(() => {
  const entity = printDialogEntity.value
  return (settingsStore.labelTemplates || []).filter(item => item.entity_type === entity)
})

function notify(msg) {
  $q.notify(msg)
}

async function closePrintDialog() {
  printDialogOpen.value = false
}

async function connectDialogPrinter() {
  connectingPrinter.value = true
  try {
    await connectPrinter()
    printerConnected.value = true
  } catch {
    printerConnected.value = false
    $q.notify({ type: 'warning', message: t('labels.brotherConnectFailed') })
  } finally {
    connectingPrinter.value = false
  }
}

async function confirmPrintLabels() {
  const ids = printDialogIds.value
  const entity = printDialogEntity.value
  const templateId = printDialogTemplateId.value
  if (!ids.length || !entity || !templateId) return

  const template = (settingsStore.labelTemplates || []).find(item => item.id === templateId)
  if (!template) return

  const designW = Number(template.canvas?.width || 420)
  const designH = Number(template.canvas?.height || 280)
  const elements = Array.isArray(template.elements)
    ? template.elements.map(normalizeElement)
    : []

  const allRows = buildRowsByEntityType()[entity] || []
  const idSet = new Set(ids.map(Number))
  const rows = allRows.filter(row => idSet.has(Number(row.id)))
  if (!rows.length) {
    $q.notify({ type: 'warning', message: 'No matching rows to print' })
    return
  }

  printingLabels.value = true
  try {
    if (printDialogTarget.value === 'brother') {
      if (!printerConnected.value) {
        await connectDialogPrinter()
        if (!printerConnected.value) return
      }
      await printRowsDirect({
        rows,
        elements,
        canvasWpx: designW,
        canvasHpx: designH,
        cutLabels: true,
        calibration: false,
        notify,
      })
    } else {
      await printRowsBrowser({
        rows,
        elements,
        printPreset: template.print_preset || '62x29',
        profileKey: 'system',
        canvasWpx: designW,
        canvasHpx: designH,
        notify,
      })
    }
  } catch (err) {
    $q.notify({ type: 'negative', message: `${t('labels.directPrintFailed')}: ${err?.message || err}` })
  } finally {
    printingLabels.value = false
    printDialogOpen.value = false
  }
}

function customizePrintLabels() {
  const ids = printDialogIds.value
  const entity = printDialogEntity.value
  const templateId = printDialogTemplateId.value
  if (!ids.length || !entity) return
  printDialogOpen.value = false
  router.push({
    path: '/labels',
    query: {
      entity,
      ids: ids.join(','),
      templateId: templateId || '',
    },
  })
}

function openBulkEditProducts() {
  bulkProductDialogOpen.value = true
}

function onBulkProductsSaved() {
  selectedProducts.value = []
}

async function runBulkDeleteProducts() {
  const ids = selectedRowIds(selectedProducts.value)
  if (!ids.length) return

  $q.dialog({
    title: t('inventory.deleteProducts'),
    message: t('inventory.bulkDeleteProductsConfirm', { count: ids.length }),
    cancel: { label: t('app.actions.cancel'), flat: true },
    ok: { label: t('app.actions.delete'), color: 'negative' },
    persistent: true,
  }).onOk(async () => {
    saving.value = true
    try {
      const result = await store.bulkDeleteProducts(ids, { deleteLinkedDevices: true })
      selectedProducts.value = []
      $q.notify({ type: 'positive', message: t('inventory.productsDeleted', { deleted: result?.deleted || 0, skipped: result?.skipped || 0 }) })
    } catch (error) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.deleteFailed') })
    } finally {
      saving.value = false
    }
  })
}

function openBulkEditDevices() {
  bulkDeviceDialogOpen.value = true
}

function onBulkDevicesSaved() {
  selectedDevices.value = []
}

async function runBulkDeleteDevices() {
  const ids = selectedRowIds(selectedDevices.value)
  if (!ids.length) return

  $q.dialog({
    title: t('inventory.deleteDevices'),
    message: t('inventory.bulkDeleteDevicesConfirm', { count: ids.length }),
    cancel: { label: t('app.actions.cancel'), flat: true },
    ok: { label: t('app.actions.delete'), color: 'negative' },
    persistent: true,
  }).onOk(async () => {
    saving.value = true
    try {
      const result = await store.bulkDeleteDevices(ids)
      selectedDevices.value = []
      $q.notify({ type: 'positive', message: t('inventory.devicesDeleted', { count: result?.deleted || 0 }) })
    } catch (error) {
      $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.deleteFailed') })
    } finally {
      saving.value = false
    }
  })
}

const categoryDialogOpen = ref(false)
const categoryEditing = ref(null)

function openCreateCategory() {
  categoryEditing.value = null
  categoryDialogOpen.value = true
}

function openEditCategory(category) {
  categoryEditing.value = category
  categoryDialogOpen.value = true
}

function openCreateLocation() {
  zoneDialogTarget.value = null
  zoneDialogOpen.value = true
}

function openEditLocation(zone) {
  zoneDialogTarget.value = zone
  zoneDialogOpen.value = true
}

const filteredMapZones = computed(() => {
  if (!mapSearchQuery.value) return []
  const query = mapSearchQuery.value.toLowerCase()
  const results = []
  function walk(nodes) {
    for (const node of nodes || []) {
      if (
        (node.name && node.name.toLowerCase().includes(query)) ||
        (node.code && node.code.toLowerCase().includes(query))
      ) {
        results.push(node)
      }
      if (node.children && node.children.length) {
        walk(node.children)
      }
    }
  }
  walk(store.zoneTree)
  return results
})

function onMapZoneClick(zone) {
  mapSelectedZoneId.value = zone.id
  mapSelectedZoneIds.value = [zone.id]
}

function onMapZoneDblClick(zone) {
  if (zone._tree?.children?.length) {
    onMapDrillDown(zone._tree)
  }
}

function onMapDrillDown(zone) {
  mapBreadcrumb.value = [...mapBreadcrumb.value, { id: zone.id, name: zone.name }]
  mapFocusZoneId.value = zone.id
  mapSelectedZoneId.value = null
  mapSelectedZoneIds.value = []
}

function onMapDrillUp(targetId) {
  if (targetId === null) {
    mapFocusZoneId.value = null
    mapBreadcrumb.value = []
  } else {
    const idx = mapBreadcrumb.value.findIndex(c => c.id === targetId)
    if (idx >= 0) {
      mapBreadcrumb.value = mapBreadcrumb.value.slice(0, idx + 1)
      mapFocusZoneId.value = targetId
    }
  }
  mapSelectedZoneId.value = null
  mapSelectedZoneIds.value = []
}

function onSearchDevicesInZone(zone) {
  const zoneId = zone.id
  const zoneName = zone.name || zone.code || `#${zoneId}`
  const allZoneIds = [zoneId]
  const queue = [zoneId]
  while (queue.length) {
    const id = queue.shift()
    const children = store.zones.filter(z => z.parent_id === id)
    for (const ch of children) {
      allZoneIds.push(ch.id)
      queue.push(ch.id)
    }
  }
  deviceZoneFilter.value = allZoneIds
  mapHighlightZoneIds.value = []
  tab.value = 'devices'
  const count = store.devices.filter(d => allZoneIds.includes(d.zone_id)).length
  $q.notify({ type: 'info', message: `${t('inventory.showingDevices')} ${count} ${t('inventory.devicesCount')} ${t('inventory.inZone')} "${zoneName}"` })
}

function onMapSelectionChange(ids) {
  mapSelectedZoneIds.value = ids
}

const mapSelectedZones = computed(() => {
  return mapSelectedZoneIds.value.map(id => store.zones.find(z => z.id === id)).filter(Boolean)
})

const selectedLocationZones = computed(() => {
  return selectedLocationIds.value.map(id => store.zones.find(z => z.id === id)).filter(Boolean)
})

function openZoneProperties(zone) {
  zoneDialogTarget.value = zone._tree || zone
  zoneDialogOpen.value = true
}

// From the 3D tab's data check: open the location or product that needs fixing.
function openZoneById(zoneId) {
  const zone = store.zones.find(z => z.id === zoneId)
  if (zone) openZoneProperties(zone)
}

function openProductEditorById(productId) {
  const product = store.products.find(p => p.id === productId)
  if (product) openEditProduct(product)
}

function onAlignZones(alignment) {
  const ids = mapHighlightZoneIds.value.length ? mapHighlightZoneIds.value : mapSelectedZoneIds.value
  if (ids.length < 2) {
    $q.notify({ type: 'warning', message: 'Select 2 or more zones to align' })
    return
  }
  const zones = ids.map(id => store.zones.find(z => z.id === id)).filter(Boolean)
  if (zones.length < 2) return
  const axes = { 'left': 'pos_x', 'center-h': 'pos_x', 'right': 'pos_x', 'top': 'pos_y', 'center-v': 'pos_y', 'bottom': 'pos_y' }
  const axis = axes[alignment]
  if (!axis) return
  const vals = zones.map(z => z[axis] ?? 0)
  let target
  if (alignment === 'left') target = Math.min(...vals)
  else if (alignment === 'right') target = Math.max(...vals)
  else if (alignment === 'top') target = Math.min(...vals)
  else if (alignment === 'bottom') target = Math.max(...vals)
  else target = Math.round(vals.reduce((a, b) => a + b, 0) / vals.length)
  for (const z of zones) {
    store.updateZoneLayout(z.id, { [axis]: target })
  }
  $q.notify({ type: 'positive', message: `Aligned ${zones.length} zones` })
}

function onDistributeZones(direction) {
  const ids = mapHighlightZoneIds.value.length ? mapHighlightZoneIds.value : mapSelectedZoneIds.value
  if (ids.length < 3) {
    $q.notify({ type: 'warning', message: 'Select 3 or more zones to distribute' })
    return
  }
  const zones = ids.map(id => store.zones.find(z => z.id === id)).filter(Boolean)
  if (zones.length < 3) return
  const axis = direction === 'horizontal' ? 'pos_x' : 'pos_y'
  const sizeKey = direction === 'horizontal' ? 'map_width' : 'map_depth'
  const sorted = [...zones].sort((a, b) => (a[axis] ?? 0) - (b[axis] ?? 0))
  const first = sorted[0][axis] ?? 0
  const last = sorted[sorted.length - 1][axis] ?? 0
  const totalSize = sorted.reduce((sum, z) => sum + (z[sizeKey] ?? 100), 0)
  const gap = ((last - first) - totalSize) / (sorted.length - 1)
  let pos = first
  for (const z of sorted) {
    store.updateZoneLayout(z.id, { [axis]: Math.round(pos) })
    pos += (z[sizeKey] ?? 100) + gap
  }
  $q.notify({ type: 'positive', message: `Distributed ${zones.length} zones` })
}

async function onMapZoneMove(layout) {
  try {
    const payload = { id: layout.id }
    for (const key of ['pos_x', 'pos_y', 'pos_z', 'map_width', 'map_depth', 'map_height']) {
      if (layout[key] != null) payload[key] = layout[key]
    }
    const oldZone = (store.zones || []).find(z => z.id === layout.id)
    const oldPositions = {}
    if (oldZone) {
      for (const key of ['pos_x', 'pos_y', 'pos_z']) {
        oldPositions[key] = oldZone[key]
      }
    }
    await store.updateZoneLayout(layout.id, payload)
    if (oldZone) {
      const deltas = {}
      for (const key of ['pos_x', 'pos_y', 'pos_z']) {
        if (layout[key] != null && oldPositions[key] != null) {
          deltas[key] = layout[key] - oldPositions[key]
        }
      }
      if (Object.keys(deltas).length > 0) {
        const childItems = []
        function collectDescendants(parentId) {
          for (const z of store.zones || []) {
            if (z.parent_id === parentId) {
              const item = { id: z.id }
              let hasDelta = false
              for (const key of ['pos_x', 'pos_y', 'pos_z']) {
                if (deltas[key] != null && z[key] != null) {
                  item[key] = z[key] + deltas[key]
                  hasDelta = true
                }
              }
              if (hasDelta) childItems.push(item)
              collectDescendants(z.id)
            }
          }
        }
        collectDescendants(layout.id)
        if (childItems.length) {
          await store.bulkUpdateZoneLayout(childItems)
        }
      }
    }
  } catch (err) {
    $q.notify({ type: 'negative', message: 'Failed to save zone position' })
  }
}

async function onMapZoneResize(layout) {
  try {
    const payload = { id: layout.id }
    for (const key of ['pos_x', 'pos_y', 'pos_z', 'map_width', 'map_depth', 'map_height']) {
      if (layout[key] != null) payload[key] = layout[key]
    }
    await store.updateZoneLayout(layout.id, payload)
  } catch (err) {
    $q.notify({ type: 'negative', message: 'Failed to save zone size' })
  }
}

function highlightMapZone(zone) {
  if (!mapHighlightZoneIds.value.includes(zone.id)) {
    mapHighlightZoneIds.value = [...mapHighlightZoneIds.value, zone.id]
  }
  mapSelectedZoneId.value = zone.id
}

function onBulkZonesSaved() {
  mapSelectedZoneIds.value = []
  selectedLocationIds.value = []
}

function onGenerateShelvesSaved() {
  mapSelectedZoneIds.value = []
  selectedLocationIds.value = []
}

function openBulkEditFromMap() {
  bulkEditTargetZones.value = mapSelectedZones.value
  bulkZoneDialogOpen.value = true
}

function openBulkEditFromTree() {
  bulkEditTargetZones.value = selectedLocationZones.value
  bulkZoneDialogOpen.value = true
}

function openGenerateShelvesFromMap() {
  generateShelvesTargetRacks.value = mapSelectedZones.value
  generateShelvesDialogOpen.value = true
}

function openGenerateShelvesFromTree() {
  generateShelvesTargetRacks.value = selectedLocationZones.value
  generateShelvesDialogOpen.value = true
}

async function addBinToShelf(shelf) {
  const shelfZone = shelf._tree || shelf
  const shelfWidth = shelfZone.map_width || 115
  const shelfDepth = shelfZone.map_depth || 75
  const binWidth = Math.round(shelfWidth * 0.45)
  const binDepth = Math.round(shelfDepth * 0.45)
  const code = `${shelfZone.code}-BIN-1`
  const name = `Bin 1`
  const rot = shelfZone.rotation || 0
  const rotated = rot === 90 || rot === 270
  let pos_x, pos_y
  if (rotated) {
    pos_x = Math.round((shelfZone.pos_x ?? 0) + (shelfWidth - binWidth) / 2)
    pos_y = Math.round((shelfZone.pos_y ?? 0) + (shelfDepth - binDepth) / 2)
  } else {
    pos_x = shelfZone.pos_x ?? 0
    pos_y = shelfZone.pos_y ?? 0
  }
  try {
    await store.createZone({
      code,
      name,
      zone_type: 'bin',
      parent_id: shelfZone.id,
      is_active: true,
      pos_x,
      pos_y,
      pos_z: Math.round((shelfZone.pos_z ?? 0) + (shelfZone.map_height || 0)),
      map_width: binWidth,
      map_depth: binDepth,
      map_height: 12,
      rotation: shelfZone.rotation ?? 0,
    })
    $q.notify({ type: 'positive', message: `Added ${name} to ${shelfZone.name}` })
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || 'Failed to add bin' })
  }
}

async function placeBinOnShelf(bin) {
  const binZone = bin._tree || bin
  const parentId = binZone.parent_id
  if (!parentId) {
    $q.notify({ type: 'warning', message: 'Bin has no parent shelf' })
    return
  }
  const parent = store.zones.find(z => z.id === parentId)
  if (!parent || parent.zone_type !== 'shelf') {
    $q.notify({ type: 'warning', message: 'Parent is not a shelf' })
    return
  }
  const siblings = store.zones.filter(z => z.parent_id === parentId && z.id !== binZone.id)
  const count = siblings.length + 1
  const idx = siblings.length
  const rot = parent.rotation || 0
  const rotated = rot === 90 || rot === 270
  let pos_x, pos_y
  if (rotated) {
    pos_x = Math.round((parent.pos_x ?? 0) + ((parent.map_width || 0) - (binZone.map_width || 0)) / 2)
    const shelfCenterY = (parent.pos_y ?? 0) + (parent.map_depth || 0) / 2
    const totalVisualH = count * (binZone.map_width || 0)
    const binVisualCenterY = shelfCenterY - totalVisualH / 2 + idx * (binZone.map_width || 0) + (binZone.map_width || 0) / 2
    pos_y = Math.round(binVisualCenterY - (binZone.map_depth || 0) / 2)
  } else {
    const totalW = count * (binZone.map_width || 0)
    const startEdge = (parent.pos_x ?? 0) + ((parent.map_width || 0) - totalW) / 2
    pos_x = Math.round(startEdge + idx * (binZone.map_width || 0))
    pos_y = parent.pos_y ?? 0
  }
  try {
    await store.updateZone(binZone.id, {
      pos_x,
      pos_y,
      pos_z: Math.round((parent.pos_z ?? 0) + (parent.map_height || 0)),
      rotation: parent.rotation ?? 0,
    })
    $q.notify({ type: 'positive', message: `Placed ${binZone.name} on ${parent.name}` })
  } catch (err) {
    $q.notify({ type: 'negative', message: err?.response?.data?.detail || 'Failed to place bin' })
  }
}

const bulkCreateDialogOpen = ref(false)
const bulkCreateParent = ref(null)

function tr(key, fallback) {
  try {
    const val = t(key)
    if (!val || val === key) return fallback || key
    return val
  } catch (e) {
    return fallback || key
  }
}

function openBulkCreateSubzones(node) {
  bulkCreateParent.value = node
  bulkCreateDialogOpen.value = true
}

const deleteCategoryDialogOpen = ref(false)
const deleteCategoryTarget = ref(null)
const draggingCategoryId = ref(null)
const draggingLocationId = ref(null)

const quickCreateDialogOpen = ref(false)
const quickCreateTargetProduct = ref(null)

function openQuickCreateDevices(product) {
  quickCreateTargetProduct.value = product
  quickCreateDialogOpen.value = true
}

function onQuickCreateDone() {
  quickCreateTargetProduct.value = null
}

const importDialogOpen = ref(false)

const bulkDeleteDialogOpen = ref(false)

function selectNodeAndChildren(node) {
  const ids = []
  function walk(n) {
    ids.push(n.id)
    for (const c of n.children || []) walk(c)
  }
  walk(node)
  selectedLocationIds.value = ids
}

function openImportDialog() {
  importDialogOpen.value = true
}

function onImportDone() {
  loadAll()
}

function onBulkDeleteLocationsDone() {
  selectedLocationIds.value = []
}

function confirmDeleteCategory(category) {
  deleteCategoryTarget.value = category
  deleteCategoryDialogOpen.value = true
}

function onCategoryDragStart(category) {
  draggingCategoryId.value = category.id
}

function onCategoryDragEnd() {
  draggingCategoryId.value = null
}

async function onCategoryDropOnRow(targetCategory) {
  if (!draggingCategoryId.value || draggingCategoryId.value === targetCategory.id) return
  const draggedCategory = store.categories.find(category => category.id === draggingCategoryId.value)
  if (!draggedCategory) return

  const sameParent = draggedCategory.parent_id === targetCategory.parent_id
  const payload = sameParent ? { parent_id: targetCategory.parent_id, before_id: targetCategory.id } : { parent_id: targetCategory.id, before_id: null }

  try {
    await store.moveCategory(draggedCategory.id, payload)
    $q.notify({ type: 'positive', message: sameParent ? 'Category reordered' : 'Category moved under new parent' })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || 'Move failed' })
  } finally {
    draggingCategoryId.value = null
  }
}

async function onCategoryDropToRoot() {
  if (!draggingCategoryId.value) return
  try {
    await store.moveCategory(draggingCategoryId.value, { parent_id: null, before_id: null })
    $q.notify({ type: 'positive', message: 'Category moved to root' })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || 'Move failed' })
  } finally {
    draggingCategoryId.value = null
  }
}

function onLocationDragStart(zone) {
  draggingLocationId.value = zone.id
}

function onLocationDragEnd() {
  draggingLocationId.value = null
}

async function onLocationDropOnRow(targetZone) {
  if (!draggingLocationId.value || draggingLocationId.value === targetZone.id) return
  const draggedZone = store.zones.find(zone => zone.id === draggingLocationId.value)
  if (!draggedZone) return

  const sameParent = draggedZone.parent_id === targetZone.parent_id
  const payload = sameParent ? { parent_id: targetZone.parent_id, before_id: targetZone.id } : { parent_id: targetZone.id, before_id: null }

  try {
    await store.moveZone(draggedZone.id, payload)
    $q.notify({ type: 'positive', message: sameParent ? 'Location reordered' : 'Location moved under new parent' })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || 'Move failed' })
  } finally {
    draggingLocationId.value = null
  }
}

async function onLocationDropToRoot() {
  if (!draggingLocationId.value) return
  try {
    await store.moveZone(draggingLocationId.value, { parent_id: null, before_id: null })
    $q.notify({ type: 'positive', message: 'Location moved to root' })
  } catch (error) {
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || 'Move failed' })
  } finally {
    draggingLocationId.value = null
  }
}
</script>

<style scoped>
.availability-heat-cell {
  min-width: 98px;
  border-radius: 8px;
  padding: 3px 8px;
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.availability-heat-value {
  font-weight: 700;
  line-height: 1;
}

.availability-heat-ratio {
  font-size: 11px;
  line-height: 1;
  opacity: 0.9;
}

.inventory-cell-ellipsis {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inventory-products-table :deep(th:last-child),
.inventory-products-table :deep(td:last-child) {
  position: sticky;
  right: 0;
  z-index: 2;
  background: inherit;
}

.inventory-products-table :deep(th:last-child) {
  z-index: 3;
}

:global(body.body--dark) .inventory-products-table :deep(th:last-child),
:global(body.body--dark) .inventory-products-table :deep(td:last-child) {
  background: #1f1f1f;
}

.inventory-action-contrast {
  border: 1px solid rgba(18, 142, 197, 0.42);
  background: rgba(18, 142, 197, 0.08);
}

.device-capture-card {
  background: linear-gradient(155deg, rgba(24, 34, 40, 0.97), rgba(17, 24, 29, 0.96));
  border: 1px solid rgba(63, 135, 63, 0.26);
  border-radius: 18px;
}

.device-capture-icon-wrap {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 66px;
  height: 66px;
  border-radius: 16px;
  background: linear-gradient(135deg, var(--ec-primary), #2f6b30);
}

.device-capture-camera-wrap {
  position: relative;
  border: 1px solid rgba(63, 135, 63, 0.36);
  border-radius: 12px;
  overflow: hidden;
  background: #000;
}

.device-capture-video {
  width: 100%;
  height: 260px;
  object-fit: cover;
}

.device-capture-nfc-wrap {
  border: 1px dashed rgba(63, 135, 63, 0.42);
  border-radius: 12px;
  padding: 20px;
  background: rgba(63, 135, 63, 0.07);
}

:global(body.body--dark) .inventory-action-contrast {
  border-color: rgba(129, 186, 165, 0.7);
  background: rgba(74, 122, 104, 0.24);
  color: #cfe7dd !important;
  box-shadow: 0 0 0 1px rgba(129, 186, 165, 0.22) inset;
}

:global(body.q-dark) .inventory-action-contrast {
  border-color: rgba(129, 186, 165, 0.7);
  background: rgba(74, 122, 104, 0.24);
  color: #cfe7dd !important;
  box-shadow: 0 0 0 1px rgba(129, 186, 165, 0.22) inset;
}

.comment-bubble {
  background: #f5f5f5;
  border-radius: 6px;
  padding: 6px 10px;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 0.85rem;
  line-height: 1.4;
}

</style>

<style lang="scss">
body.body--dark .comment-bubble {
  background: #333;
}
</style>

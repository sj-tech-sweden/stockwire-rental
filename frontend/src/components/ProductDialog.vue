<template>
  <q-dialog :model-value="modelValue" persistent :maximized="isPhone" @update:model-value="emit('update:modelValue', $event)">
    <q-card :style="isPhone ? 'width: 100vw; max-width: 100vw; height: 100vh' : 'min-width: 760px; max-width: 95vw'" class="ec-card">
      <q-card-section class="row items-center q-gutter-sm">
        <div class="text-h6">{{ productEditing ? t('inventory.editProduct') : t('inventory.newProduct') }}</div>
        <q-space />
        <template v-if="productEditing?.id">
          <AutoSaveStatus :session-key="autoForm.key.value" />
          <UndoRedoBar :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" @history="autoHistoryOpen = true" />
        </template>
      </q-card-section>
      <q-card-section class="q-pt-none" :style="isPhone ? 'max-height: calc(100vh - 140px); overflow: auto;' : ''">
        <q-form ref="productFormRef" @submit.prevent="saveProduct">
          <div class="text-subtitle2 q-mb-sm">{{ t('inventory.identity') }}</div>
          <div class="row q-col-gutter-sm">
            <div class="col-12 col-md-4">
              <q-input v-model="productForm.sku" v-on="autoForm.typed('sku')" :label="t('inventory.sku')" outlined dense :rules="[v => !!v || t('common.required')]">
                <template #append>
                  <q-btn flat dense no-caps color="primary" icon="autorenew" :label="t('inventory.generate')" :loading="generatingProductSku" @click="generateProductSku(true)" />
                </template>
              </q-input>
            </div>
            <div class="col-12 col-md-2">
              <q-input v-model="productSkuPrefix" :label="t('inventory.skuPrefix')" outlined dense :hint="t('inventory.skuPrefixHint')" />
            </div>
            <div class="col-12 col-md-8"><q-input v-model="productForm.name" v-on="autoForm.typed('name')" :label="t('inventory.name')" outlined dense :rules="[v => !!v || t('common.required')]" /></div>
            <div class="col-12 col-md-4">
              <q-select v-model="productForm.product_type" v-on="autoForm.discrete('product_type')" :options="productTypeOptions" :label="t('inventory.type')" outlined dense emit-value map-options />
            </div>
            <div class="col-12 col-md-8">
              <q-select
                v-model="productForm.category_id"
                v-on="autoForm.discrete('category_id')"
                :options="categorySelectOptions"
                :label="t('inventory.category')"
                outlined
                dense
                clearable
                use-input
                fill-input
                input-debounce="0"
                emit-value
                map-options
                @filter="filterCategoryOptions"
              />
            </div>
            <div class="col-12 col-md-4">
              <q-select
                v-model="productForm.tracking_mode"
                v-on="autoForm.discrete('tracking_mode')"
                :options="trackingModeOptions"
                :label="t('bulkStock.trackingMode')"
                :hint="productForm.product_type === 'consumable' ? t('bulkStock.consumableAlwaysBulk') : t('bulkStock.trackingModeHint')"
                :disable="!trackingModeEditable"
                outlined
                dense
                emit-value
                map-options
              />
            </div>
            <div class="col-12 col-md-4">
              <q-input v-model="productForm.supplier_name" v-on="autoForm.typed('supplier_name')" :label="t('customers.supplier')" outlined dense />
            </div>
            <div class="col-12 col-md-4">
              <q-select
                v-model="productForm.owner_crew_id" v-on="autoForm.discrete('owner_crew_id')"
                :label="t('inventory.owner')"
                :options="ownerCrewSearch.options.value" use-input input-debounce="0" @filter="ownerCrewSearch.onFilter"
                outlined dense clearable emit-value map-options
                :hint="t('inventory.ownerHint')"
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
            <div class="col-12" v-if="productDeviceOwnershipSummary">
              <div class="text-caption text-grey-7">
                <span v-if="productDeviceOwnershipSummary.inherited">{{ t('inventory.ownershipSummaryInherited') }}: {{ productDeviceOwnershipSummary.inherited }}</span>
                <span v-if="productDeviceOwnershipSummary.inherited && productDeviceOwnershipSummary.custom"> · </span>
                <span v-if="productDeviceOwnershipSummary.custom">{{ t('inventory.ownershipSummaryCustom') }}: {{ productDeviceOwnershipSummary.custom }}</span>
                <span v-if="!productDeviceOwnershipSummary.inherited && !productDeviceOwnershipSummary.custom">{{ t('inventory.noOwner') }}</span>
              </div>
            </div>
          </div>

          <div class="row items-center q-col-gutter-sm q-my-md">
            <div class="col-auto">
              <q-img
                v-if="productImageUrl"
                :src="productImageUrl"
                style="width: 80px; height: 80px; border-radius: 8px"
                fit="cover"
              >
                <template #error>
                  <div class="absolute-full flex flex-center bg-grey-3">
                    <q-icon name="broken_image" color="grey-6" size="24px" />
                  </div>
                </template>
              </q-img>
              <q-avatar v-else color="grey-3" text-color="grey-6" size="80px">
                <q-icon name="inventory_2" size="36px" />
              </q-avatar>
            </div>
            <div class="col">
              <div class="text-subtitle2 q-mb-xs">{{ t('inventory.productImage') }}</div>
              <q-file
                v-model="productImageFile"
                accept="image/*"
                outlined
                dense
                :label="t('inventory.uploadImage')"
                @update:model-value="onProductImageSelected"
              >
                <template #prepend><q-icon name="image" /></template>
                <template #append>
                  <q-btn v-if="productImageFile || productImageUrl" flat dense round icon="close" :aria-label="t('app.actions.remove')" size="sm" @click.stop="clearProductImage" />
                </template>
              </q-file>
            </div>
          </div>

          <q-separator class="q-my-md" />
          <div class="text-subtitle2 q-mb-sm">{{ t('inventory.brandAndManufacturer') }}</div>
          <div class="row q-col-gutter-sm">
            <div class="col-12 col-md-4">
              <q-select
                v-model="productForm.brand"
                :options="brandSelectOptions"
                :label="t('inventory.brand')"
                outlined
                dense
                use-input
                fill-input
                input-debounce="0"
                emit-value
                map-options
                @filter="filterBrandOptions"
                @new-value="onNewBrandValue"
                @update:model-value="onBrandChanged"
              />
            </div>
            <div class="col-12 col-md-4">
              <q-select
                v-model="productForm.manufacturer"
                :options="manufacturerSelectOptions"
                :label="t('inventory.manufacturer')"
                outlined
                dense
                use-input
                fill-input
                input-debounce="0"
                emit-value
                map-options
                @filter="filterManufacturerOptions"
                @new-value="onNewManufacturerValue"
                @update:model-value="onManufacturerChanged"
              />
            </div>
            <div class="col-12 col-md-4"><q-input v-model="productForm.brand_url" type="url" :label="t('inventory.brandLink')" outlined dense /></div>
            <div class="col-12 col-md-4"><q-input v-model="productForm.manufacturer_url" type="url" :label="t('inventory.manufacturerLink')" outlined dense /></div>
          </div>

          <q-separator class="q-my-md" />
          <div class="text-subtitle2 q-mb-sm">{{ t('inventory.commercialAndMaintenance') }}</div>
          <div class="row q-col-gutter-sm">
            <div v-if="authStore.canSeeFinances" class="col-12 col-md-4">
              <CalcInput live nullable
                v-model="productForm.daily_rate"
                v-on="autoForm.typed('daily_rate')"
                :label="t('inventory.dailyRate')"
                :suffix="activeCurrencyCode"
                :hint="currencyHelperText"
                outlined
                dense
              />
            </div>
            <div v-if="authStore.canSeeFinances" class="col-12 col-md-4">
              <CalcInput live nullable
                v-model="productForm.replace_cost"
                v-on="autoForm.typed('replace_cost')"
                :label="t('inventory.replacementCost')"
                :suffix="activeCurrencyCode"
                :hint="currencyHelperText"
                outlined
                dense
              />
            </div>
            <div class="col-12 col-md-4"><CalcInput live integer nullable v-model="productForm.maintenance_interval_days" v-on="autoForm.typed('maintenance_interval_days')" :label="t('inventory.maintenanceInterval', { unit: t('inventory.unitDays') })" :suffix="t('inventory.unitDays')" outlined dense /></div>
            <div class="col-12 col-md-4"><CalcInput live nullable v-model="productForm.power_consumption_watts" v-on="autoForm.typed('power_consumption_watts')" :label="t('inventory.power', { unit: t('inventory.unitWatts') })" :suffix="t('inventory.unitWatts')" outlined dense /></div>
          </div>
          <div class="row q-col-gutter-sm q-mt-sm">
            <div class="col-12">
              <q-toggle v-model="productForm.is_public" v-on="autoForm.discrete('is_public')" :label="t('inventory.isPublic')" />
              <q-toggle
                v-if="productForm.tracking_mode !== 'bulk'"
                v-model="productForm.inspect_on_return"
                v-on="autoForm.discrete('inspect_on_return')"
                :label="t('returns.inspectOnReturn')"
              >
                <q-tooltip>{{ t('returns.inspectOnReturnHint') }}</q-tooltip>
              </q-toggle>
            </div>
          </div>

          <q-separator class="q-my-md" />
          <div class="text-subtitle2 q-mb-sm">{{ t('inventory.physicalSpecs') }}</div>
          <div class="row q-col-gutter-sm">
            <div class="col-12 col-md-4"><CalcInput live nullable v-model="productForm.weight_kg" v-on="autoForm.typed('weight_kg')" :label="t('inventory.weight', { unit: t('inventory.unitKg') })" :suffix="t('inventory.unitKg')" outlined dense /></div>
            <div class="col-12 col-md-3"><CalcInput live nullable v-model="productForm.height_cm" v-on="autoForm.typed('height_cm')" :label="t('inventory.height', { unit: t('inventory.unitCm') })" :suffix="t('inventory.unitCm')" outlined dense /></div>
            <div class="col-12 col-md-3"><CalcInput live nullable v-model="productForm.width_cm" v-on="autoForm.typed('width_cm')" :label="t('inventory.width', { unit: t('inventory.unitCm') })" :suffix="t('inventory.unitCm')" outlined dense /></div>
            <div class="col-12 col-md-3"><CalcInput live nullable v-model="productForm.depth_cm" v-on="autoForm.typed('depth_cm')" :label="t('inventory.depth', { unit: t('inventory.unitCm') })" :suffix="t('inventory.unitCm')" outlined dense /></div>
            <div class="col-12 col-md-3" />

            <div v-if="productEditing?.id > 0" class="col-12 q-mt-sm">
              <q-expansion-item v-model="modelExpanded" icon="view_in_ar" :label="t('inventory.models.title')" dense header-class="rounded-borders" data-test="product-model">
                <div class="q-pa-sm">
                  <ProductModelField v-if="modelExpanded" scope="product" :ref-id="productEditing.id" :product="productForm" />
                </div>
              </q-expansion-item>
            </div>

            <div class="col-12 q-mt-sm">
              <q-separator class="q-my-md" />
              <q-expansion-item
                v-model="suppliersExpanded"
                icon="local_shipping"
                :label="t('customers.suppliers')"
                dense
                header-class="rounded-borders"
              >
                <div class="text-caption text-grey-7 q-mb-sm">{{ t('inventory.suppliersHelp') }}</div>
                <div class="row q-col-gutter-sm items-end q-mb-sm">
                  <div class="col-12 col-md-5">
                    <SupplierPickerInline
                      v-model="newSupplierId"
                      :label="t('customers.supplier')"
                      supplier-type="product"
                    />
                  </div>
                  <div class="col-6 col-md-2">
                    <CalcInput live integer nullable v-model="newSupplierLeadTime" :min="0" :label="t('inventory.leadTime', { unit: t('inventory.unitDays') })" :suffix="t('inventory.unitDays')" outlined dense />
                  </div>
                  <div class="col-6 col-md-2">
                    <CalcInput live nullable v-model="newSupplierUnitCost" :min="0" :label="t('inventory.unitCost')" outlined dense />
                  </div>
                  <div class="col-6 col-md-2">
                    <q-toggle v-model="newSupplierIsPrimary" :label="t('inventory.primary')" color="primary" />
                  </div>
                  <div class="col-6 col-md-1">
                    <q-btn color="primary" unelevated icon="add" :aria-label="t('app.actions.add')" @click="addSupplierRow" />
                  </div>
                </div>

                <q-list bordered separator class="rounded-borders">
                  <q-item v-for="row in productForm.suppliers" :key="`sup-${row.supplier_id}`">
                    <q-item-section side>
                      <q-btn
                        flat dense :icon="row.is_primary ? 'star' : 'star_border'" :aria-label="row.is_primary ? t('inventory.demoteToSecondary') : t('inventory.promoteToPrimary')"
                        :color="row.is_primary ? 'amber' : 'grey'"
                        @click="togglePrimarySupplier(row.supplier_id)"
                      >
                        <q-tooltip>{{ row.is_primary ? t('inventory.demoteToSecondary') : t('inventory.promoteToPrimary') }}</q-tooltip>
                      </q-btn>
                    </q-item-section>
                    <q-item-section v-if="editingSupplierId !== row.supplier_id">
                      <q-item-label :class="{ 'text-bold': row.is_primary }">{{ supplierNameById(row.supplier_id) }}</q-item-label>
                      <q-item-label caption>
                        {{ row.is_primary ? t('inventory.primary') : t('inventory.secondary') }}
                        <span v-if="row.lead_time_days"> · {{ row.lead_time_days }} {{ t('inventory.unitDays') }}</span>
                        <span v-if="row.unit_cost"> · {{ row.unit_cost }} {{ activeCurrencyCode }}</span>
                      </q-item-label>
                      <div v-if="row.vendor_product" class="q-mt-xs row items-center q-gutter-x-sm no-wrap overflow-auto">
                        <q-icon name="inventory_2" size="xs" color="grey-7" />
                        <span class="text-caption">
                          {{ row.vendor_product.name }}
                          <span v-if="row.vendor_product.unit_cost != null"> · {{ row.vendor_product.unit_cost }} {{ row.vendor_product.currency }}</span>
                          <span v-if="row.vendor_product.stock_quantity != null"> · {{ t('vendorCatalog.stock') }}: {{ row.vendor_product.stock_quantity }}</span>
                        </span>
                        <a v-if="row.vendor_product.product_url" :href="row.vendor_product.product_url" target="_blank" rel="noopener" class="text-caption text-primary">{{ t('inventory.openVendorLink') }}</a>
                        <q-btn v-if="modulesStore.isOn('purchasing')" flat dense size="sm" color="primary" icon="local_shipping" :label="t('inventory.reorder')" :disable="!productEditing || !row.id" @click="reorderSupplier(row)" />
                        <q-btn flat dense size="sm" color="grey" icon="link_off" :aria-label="t('app.actions.unlink')" @click="unlinkVendorItem(row.supplier_id)" />
                      </div>
                      <q-btn v-else-if="modulesStore.isOn('purchasing')" flat dense size="sm" color="primary" icon="link" :label="t('inventory.linkVendorItem')" @click="openVendorPicker(row.supplier_id)" />
                    </q-item-section>
                    <q-item-section v-else>
                      <div class="row q-col-gutter-xs items-center">
                        <div class="col-auto">
                          <CalcInput live integer nullable v-model="editLeadTime" :min="0" :label="t('inventory.leadTime', { unit: t('inventory.unitDays') })" :suffix="t('inventory.unitDays')" outlined dense style="width: 140px" />
                        </div>
                        <div class="col-auto">
                          <CalcInput live nullable v-model="editUnitCost" :min="0" :label="t('inventory.unitCost')" outlined dense style="width: 120px" />
                        </div>
                        <div class="col-auto">
                          <q-btn flat dense icon="check" :aria-label="t('app.actions.save')" color="positive" @click="saveEditSupplier" />
                          <q-btn flat dense icon="close" :aria-label="t('app.actions.cancel')" color="grey" @click="cancelEditSupplier" />
                        </div>
                      </div>
                    </q-item-section>
                    <q-item-section side>
                      <div class="row items-center no-wrap">
                        <q-btn flat dense icon="edit" :aria-label="t('inventory.editLeadTimeCost')" color="grey" @click="startEditSupplier(row)">
                          <q-tooltip>{{ t('inventory.editLeadTimeCost') }}</q-tooltip>
                        </q-btn>
                        <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeSupplierRow(row.supplier_id)" />
                      </div>
                    </q-item-section>
                  </q-item>
                  <q-item v-if="!productForm.suppliers.length">
                    <q-item-section>
                      <q-item-label caption>{{ t('inventory.noSuppliersLinked') }}</q-item-label>
                    </q-item-section>
                  </q-item>
                </q-list>
              </q-expansion-item>
            </div>

            <div class="col-12 q-mt-sm">
              <q-separator class="q-my-md" />
              <div class="text-subtitle2 q-mb-sm">{{ t('inventory.reorderSettings') }}</div>
              <div class="row q-col-gutter-sm">
                <div class="col-12 col-md-4">
                  <CalcInput live integer nullable v-model="productForm.min_stock_level" :min="0" :label="t('inventory.minStockLevel')" outlined dense :hint="t('inventory.minStockHint')" />
                </div>
                <div class="col-12 col-md-4">
                  <CalcInput live integer v-model="productForm.min_order_qty" :min="1" :label="t('inventory.minOrderQty')" outlined dense :hint="t('inventory.minOrderHint')" />
                </div>
              </div>
            </div>

            <div class="col-12 q-mt-sm">
              <q-separator class="q-my-md" />
              <q-expansion-item
                v-model="accessoriesExpanded"
                icon="extension"
                :label="t('inventory.accessories')"
                dense
                header-class="rounded-borders"
              >
                <div class="text-caption text-grey-7 q-mb-sm">{{ t('inventory.accessoriesHelp') }}</div>
                <div class="row q-col-gutter-sm items-end q-mb-sm">
                  <div class="col-12 col-md-7">
                    <q-select
                      v-model="newAccessoryProductId"
                      :options="filteredAccessoryProductOptions"
                      :label="t('inventory.accessoryProduct')"
                      outlined
                      dense
                      emit-value
                      map-options
                      use-input
                      fill-input
                      input-debounce="0"
                      @filter="filterAccessoryProductOptions"
                    />
                  </div>
                  <div class="col-auto">
                    <q-btn flat dense icon="add_circle" color="primary" :aria-label="t('inventory.newAccessory')" @click="enterAssociationMode('accessory')" />
                  </div>
                  <div class="col-6 col-md-2">
                    <CalcInput live integer v-model="newAccessoryQty" :min="1" :label="t('inventory.qty')" outlined dense />
                  </div>
                  <div class="col-6 col-md-1">
                    <q-toggle v-model="newAccessoryRequired" :label="t('inventory.required')" color="primary" />
                  </div>
                  <div class="col-6 col-md-1">
                    <q-toggle v-model="newAccessoryScannable" :label="t('inventory.scan')" color="secondary" />
                  </div>
                  <div class="col-6 col-md-1">
                    <q-btn color="primary" unelevated icon="add" :aria-label="t('app.actions.add')" @click="addAccessoryRow" />
                  </div>
                </div>

                <q-list bordered separator class="rounded-borders">
                  <q-item v-for="row in productForm.accessories" :key="`acc-${row.accessory_product_id}`">
                    <q-item-section>
                      <q-item-label>{{ productNameById(row.accessory_product_id) }}</q-item-label>
                      <q-item-label caption>{{ row.required ? 'Required' : 'Optional' }} · Qty {{ row.quantity }} · {{ row.is_scannable ? 'Scannable' : 'Inspection' }}</q-item-label>
                    </q-item-section>
                    <q-item-section side>
                      <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeAccessoryRow(row.accessory_product_id)" />
                    </q-item-section>
                  </q-item>
                  <q-item v-if="!productForm.accessories.length">
                    <q-item-section>
                      <q-item-label caption>{{ t('inventory.noAccessoriesConfigured') }}</q-item-label>
                    </q-item-section>
                  </q-item>
                </q-list>
              </q-expansion-item>
            </div>

            <div class="col-12 q-mt-sm">
              <q-separator class="q-my-md" />
              <q-expansion-item
                v-model="componentsExpanded"
                icon="widgets"
                :label="t('inventory.components')"
                dense
                header-class="rounded-borders"
              >
                <div class="text-caption text-grey-7 q-mb-sm">{{ t('inventory.componentsHelp') }}</div>
                <div class="row q-col-gutter-sm items-end q-mb-sm">
                  <div class="col-12 col-md-9">
                    <q-select
                      v-model="newComponentProductId"
                      :options="filteredComponentProductOptions"
                      :label="t('inventory.componentProduct')"
                      outlined
                      dense
                      emit-value
                      map-options
                      use-input
                      fill-input
                      input-debounce="0"
                      @filter="filterComponentProductOptions"
                    />
                  </div>
                  <div class="col-auto">
                    <q-btn flat dense icon="add_circle" color="primary" :aria-label="t('inventory.newComponent')" @click="enterAssociationMode('component')" />
                  </div>
                  <div class="col-6 col-md-2">
                    <CalcInput live integer v-model="newComponentQty" :min="1" :label="t('inventory.qty')" outlined dense />
                  </div>
                  <div class="col-6 col-md-1">
                    <q-toggle v-model="newComponentScannable" :label="t('inventory.scan')" color="secondary" />
                  </div>
                  <div class="col-6 col-md-1">
                    <q-btn color="primary" unelevated icon="add" :aria-label="t('app.actions.add')" @click="addComponentRow" />
                  </div>
                </div>

                <q-list bordered separator class="rounded-borders">
                  <q-item v-for="row in productForm.components" :key="`cmp-${row.component_product_id}`">
                    <q-item-section>
                      <q-item-label>{{ productNameById(row.component_product_id) }}</q-item-label>
                      <q-item-label caption>Qty {{ row.quantity }} · {{ row.is_scannable ? 'Scannable' : 'Inspection' }}</q-item-label>
                    </q-item-section>
                    <q-item-section side>
                      <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" @click="removeComponentRow(row.component_product_id)" />
                    </q-item-section>
                  </q-item>
                  <q-item v-if="!productForm.components.length">
                    <q-item-section>
                      <q-item-label caption>{{ t('inventory.noComponentsConfigured') }}</q-item-label>
                    </q-item-section>
                  </q-item>
                </q-list>
              </q-expansion-item>
            </div>

            <div class="col-12 q-mt-sm">
              <q-separator class="q-my-md" />
              <div class="text-subtitle2 q-mb-sm">{{ t('inventory.linkedDevices') }}</div>
              <div class="text-caption text-grey-7 q-mb-sm">
                {{ productEditing ? `All devices linked to ${productEditing.sku}` : t('inventory.linkedDevicesHint') }}
              </div>
              <div class="row q-col-gutter-sm q-mb-sm" v-if="productEditing">
                <div class="col-auto">
                  <q-badge color="primary" text-color="white" :label="`${t('inventory.totalDevices')}: ${productLinkedDevices.length}`" />
                </div>
                <div class="col-auto">
                  <q-badge color="positive" text-color="white" :label="`${t('inventory.availableDevices')}: ${productLinkedAvailability.available}`" />
                </div>
                <div class="col-auto">
                  <q-badge color="warning" text-color="black" :label="`${t('inventory.reservedDevices')}: ${productLinkedAvailability.reserved}`" />
                </div>
                <div class="col-auto">
                  <q-badge color="info" text-color="white" :label="`${t('inventory.inUseDevices')}: ${productLinkedAvailability.in_use}`" />
                </div>
                <div class="col-auto">
                  <q-badge color="negative" text-color="white" :label="`${t('inventory.maintenanceDevices')}: ${productLinkedAvailability.maintenance}`" />
                </div>
              </div>

              <q-list v-if="productEditing" bordered separator class="rounded-borders q-mb-md">
                <q-item v-for="row in productLinkedDevices" :key="row.id">
                  <q-item-section>
                    <q-item-label>{{ row.asset_tag }}</q-item-label>
                    <q-item-label caption>
                      Status: {{ row.status }} · Condition: {{ row.condition || 'n/a' }} · Location: {{ row.case_asset_tag ? `Case: ${row.case_asset_tag}` : (zoneNameById(row.location_zone_id) || 'Unassigned') }}
                    </q-item-label>
                    <q-item-label caption v-if="row.current_job_code">Current job: {{ row.current_job_code }}</q-item-label>
                  </q-item-section>
                  <q-item-section side top>
                    <div class="row no-wrap items-center q-gutter-xs">
                      <q-btn
                        flat
                        dense
                        :round="isPhone"
                        :color="productActionColor"
                        class="inventory-action-contrast"
                        icon="inventory_2"
                        :label="isPhone ? void 0 : t('inventory.product')"
                        :aria-label="t('inventory.openProduct')"
                        @click="emit('edit-product', row.product_id)"
                      />
                      <q-btn
                        flat
                        dense
                        :round="isPhone"
                        :color="infoActionColor"
                        icon="info"
                        :label="isPhone ? void 0 : t('app.actions.info')"
                        :aria-label="t('inventory.openDeviceInfo')"
                        @click="emit('view-device', row.id)"
                      />
                      <q-btn
                        flat
                        dense
                        :round="isPhone"
                        color="primary"
                        icon="edit"
                        :label="isPhone ? void 0 : t('app.actions.edit')"
                        :aria-label="t('inventory.editDevice')"
                        @click="emit('edit-device', row.id)"
                      />
                    </div>
                  </q-item-section>
                </q-item>
                <q-item v-if="!productLinkedDevices.length">
                  <q-item-section>
                    <q-item-label caption>{{ t('inventory.noDevicesLinked') }}</q-item-label>
                  </q-item-section>
                </q-item>
              </q-list>
            </div>
          </div>
          <q-separator class="q-my-md" />
          <q-expansion-item v-model="customFieldsExpanded" icon="tune" :label="t('inventory.customFields')" dense header-class="rounded-borders">
            <div class="q-pt-sm">
              <div v-if="productFieldRows.length">
                <div v-for="field in productFieldRows" :key="field.field_definition_id" class="q-mb-sm">
                  <q-input
                    v-if="field.value_type === 'text'"
                    v-model="field.value"
                    :label="customFieldLabel(field.label)"
                    outlined
                    dense
                  />
                  <CalcInput live nullable
                    v-else-if="field.value_type === 'number'"
                    v-model="field.value"
                    :label="customFieldLabel(field.label)"
                    outlined
                    dense
                  />
                  <q-select
                    v-else-if="field.value_type === 'boolean'"
                    v-model="field.value"
                    :options="booleanValueOptions"
                    :label="customFieldLabel(field.label)"
                    outlined
                    dense
                    emit-value
                    map-options
                  />
                  <q-input
                    v-else-if="field.value_type === 'date'"
                    v-model="field.value"
                    :label="customFieldLabel(field.label)"
                    type="date"
                    outlined
                    dense
                  />
                  <q-select
                    v-else-if="field.value_type === 'select'"
                    v-model="field.value"
                    :options="(field.options || []).map(o => ({ label: customFieldOption(o), value: o }))"
                    :label="customFieldLabel(field.label)"
                    outlined
                    dense
                    clearable
                    emit-value
                    map-options
                  />
                </div>
              </div>
               <div v-else class="text-caption text-grey-7">No product custom fields defined.</div>
             </div>
           </q-expansion-item>
            <q-expansion-item v-model="specsExpanded" icon="memory" :label="t('inventory.specs')" dense header-class="rounded-borders">
              <div class="q-pt-sm">
                <div v-for="group in activeSpecGroupList" :key="group.key" class="q-mb-md">
                  <div class="row items-center q-mb-xs">
                    <div class="text-caption text-grey-8">{{ t(group.labelKey) }}</div>
                    <q-space />
                    <q-btn flat dense round icon="close" size="sm" color="grey-7" :aria-label="t('inventory.specRemoveGroup')" @click="removeSpecGroupHandler(group.key)" />
                  </div>
                  <div v-for="fieldKey in group.fields" :key="fieldKey" class="q-mb-sm">
                    <div v-if="PRODUCT_SPEC_FIELDS[fieldKey].type === 'channel_modes'" class="q-mb-sm">
                      <div class="text-caption q-mb-xs">{{ t(PRODUCT_SPEC_FIELDS[fieldKey].labelKey) }}</div>
                      <div
                        v-for="(mode, modeIndex) in getFixtureChannelModes(productForm.specs)"
                        :key="modeIndex"
                        class="row items-start q-col-gutter-sm q-mb-xs"
                      >
                        <div class="col">
                          <q-input
                            :model-value="mode.name"
                            :label="t('inventory.specFixtureChannelModeName')"
                            :rules="[val => !!String(val || '').trim() || t('inventory.specFixtureChannelModeNameRequired')]"
                            outlined
                            dense
                            @update:model-value="val => updateFixtureChannelModeHandler(modeIndex, 'name', val)"
                          />
                        </div>
                        <div class="col">
                          <CalcInput live integer
                            :model-value="mode.footprint"
                            :label="t('inventory.specFixtureChannelModeFootprint')"
                            :min="1"
                            :rules="[val => Number.isInteger(Number(val)) && Number(val) > 0 || t('inventory.specFixtureChannelModeFootprintRequired')]"
                            outlined
                            dense
                            @update:model-value="val => updateFixtureChannelModeHandler(modeIndex, 'footprint', val)"
                          />
                        </div>
                        <div class="col-auto">
                          <q-btn
                            flat
                            round
                            dense
                            icon="close"
                            color="grey-7"
                            :aria-label="t('inventory.specFixtureRemoveChannelMode')"
                            @click="removeFixtureChannelModeHandler(modeIndex)"
                          />
                        </div>
                      </div>
                      <q-btn
                        flat
                        dense
                        icon="add"
                        color="primary"
                        :label="t('inventory.specFixtureAddChannelMode')"
                        @click="productForm.specs = addFixtureChannelMode(productForm.specs)"
                      />
                    </div>
                    <div v-else-if="PRODUCT_SPEC_FIELDS[fieldKey].type === 'connectors'" class="q-mb-sm">
                      <div class="text-caption q-mb-xs">{{ t(PRODUCT_SPEC_FIELDS[fieldKey].labelKey) }}</div>
                      <div
                        v-for="(connector, connectorIndex) in getConnectorGroups(productForm.specs)"
                        :key="connectorIndex"
                        class="row items-start q-col-gutter-sm q-mb-xs"
                      >
                        <div class="col-12 col-md-4">
                          <q-select
                            :model-value="connector.connector"
                            :options="STAGEWIRE_CONNECTOR_OPTIONS.map(value => ({ label: value, value }))"
                            :label="t('inventory.specConnectorKind')"
                            use-input
                            fill-input
                            new-value-mode="add-unique"
                            emit-value
                            map-options
                            outlined
                            dense
                            @update:model-value="value => updateConnectorGroupHandler(connectorIndex, 'connector', value)"
                          />
                        </div>
                        <div class="col-6 col-md-2">
                          <q-select
                            :model-value="connector.direction"
                            :options="['in', 'out', 'both']"
                            :label="t('inventory.specConnectorDirection')"
                            outlined
                            dense
                            emit-value
                            @update:model-value="value => updateConnectorGroupHandler(connectorIndex, 'direction', value)"
                          />
                        </div>
                        <div class="col-6 col-md-2">
                          <CalcInput live integer
                            :model-value="connector.count"
                            :label="t('inventory.specConnectorCount')"
                            :min="1"
                            outlined
                            dense
                            @update:model-value="value => updateConnectorGroupHandler(connectorIndex, 'count', value)"
                          />
                        </div>
                        <div class="col-10 col-md-3">
                          <q-select
                            :model-value="connector.signal || null"
                            :options="['audio', 'video', 'dmx', 'power', 'data']"
                            :label="t('inventory.specConnectorSignal')"
                            clearable
                            outlined
                            dense
                            emit-value
                            @update:model-value="value => updateConnectorGroupHandler(connectorIndex, 'signal', value)"
                          />
                        </div>
                        <div class="col-2 col-md-1">
                          <q-btn
                            flat
                            round
                            dense
                            icon="close"
                            color="grey-7"
                            :aria-label="t('inventory.specConnectorRemove')"
                            @click="productForm.specs = removeConnectorGroup(productForm.specs, connectorIndex)"
                          />
                        </div>
                      </div>
                      <q-btn
                        flat
                        dense
                        icon="add"
                        color="primary"
                        :label="t('inventory.specConnectorAdd')"
                        @click="productForm.specs = addConnectorGroup(productForm.specs)"
                      />
                    </div>
                    <div v-else-if="PRODUCT_SPEC_FIELDS[fieldKey].type === 'mixer'" class="q-mb-sm">
                      <template v-if="!getMixerSpec(productForm.specs)">
                        <q-btn
                          flat
                          dense
                          icon="add"
                          color="primary"
                          :label="t('inventory.specMixerSetup')"
                          @click="productForm.specs = addMixerSpec(productForm.specs)"
                        />
                      </template>
                      <template v-else>
                        <div class="row items-start q-col-gutter-sm q-mb-xs">
                          <div class="col-12 col-md-5">
                            <q-select
                              :model-value="getMixerSpec(productForm.specs).architecture"
                              :options="MIXER_ARCHITECTURES.map(a => ({ label: t(a.labelKey), value: a.value }))"
                              :label="t('inventory.specMixerArchitecture')"
                              outlined
                              dense
                              emit-value
                              map-options
                              @update:model-value="val => (productForm.specs = setMixerArchitecture(productForm.specs, val))"
                            />
                          </div>
                          <div class="col-12 col-md-3">
                            <CalcInput live integer nullable
                              :model-value="getMixerSpec(productForm.specs).dcas"
                              :label="t('inventory.specMixerDcas')"
                              :min="0"
                              outlined
                              dense
                              @update:model-value="val => (productForm.specs = setMixerDcas(productForm.specs, val))"
                            />
                          </div>
                        </div>

                        <div class="text-caption text-grey-8 q-mt-sm">{{ t('inventory.specMixerDspInputs') }}</div>
                        <div class="row items-start q-col-gutter-sm q-mb-xs">
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getMixerSpec(productForm.specs).dsp_inputs?.mono"
                              :label="t('inventory.specMixerDspMono')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setMixerDspInput(productForm.specs, 'mono', val))"
                            />
                          </div>
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getMixerSpec(productForm.specs).dsp_inputs?.stereo"
                              :label="t('inventory.specMixerDspStereo')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setMixerDspInput(productForm.specs, 'stereo', val))"
                            />
                          </div>
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getMixerSpec(productForm.specs).dsp_inputs?.fx_returns"
                              :label="t('inventory.specMixerDspFxReturns')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setMixerDspInput(productForm.specs, 'fx_returns', val))"
                            />
                          </div>
                        </div>

                        <div class="text-caption text-grey-8 q-mt-sm">{{ t('inventory.specMixerFixedBuses') }}</div>
                        <div class="row items-start q-col-gutter-sm q-mb-xs">
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getFixedBuses(productForm.specs).aux_mono"
                              :label="t('inventory.specMixerFixedAuxMono')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setFixedBus(productForm.specs, 'aux_mono', val))"
                            />
                          </div>
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getFixedBuses(productForm.specs).aux_stereo"
                              :label="t('inventory.specMixerFixedAuxStereo')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setFixedBus(productForm.specs, 'aux_stereo', val))"
                            />
                          </div>
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getFixedBuses(productForm.specs).groups"
                              :label="t('inventory.specMixerFixedGroups')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setFixedBus(productForm.specs, 'groups', val))"
                            />
                          </div>
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getFixedBuses(productForm.specs).matrix"
                              :label="t('inventory.specMixerFixedMatrix')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setFixedBus(productForm.specs, 'matrix', val))"
                            />
                          </div>
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getFixedBuses(productForm.specs).main"
                              :label="t('inventory.specMixerFixedMain')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setFixedBus(productForm.specs, 'main', val))"
                            />
                          </div>
                          <div class="col-4 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getFixedBuses(productForm.specs).fx_sends"
                              :label="t('inventory.specMixerFixedFxSends')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setFixedBus(productForm.specs, 'fx_sends', val))"
                            />
                          </div>
                        </div>

                        <div class="text-caption text-grey-8 q-mt-sm">{{ t('inventory.specMixerBusPool') }}</div>
                        <div class="row items-start q-col-gutter-sm q-mb-xs">
                          <div class="col-6 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getMixerSpec(productForm.specs).bus_pool?.total_slots"
                              :label="t('inventory.specMixerBusTotalSlots')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setMixerBusPoolField(productForm.specs, 'total_slots', val))"
                            />
                          </div>
                          <div class="col-6 col-md-2">
                            <CalcInput live integer nullable
                              :model-value="getMixerSpec(productForm.specs).bus_pool?.max_mixes"
                              :label="t('inventory.specMixerBusMaxMixes')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setMixerBusPoolField(productForm.specs, 'max_mixes', val))"
                            />
                          </div>
                          <div class="col-6 col-md-2">
                            <CalcInput live integer
                              :model-value="getMixerSpec(productForm.specs).bus_pool?.stereo_slot_cost"
                              :label="t('inventory.specMixerBusStereoCost')" :min="1"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setMixerBusPoolField(productForm.specs, 'stereo_slot_cost', val))"
                            />
                          </div>
                          <div class="col-6 col-md-2">
                            <CalcInput live integer
                              :model-value="getMixerSpec(productForm.specs).bus_pool?.lcr_slot_cost"
                              :label="t('inventory.specMixerBusLcrCost')" :min="1"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setMixerBusPoolField(productForm.specs, 'lcr_slot_cost', val))"
                            />
                          </div>
                          <div class="col-12 col-md-4 row items-center">
                            <q-toggle
                              :model-value="!!getMixerSpec(productForm.specs).bus_pool?.odd_even_stereo_pairing"
                              :label="t('inventory.specMixerBusOddEven')"
                              dense
                              @update:model-value="val => (productForm.specs = setMixerBusPoolField(productForm.specs, 'odd_even_stereo_pairing', val))"
                            />
                          </div>
                        </div>

                        <div class="text-caption text-grey-8 q-mt-sm">{{ t('inventory.specMixerBusAllowedRoles') }}</div>
                        <div class="row q-gutter-xs q-mb-xs">
                          <q-chip
                            v-for="role in MIXER_BUS_ROLES"
                            :key="role"
                            clickable
                            :color="(getMixerSpec(productForm.specs).bus_pool?.allowed_roles || []).includes(role) ? 'primary' : 'grey-3'"
                            :text-color="(getMixerSpec(productForm.specs).bus_pool?.allowed_roles || []).includes(role) ? 'white' : 'dark'"
                            @click="productForm.specs = toggleMixerAllowedRole(productForm.specs, role)"
                          >
                            {{ t(`inventory.specMixerRole_${role}`) }}
                          </q-chip>
                        </div>

                        <div class="text-caption text-grey-8 q-mt-sm row items-center">
                          <span>{{ t('inventory.specMixerSurface') }}</span>
                          <q-space />
                          <q-btn flat dense icon="add" color="primary" :label="t('inventory.specMixerSurfaceAddBank')" @click="productForm.specs = addMixerBank(productForm.specs)" />
                        </div>
                        <div class="row items-start q-col-gutter-sm q-mb-xs">
                          <div class="col-12" v-for="(bank, bankIndex) in getMixerBanks(productForm.specs)" :key="bankIndex">
                            <div class="row items-start q-col-gutter-sm">
                              <div class="col-3 col-md-2">
                                <q-input
                                  :model-value="bank.id"
                                  :label="t('inventory.specMixerBankId')"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateMixerBank(productForm.specs, bankIndex, 'id', val))"
                                />
                              </div>
                              <div class="col-6 col-md-6">
                                <q-input
                                  :model-value="bank.label"
                                  :label="t('inventory.specMixerBankLabel')"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateMixerBank(productForm.specs, bankIndex, 'label', val))"
                                />
                              </div>
                              <div class="col-2 col-md-2">
                                <CalcInput live integer nullable
                                  :model-value="bank.faders"
                                  :label="t('inventory.specMixerBankFaders')" :min="0"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateMixerBank(productForm.specs, bankIndex, 'faders', val))"
                                />
                              </div>
                              <div class="col-1 col-md-2">
                                <q-btn flat round dense icon="close" color="grey-7" :aria-label="t('inventory.specMixerBankRemove')" @click="productForm.specs = removeMixerBank(productForm.specs, bankIndex)" />
                              </div>
                            </div>
                          </div>
                        </div>
                        <div class="row items-start q-col-gutter-sm q-mb-xs">
                          <div class="col-6 col-md-3">
                            <CalcInput live integer nullable
                              :model-value="getMixerSpec(productForm.specs).surface?.layers"
                              :label="t('inventory.specMixerSurfaceLayers')" :min="0"
                              outlined dense
                              @update:model-value="val => (productForm.specs = setMixerSurfaceLayers(productForm.specs, val))"
                            />
                          </div>
                        </div>

                        <div class="text-caption text-grey-8 q-mt-sm row items-center">
                          <span>{{ t('inventory.specMixerExpansionPorts') }}</span>
                          <q-space />
                          <q-btn flat dense icon="add" color="primary" :label="t('inventory.specMixerExpansionAdd')" @click="productForm.specs = addMixerExpansionPort(productForm.specs)" />
                        </div>
                        <div class="row items-start q-col-gutter-sm q-mb-xs" v-for="(port, portIndex) in getMixerExpansionPorts(productForm.specs)" :key="portIndex">
                          <div class="col-12">
                            <div class="row items-start q-col-gutter-sm">
                              <div class="col-6 col-md-3">
                                <q-select
                                  :model-value="port.protocol"
                                  :options="MIXER_EXPANSION_PROTOCOLS.map(value => ({ label: value, value }))"
                                  :label="t('inventory.specMixerPortProtocol')"
                                  use-input
                                  fill-input
                                  new-value-mode="add-unique"
                                  emit-value
                                  map-options
                                  outlined
                                  dense
                                  @update:model-value="val => (productForm.specs = updateMixerExpansionPort(productForm.specs, portIndex, 'protocol', val))"
                                />
                              </div>
                              <div class="col-6 col-md-2">
                                <CalcInput live integer nullable
                                  :model-value="port.max_channels_in"
                                  :label="t('inventory.specMixerPortChIn')" :min="0"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateMixerExpansionPort(productForm.specs, portIndex, 'max_channels_in', val))"
                                />
                              </div>
                              <div class="col-6 col-md-2">
                                <CalcInput live integer nullable
                                  :model-value="port.max_channels_out"
                                  :label="t('inventory.specMixerPortChOut')" :min="0"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateMixerExpansionPort(productForm.specs, portIndex, 'max_channels_out', val))"
                                />
                              </div>
                              <div class="col-6 col-md-2">
                                <CalcInput live integer nullable
                                  :model-value="port.slots"
                                  :label="t('inventory.specMixerPortSlots')" :min="0"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateMixerExpansionPort(productForm.specs, portIndex, 'slots', val))"
                                />
                              </div>
                              <div class="col-6 col-md-2">
                                <CalcInput live integer nullable
                                  :model-value="port.max_channels"
                                  :label="t('inventory.specMixerPortMaxChannels')" :min="0"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateMixerExpansionPort(productForm.specs, portIndex, 'max_channels', val))"
                                />
                              </div>
                              <div class="col-12 col-md-1">
                                <q-btn flat round dense icon="close" color="grey-7" :aria-label="t('inventory.specMixerPortRemove')" @click="productForm.specs = removeMixerExpansionPort(productForm.specs, portIndex)" />
                              </div>
                            </div>
                            <div class="row items-start q-col-gutter-sm q-mt-xs">
                              <div class="col-6 col-md-3">
                                <q-select
                                  :model-value="port.role"
                                  :options="DIGITAL_PORT_ROLES.map(value => ({ label: t('inventory.specPortRole_' + value), value }))"
                                  :label="t('inventory.specPortRole')"
                                  emit-value
                                  map-options
                                  clearable
                                  outlined
                                  dense
                                  @update:model-value="val => (productForm.specs = updateMixerExpansionPort(productForm.specs, portIndex, 'role', val))"
                                />
                              </div>
                              <div class="col-6 col-md-3">
                                <CalcInput live integer nullable
                                  :model-value="port.max_cable_m"
                                  :label="t('inventory.specPortMaxCable')" :min="0" suffix="m"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateMixerExpansionPort(productForm.specs, portIndex, 'max_cable_m', val))"
                                />
                              </div>
                            </div>
                          </div>
                        </div>
                      </template>
                    </div>
                    <div v-else-if="PRODUCT_SPEC_FIELDS[fieldKey].type === 'stagebox_digital_io'" class="q-mb-sm">
                      <template v-if="!getStageboxSpec(productForm.specs)">
                        <div class="row q-mb-sm">
                          <q-btn
                            flat
                            dense
                            icon="add"
                            color="primary"
                            :label="t('inventory.specStageboxDigitalIoSetup')"
                            @click="productForm.specs = addStageboxSpec(productForm.specs)"
                          />
                        </div>
                      </template>
                      <template v-else>
                        <div class="text-caption text-grey-8 q-mt-sm row items-center">
                          <span>{{ t('inventory.specStageboxDigitalIo') }}</span>
                          <q-space />
                          <q-btn flat dense icon="add" color="primary" :label="t('inventory.specStageboxAddPort')" @click="productForm.specs = addStageboxDigitalPort(productForm.specs)" />
                        </div>
                        <div class="row items-start q-col-gutter-sm q-mb-xs" v-for="(port, portIndex) in getStageboxDigitalPorts(productForm.specs)" :key="portIndex">
                          <div class="col-12">
                            <div class="row items-start q-col-gutter-sm">
                              <div class="col-6 col-md-4">
                                <q-select
                                  :model-value="port.protocol"
                                  :options="STAGEWIRE_STAGEBOX_PROTOCOLS.map(value => ({ label: value, value }))"
                                  :label="t('inventory.specStageboxPortProtocol')"
                                  use-input
                                  fill-input
                                  new-value-mode="add-unique"
                                  emit-value
                                  map-options
                                  outlined
                                  dense
                                  @update:model-value="val => (productForm.specs = updateStageboxDigitalPort(productForm.specs, portIndex, 'protocol', val))"
                                />
                              </div>
                              <div class="col-6 col-md-3">
                                <CalcInput live integer nullable
                                  :model-value="port.channels_in"
                                  :label="t('inventory.specStageboxPortChIn')" :min="0"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateStageboxDigitalPort(productForm.specs, portIndex, 'channels_in', val))"
                                />
                              </div>
                              <div class="col-6 col-md-3">
                                <CalcInput live integer nullable
                                  :model-value="port.channels_out"
                                  :label="t('inventory.specStageboxPortChOut')" :min="0"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateStageboxDigitalPort(productForm.specs, portIndex, 'channels_out', val))"
                                />
                              </div>
                              <div class="col-12 col-md-2">
                                <q-btn flat round dense icon="close" color="grey-7" :aria-label="t('inventory.specStageboxPortRemove')" @click="productForm.specs = removeStageboxDigitalPort(productForm.specs, portIndex)" />
                              </div>
                            </div>
                            <div class="row items-start q-col-gutter-sm q-mt-xs">
                              <div class="col-12 col-md-6">
                                <q-input
                                  :model-value="port.name"
                                  :label="t('inventory.specStageboxPortName')"
                                  :placeholder="t('inventory.specStageboxPortNameOptional')"
                                  outlined
                                  dense
                                  @update:model-value="val => (productForm.specs = updateStageboxDigitalPort(productForm.specs, portIndex, 'name', val))"
                                />
                              </div>
                              <div class="col-6 col-md-3">
                                <q-select
                                  :model-value="port.role"
                                  :options="DIGITAL_PORT_ROLES.map(value => ({ label: t('inventory.specPortRole_' + value), value }))"
                                  :label="t('inventory.specPortRole')"
                                  emit-value
                                  map-options
                                  clearable
                                  outlined
                                  dense
                                  @update:model-value="val => (productForm.specs = updateStageboxDigitalPort(productForm.specs, portIndex, 'role', val))"
                                />
                              </div>
                              <div class="col-6 col-md-3">
                                <CalcInput live integer nullable
                                  :model-value="port.max_cable_m"
                                  :label="t('inventory.specPortMaxCable')" :min="0" suffix="m"
                                  outlined dense
                                  @update:model-value="val => (productForm.specs = updateStageboxDigitalPort(productForm.specs, portIndex, 'max_cable_m', val))"
                                />
                              </div>
                            </div>
                          </div>
                        </div>
                      </template>
                    </div>
                    <q-toggle
                      v-if="fieldKey === 'throw_m'"
                      :model-value="productForm.specs?.throw_m_manual === true"
                      :label="t('inventory.specSpkThrowManual')"
                      dense
                      class="q-mb-sm"
                      @update:model-value="handleSpeakerThrowManual"
                    />
                    <q-toggle
                      v-if="PRODUCT_SPEC_FIELDS[fieldKey].type === 'boolean'"
                      :model-value="!!getSpecValue(productForm.specs, fieldKey)"
                      :label="t(PRODUCT_SPEC_FIELDS[fieldKey].labelKey)"
                      dense
                      @update:model-value="val => (productForm.specs = setSpecValue(productForm.specs, fieldKey, val))"
                    />
                    <q-select
                      v-else-if="PRODUCT_SPEC_FIELDS[fieldKey].type === 'select'"
                      :model-value="getSpecValue(productForm.specs, fieldKey)"
                      :options="(PRODUCT_SPEC_FIELDS[fieldKey].options || []).map(o => ({ label: o, value: o }))"
                      :label="t(PRODUCT_SPEC_FIELDS[fieldKey].labelKey)"
                      outlined
                      dense
                      clearable
                      emit-value
                      map-options
                      @update:model-value="val => (productForm.specs = setSpecValue(productForm.specs, fieldKey, val))"
                    />
                    <q-input
                      v-else-if="PRODUCT_SPEC_FIELDS[fieldKey].type === 'number'"
                      :model-value="fieldKey === 'throw_m' ? getSpeakerThrowValue(productForm.specs, calculatedSpeakerThrowM) : fieldKey === 'cam_sensor_width_mm' ? getCameraSensorWidth(productForm.specs) : getSpecValue(productForm.specs, fieldKey)"
                      :label="t(PRODUCT_SPEC_FIELDS[fieldKey].labelKey)"
                      :type="'number'"
                      :min="PRODUCT_SPEC_FIELDS[fieldKey].min"
                      :max="PRODUCT_SPEC_FIELDS[fieldKey].max"
                      :step="PRODUCT_SPEC_FIELDS[fieldKey].step"
                      :readonly="(fieldKey === 'throw_m' && productForm.specs?.throw_m_manual !== true) || (fieldKey === 'cam_sensor_width_mm' && calculateCameraSensorWidth(productForm.specs?.cam_aspect_ratio, productForm.specs?.cam_sensor_diagonal_mm) !== null)"
                      :hint="fieldKey === 'throw_m' ? t(productForm.specs?.throw_m_manual === true ? 'inventory.specSpkThrowManualHelp' : 'inventory.specSpkThrowHelp') : fieldKey === 'cam_sensor_width_mm' && calculateCameraSensorWidth(productForm.specs?.cam_aspect_ratio, productForm.specs?.cam_sensor_diagonal_mm) !== null ? t('inventory.specCamSensorWidthHelp') : undefined"
                      outlined
                      dense
                      @update:model-value="val => updateProductSpec(fieldKey, val === '' || val == null ? null : Number(val))"
                    />
                    <q-input
                      v-else-if="!['channel_modes', 'connectors'].includes(PRODUCT_SPEC_FIELDS[fieldKey].type)"
                      :model-value="getSpecValue(productForm.specs, fieldKey)"
                      :label="t(PRODUCT_SPEC_FIELDS[fieldKey].labelKey)"
                      :hint="fieldKey === 'cam_aspect_ratio' ? t('inventory.specCamAspectRatioHelp') : fieldKey === 'proj_aspect_ratio' ? t('inventory.specProjAspectRatioHelp') : fieldKey === 'proj_throw_ratio_min' || fieldKey === 'proj_throw_ratio_max' ? t('inventory.specProjThrowRatioHelp') : fieldKey === 'proj_lens_shift_horizontal_pct' || fieldKey === 'proj_lens_shift_vertical_pct' ? t('inventory.specProjLensShiftHelp') : undefined"
                      outlined
                      dense
                      @update:model-value="val => (productForm.specs = setSpecValue(productForm.specs, fieldKey, val))"
                    />
                  </div>
                </div>
                <div class="row items-center q-col-gutter-sm">
                  <div class="col">
                    <q-select
                      :model-value="null"
                      :options="availableSpecGroups()"
                      :label="t('inventory.specAddGroup')"
                      outlined
                      dense
                      emit-value
                      map-options
                      clearable
                      @update:model-value="key => key && addSpecGroup(key)"
                    />
                  </div>
                </div>
                <div v-if="!activeSpecGroupList.length" class="text-caption text-grey-7 q-mt-xs">
                  {{ t('inventory.specEmptyHint') }}
                </div>
              </div>
            </q-expansion-item>
          <q-banner v-if="productDialogError" class="bg-negative text-white q-mt-sm rounded-borders" dense>{{ productDialogError }}</q-banner>
        </q-form>
      </q-card-section>
      <EntityAttachmentsPanel
        entity-type="product"
        :entity-id="productEditing?.id || null"
        :title="t('inventory.productDocuments')"
        default-category="product-document"
      />
      <q-card-actions :align="isPhone ? 'stretch' : 'right'" :class="isPhone ? 'q-pa-md bg-grey-2' : ''">
        <template v-if="productEditing">
          <q-btn flat color="negative" icon="delete" :label="t('app.actions.delete')" data-tour="product-delete" :class="isPhone ? 'full-width q-mb-sm' : ''" @click="confirmDeleteProduct" />
          <q-space />
        </template>
        <q-btn flat :class="isPhone ? 'full-width q-mb-sm' : ''" :label="t('app.actions.cancel')" @click="closeProductDialog" />
        <q-btn color="primary" unelevated :class="isPhone ? 'full-width' : ''" :label="productEditing ? t('app.actions.save') : t('app.actions.create')" :loading="saving" @click="saveProduct" />
      </q-card-actions>
    </q-card>
  </q-dialog>

  <VendorProductPicker v-model="vendorPickerOpen" @select="onVendorPicked" />

  <q-dialog v-model="reorderDialogOpen" style="width: 500px; max-width: 95vw">
    <q-card style="width: 500px; max-width: 95vw">
      <q-card-section class="row items-center">
        <div class="text-h6 q-mr-auto">{{ t('inventory.reorderTo') }}</div>
        <q-btn flat round icon="close" :aria-label="t('app.actions.close')" @click="reorderDialogOpen = false" />
      </q-card-section>
      <q-card-section>
        <q-option-group
          v-model="reorderDest"
          :options="reorderDestOptions"
          type="radio"
          class="q-mb-md"
        />
        <q-select
          v-if="reorderDest === 'existing'"
          v-model="reorderExistingPo"
          :options="reorderPoOptions"
          :label="t('inventory.reorderSelectPo')"
          outlined
          emit-value
          map-options
          :disable="!reorderPoOptions.length"
        />
        <div v-if="reorderDest === 'existing' && !reorderPoOptions.length" class="text-caption text-grey-7">
          {{ t('inventory.reorderNoOpenPo') }}
        </div>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn flat :label="t('app.actions.cancel')" @click="reorderDialogOpen = false" />
        <q-btn
          color="primary"
          :label="t('app.actions.continue')"
          :disable="reorderDest === 'existing' && !reorderExistingPo"
          :loading="reordering"
          @click="confirmReorder"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>

  <template v-if="productEditing?.id">
    <HistoryPanel v-model="autoHistoryOpen" :session-key="autoForm.key.value" @undo="requestUndo" @redo="requestRedo" />
    <UndoConfirmDialog v-model="undoDialogOpen" :entry="pendingUndoEntry" direction="undo" @cancel="pendingUndoEntry = null" @confirm="confirmUndo" />
    <UndoConfirmDialog v-model="redoDialogOpen" :entry="pendingRedoEntry" direction="redo" @cancel="pendingRedoEntry = null" @confirm="confirmRedo" />
  </template>

</template>

<script setup>
import ProductModelField from './ProductModelField.vue'
import CalcInput from './CalcInput.vue'
import { computed, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useI18n } from 'vue-i18n'
import { useInventoryStore } from '../stores/inventory'
import { useCompaniesStore } from '../stores/companies'
import { useCrewStore } from '../stores/crew'
import { useSettingsStore } from '../stores/settings'
import { useCustomFieldsStore } from '../stores/customFields'
import { usePurchasingStore } from '../stores/purchasing'
import { useSearchableOptions } from '../composables/useSearchableOptions'
import { translateMaybePrefillCustomFieldLabel, translateMaybePrefillCustomFieldOption } from '../i18n/prefillContent'
import { normalizeCurrencyCode } from '../constants/currencies'
import { translateCategory } from '../utils/translate-helpers'
import { isRentalProduct } from '../utils/inventory-overview'
import { BULK_PRODUCT_TYPES, trackingModeForType } from '../utils/bulk-stock'
import {
  calculateCameraSensorWidth,
  calculateSpeakerThrow,
  addConnectorGroup,
  addFixtureChannelMode,
  getFixtureChannelModes,
  getConnectorGroups,
  getCameraSensorWidth,
  getSpeakerThrowValue,
  PRODUCT_SPEC_FIELDS,
  PRODUCT_SPEC_GROUPS,
  STAGEWIRE_CONNECTOR_OPTIONS,
  activeSpecGroups,
  removeConnectorGroup,
  removeSpecGroup,
  getSpecValue,
  setSpecValue,
  setSpeakerThrowManualMode,
  updateConnectorGroup,
  removeFixtureChannelMode,
  updateFixtureChannelMode,
  withCalculatedCameraSensorWidth,
  MIXER_ARCHITECTURES,
  MIXER_BUS_ROLES,
  MIXER_EXPANSION_PROTOCOLS,
  STAGEWIRE_STAGEBOX_PROTOCOLS,
  DIGITAL_PORT_ROLES,
  getMixerSpec,
  addMixerSpec,
  setMixerArchitecture,
  setMixerDcas,
  setMixerDspInput,
  getFixedBuses,
  setFixedBus,
  setMixerBusPoolField,
  toggleMixerAllowedRole,
  setMixerSurfaceLayers,
  getMixerBanks,
  addMixerBank,
  updateMixerBank,
  removeMixerBank,
  getMixerExpansionPorts,
  addMixerExpansionPort,
  updateMixerExpansionPort,
  removeMixerExpansionPort,
  getStageboxSpec,
  addStageboxSpec,
  removeStageboxSpec,
  getStageboxDigitalPorts,
  addStageboxDigitalPort,
  updateStageboxDigitalPort,
  removeStageboxDigitalPort,
  describeStageboxSpec,
} from '../utils/productSpecs'
import { useProductImage } from '../composables/useProductImage'
import { api } from '../boot/axios'
import EntityAttachmentsPanel from './EntityAttachmentsPanel.vue'
import SupplierPickerInline from './SupplierPickerInline.vue'
import VendorProductPicker from './VendorProductPicker.vue'
import { useAutoSaveForm } from '../composables/useAutoSaveForm'
import { changeSummary } from '../services/autosave/meta'
import AutoSaveStatus from '../components/AutoSaveStatus.vue'
import UndoRedoBar from '../components/UndoRedoBar.vue'
import HistoryPanel from '../components/HistoryPanel.vue'
import UndoConfirmDialog from '../components/UndoConfirmDialog.vue'
import { useAuthStore } from '../stores/auth'
import { useModulesStore } from '../stores/modules'

const authStore = useAuthStore()
const modulesStore = useModulesStore()

const props = defineProps({
  modelValue: Boolean,
  product: { type: Object, default: null },
})

const emit = defineEmits([
  'update:modelValue',
  'saved',
  'edit-device',
  'view-device',
  'edit-product',
  'deleted',
])

const $q = useQuasar()
const { t } = useI18n()
const store = useInventoryStore()
const companiesStore = useCompaniesStore()
const crewStore = useCrewStore()
const settingsStore = useSettingsStore()
const customFieldsStore = useCustomFieldsStore()
const purchasingStore = usePurchasingStore()

const ownerCrewOptions = computed(() =>
  (crewStore.members || []).map(m => ({
    label: m.name || `#${m.id}`,
    value: m.id,
    company: m.company_name || null,
  }))
)
const ownerCrewSearch = useSearchableOptions(ownerCrewOptions)

// Devices owned through this product (effective owner resolved by the backend).
const productDeviceOwnershipSummary = computed(() => {
  const pid = productEditing.value?.id || props.product?.id
  if (!pid) return null
  const devices = (store.devices || []).filter(d => d.product_id === pid)
  if (!devices.length) return null
  const inherited = devices.filter(d => d.owner_source === 'product').length
  const custom = devices.filter(d => d.owner_source === 'device').length
  return { inherited, custom, total: devices.length }
})

function customFieldLabel(label) {
  return translateMaybePrefillCustomFieldLabel(label, t)
}

function customFieldOption(option) {
  return translateMaybePrefillCustomFieldOption(option, t)
}

const isPhone = computed(() => $q.screen.lt.md)
const productActionColor = computed(() => ($q.dark.isActive ? 'green-4' : 'secondary'))
const infoActionColor = computed(() => ($q.dark.isActive ? 'teal-4' : 'secondary'))
const activeCurrencyCode = computed(() => normalizeCurrencyCode(settingsStore.companyProfile?.currency, 'SEK'))
const currencyHelperText = computed(() => `${t('settings.company.currencyIso')}: ${activeCurrencyCode.value}`)

const saving = ref(false)
const generatingProductSku = ref(false)
const productSkuPrefix = ref('PRD-')
const skuPrefixByProductType = ref({})
const PREFIX_MEMORY_STORAGE_KEY = 'inventory.prefix-memory.v1'
const productImageFile = ref(null)
const existingImageFileId = ref(null)
const imageCleared = ref(false)
const { imageUrl: productImageUrl, fetchImage: fetchExistingProductImage, cleanup: cleanupProductImage } = useProductImage()

const productEditing = ref(null)
const productDialogError = ref('')
const productFormRef = ref(null)
const accessoriesExpanded = ref(true)
const newAccessoryProductId = ref(null)
const newAccessoryQty = ref(1)
const newAccessoryRequired = ref(false)
const newAccessoryScannable = ref(true)
const componentsExpanded = ref(true)
const newComponentProductId = ref(null)
const newComponentQty = ref(1)
const newComponentScannable = ref(false)

// ── Association mode (create accessory/component without losing parent edits) ──
const associationMode = ref(null) // null | { purpose, savedForm, savedEditing, savedImageFile }

const modelExpanded = ref(false) // the preview loads the 3D code, so only once asked for
const suppliersExpanded = ref(true)

const reorderDialogOpen = ref(false)
const reorderRow = ref(null)
const reorderDest = ref('new')
const reorderExistingPo = ref(null)
const reorderPoOptions = ref([])
const reordering = ref(false)
const newSupplierId = ref(null)
const newSupplierLeadTime = ref(null)
const newSupplierUnitCost = ref(null)
const newSupplierIsPrimary = ref(false)

  const editingSupplierId = ref(null)
  const editLeadTime = ref(null)
  const editUnitCost = ref(null)

  const vendorPickerOpen = ref(false)
  const linkingSupplierId = ref(null)

const customFieldsExpanded = ref(true)
const specsExpanded = ref(true)
const manualSpecGroups = ref([])
const productFieldRows = ref([])

const activeSpecGroupList = computed(() => activeSpecGroups(productForm.value.specs, manualSpecGroups.value))
const calculatedSpeakerThrowM = computed(() => calculateSpeakerThrow(
  productForm.value.specs?.spk_max_spl_db,
  productForm.value.specs?.target_spl_db,
))

function updateProductSpec(fieldKey, value) {
  productForm.value.specs = setSpecValue(productForm.value.specs, fieldKey, value)
}

function updateFixtureChannelModeHandler(index, field, value) {
  productForm.value.specs = updateFixtureChannelMode(productForm.value.specs, index, field, value)
}

function updateConnectorGroupHandler(index, field, value) {
  productForm.value.specs = updateConnectorGroup(productForm.value.specs, index, field, value)
}

function removeFixtureChannelModeHandler(index) {
  productForm.value.specs = removeFixtureChannelMode(productForm.value.specs, index)
}

function handleSpeakerThrowManual(enabled) {
  productForm.value.specs = setSpeakerThrowManualMode(
    productForm.value.specs,
    enabled,
    calculatedSpeakerThrowM.value,
  )
}

function availableSpecGroups() {
  const active = new Set(activeSpecGroupList.value.map((g) => g.key))
  return PRODUCT_SPEC_GROUPS.filter((g) => !active.has(g.key)).map((g) => ({ label: t(g.labelKey), value: g.key }))
}

function addSpecGroup(key) {
  if (!manualSpecGroups.value.includes(key)) manualSpecGroups.value = [...manualSpecGroups.value, key]
}

function removeSpecGroupHandler(key) {
  productForm.value.specs = removeSpecGroup(productForm.value.specs, key)
  manualSpecGroups.value = manualSpecGroups.value.filter((k) => k !== key)
}

const booleanValueOptions = [
  { label: t('common.true'), value: 'true' },
  { label: t('common.false'), value: 'false' },
]

function createEmptyProductFieldRows() {
  const defs = (customFieldsStore.definitions || []).filter(def => def.entity_type === 'product' && def.is_active !== false)
  productFieldRows.value = defs.map(def => ({
    field_definition_id: def.id,
    label: def.label,
    value_type: def.value_type,
    options: def.options || [],
    value: null,
  }))
}

async function loadProductFieldRows(entityId) {
  if (!entityId) {
    createEmptyProductFieldRows()
    return
  }
  try {
    const data = await customFieldsStore.fetchEntityValues('product', entityId)
    productFieldRows.value = Array.isArray(data?.values) ? data.values.map(v => ({ ...v })) : createEmptyProductFieldRows()
  } catch (error) {
    // No rows, so that saving does not delete the stored values.
    $q.notify({ type: 'negative', message: error?.response?.data?.detail || t('common.errorOccurred') })
    productFieldRows.value = []
  }
}

const emptyProductForm = () => ({
  sku: '',
  name: '',
  category_id: null,
  supplier_name: '',
  brand: settingsStore.defaultBrand || '',
  manufacturer: settingsStore.defaultManufacturer || '',
  brand_url: '',
  manufacturer_url: '',
  product_type: 'equipment',
  tracking_mode: 'serialized',
  accessories: [],
  components: [],
  suppliers: [],
  weight_kg: null, height_cm: null, width_cm: null, depth_cm: null,
  maintenance_interval_days: null, power_consumption_watts: null, daily_rate: 0, replace_cost: 0,
  min_stock_level: null,
  min_order_qty: null,
  is_public: false,
  inspect_on_return: false,
  owner_crew_id: null,
  specs: {},
})
const productForm = ref(emptyProductForm())

// Baselines are deep copies: arrays/objects (specs, suppliers, ...) are edited
// in place in places, which would otherwise change the baseline with the form.
function cloneForm(value) {
  return JSON.parse(JSON.stringify(value ?? {}))
}
const autoBaseline = ref({})
const autoHistoryOpen = ref(false)
const undoDialogOpen = ref(false)
const redoDialogOpen = ref(false)
const pendingUndoEntry = ref(null)
const pendingRedoEntry = ref(null)

const autoForm = useAutoSaveForm({
  entityType: 'product',
  entityId: () => productEditing.value?.id || props.product?.id || 0,
  baseline: () => autoBaseline.value,
  summary: (patch) => changeSummary(t, patch),
  sideEffects: (patch) => ('barcode' in patch ? ['supplier catalog sync'] : []),
  canSave: () => Boolean(
    productEditing.value?.id || props.product?.id
    || (String(productForm.value.name || '').trim() && String(productForm.value.sku || '').trim())
  ),
  save: async (patch, meta) => {
    const id = productEditing.value?.id || props.product?.id
    if (id) return saveProductPatch(id, patch, meta)
    // A brand-new product has no id yet: create it as soon as the required
    // fields are present, then switch the editor to that real record so all
    // subsequent edits auto-save through the normal update endpoint.
    await persistInlineProductDefaults()
    const payload = buildProductPayload()
    // Snapshot exactly what is being sent so edits made while the request is in
    // flight are not treated as already saved.
    const snapshot = cloneForm(productForm.value)
    const created = await store.createProduct(payload, { meta })
    if (created?.id) {
      await saveProductRelations(created.id, Object.keys(RELATION_FIELDS))
      productEditing.value = created
      autoBaseline.value = snapshot
      emit('saved', created)
    }
    return created
  },
  accept: (patch) => {
    autoBaseline.value = { ...autoBaseline.value, ...cloneForm(patch) }
    productForm.value = { ...productForm.value, ...patch }
  },
  applyPatch: (patch) => { productForm.value = { ...productForm.value, ...patch } },
})

// Fields that live outside the product row: related collections have their own
// endpoints, brand/manufacturer links are stored in the product defaults.
const RELATION_FIELDS = {
  accessories: (id, rows) => store.updateProductAccessories(id, rows),
  components: (id, rows) => store.updateProductComponents(id, rows),
  suppliers: (id, rows) => store.updateProductSuppliers(id, rows),
}
const DEFAULTS_ONLY_FIELDS = ['brand_url', 'manufacturer_url']

async function saveProductRelations(id, fields) {
  for (const field of fields) {
    const rows = productForm.value[field] || []
    // A new product with nothing linked has nothing to write.
    if (!rows.length && !productEditing.value?.id && !props.product?.id) continue
    await RELATION_FIELDS[field](id, rows)
  }
}

async function saveProductPatch(id, patch, meta) {
  const productPatch = { ...patch }
  const relationFields = Object.keys(RELATION_FIELDS).filter(field => field in productPatch)
  const touchesDefaults = DEFAULTS_ONLY_FIELDS.some(field => field in productPatch)
    || 'brand' in productPatch || 'manufacturer' in productPatch
  for (const field of [...relationFields, ...DEFAULTS_ONLY_FIELDS]) delete productPatch[field]
  if (productPatch.specs) productPatch.specs = normalizeSpecs(productPatch.specs)

  if (touchesDefaults) await persistInlineProductDefaults()
  let result = productEditing.value || props.product
  if (Object.keys(productPatch).length) result = await store.updateProduct(id, productPatch, { meta })
  if (relationFields.length) await saveProductRelations(id, relationFields)
  return result
}

function normalizeSpecs(rawSpecs) {
  const specs = withCalculatedCameraSensorWidth({ ...(rawSpecs && typeof rawSpecs === 'object' ? rawSpecs : {}) })
  if (specs.throw_m_manual === true) {
    if (specs.throw_m == null || specs.throw_m === '') delete specs.throw_m
  } else {
    delete specs.throw_m_manual
    if (calculatedSpeakerThrowM.value === null) delete specs.throw_m
    else specs.throw_m = calculatedSpeakerThrowM.value
  }
  return specs
}

// Fields edited through helper functions / custom selects rather than a plain
// input are watched so they reach auto-save too. Text-like values use the idle
// debounce; discrete choices save immediately.
const WATCHED_AUTOSAVE_FIELDS = {
  specs: 'textarea',
  brand: 'discrete',
  manufacturer: 'discrete',
  brand_url: 'textarea',
  manufacturer_url: 'textarea',
  min_stock_level: 'textarea',
  min_order_qty: 'textarea',
  accessories: 'discrete',
  components: 'discrete',
  suppliers: 'discrete',
}
for (const [field, kind] of Object.entries(WATCHED_AUTOSAVE_FIELDS)) {
  watch(() => productForm.value[field], (value) => {
    autoForm.markDirty(field, value, kind, kind === 'textarea' ? field : null)
  }, { deep: true })
}

function buildProductPayload() {
  const payload = {
    sku: String(productForm.value.sku || '').trim(),
    name: String(productForm.value.name || '').trim(),
    category_id: productForm.value.category_id,
    supplier_name: productForm.value.supplier_name || null,
    brand: productForm.value.brand || null,
    manufacturer: productForm.value.manufacturer || null,
    product_type: productForm.value.product_type,
    tracking_mode: productForm.value.tracking_mode || 'serialized',
    weight_kg: productForm.value.weight_kg,
    height_cm: productForm.value.height_cm,
    width_cm: productForm.value.width_cm,
    depth_cm: productForm.value.depth_cm,
    maintenance_interval_days: productForm.value.maintenance_interval_days,
    power_consumption_watts: productForm.value.power_consumption_watts,
    daily_rate: Number(productForm.value.daily_rate || 0),
    replace_cost: Number(productForm.value.replace_cost || 0),
    min_stock_level: productForm.value.min_stock_level != null ? Number(productForm.value.min_stock_level) : null,
    min_order_qty: productForm.value.min_order_qty != null ? Number(productForm.value.min_order_qty) : null,
    is_public: !!productForm.value.is_public,
    inspect_on_return: !!productForm.value.inspect_on_return,
    owner_crew_id: productForm.value.owner_crew_id ?? null,
    specs: normalizeSpecs(productForm.value.specs),
  }
  return payload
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
  if (!result.ok) $q.notify({ type: 'negative', message: result.conflict ? t('autosave.conflict') : result.error })
}

async function confirmRedo() {
  const entry = pendingRedoEntry.value
  redoDialogOpen.value = false
  pendingRedoEntry.value = null
  if (!entry) return
  const result = await autoForm.redo(entry)
  if (!result.ok) $q.notify({ type: 'negative', message: result.conflict ? t('autosave.conflict') : result.error })
}

const productTypeOptions = [
  { label: t('inventory.productTypeEquipment'), value: 'equipment' },
  { label: t('inventory.productTypeAccessory'), value: 'accessory' },
  { label: t('inventory.productTypeConsumable'), value: 'consumable' },
  { label: t('inventory.productTypeCase'), value: 'case' },
  { label: t('inventory.productTypeBundle'), value: 'bundle' },
]

// Counted by quantity (bulk) or one device per unit. Consumables are always
// bulk; the server applies the same rule (see bulk_stock.resolve_tracking_mode).
const trackingModeOptions = [
  { label: t('bulkStock.trackingSerialized'), value: 'serialized' },
  { label: t('bulkStock.trackingBulk'), value: 'bulk' },
]
const trackingModeEditable = computed(() => (
  productForm.value.product_type !== 'consumable'
  && BULK_PRODUCT_TYPES.includes(productForm.value.product_type)
))
// Only when the type is changed in the form, not when another product is loaded.
watch(() => [productForm.value, productForm.value.product_type], ([form, type], [previousForm]) => {
  if (form !== previousForm) return
  form.tracking_mode = trackingModeForType(type, form.tracking_mode)
})

const productOptions = computed(() => store.products.map(p => ({ label: `${p.sku} - ${p.name}`, value: p.id })))
const accessoryProductOptions = computed(() => {
  return productOptions.value.filter(o => {
    if (o.value === productEditing.value?.id) return false
    const product = store.products.find(p => p.id === o.value)
    if (product && isRentalProduct(product)) return false
    return true
  })
})
const componentProductOptions = computed(() => {
  return productOptions.value.filter(o => {
    if (o.value === productEditing.value?.id) return false
    const product = store.products.find(p => p.id === o.value)
    if (product && isRentalProduct(product)) return false
    return true
  })
})

const filteredAccessoryProductOptions = ref([])
const filteredComponentProductOptions = ref([])

const allBrandOptions = computed(() =>
  [...settingsStore.brandOptions].sort((a, b) => a.localeCompare(b)).map(value => ({ label: value, value }))
)
const allManufacturerOptions = computed(() =>
  [...settingsStore.manufacturerOptions].sort((a, b) => a.localeCompare(b)).map(value => ({ label: value, value }))
)
const brandSelectOptions = ref([])
const manufacturerSelectOptions = ref([])
const brandManufacturerMap = computed(() => settingsStore.brandManufacturerMap || {})
const brandLinks = computed(() => settingsStore.brandLinks || {})
const manufacturerLinks = computed(() => settingsStore.manufacturerLinks || {})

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

const categorySelectOptions = ref([])

watch(allCategorySelectOptions, (options) => {
  categorySelectOptions.value = options
}, { immediate: true })

watch(allBrandOptions, (options) => {
  brandSelectOptions.value = options
}, { immediate: true })

watch(allManufacturerOptions, (options) => {
  manufacturerSelectOptions.value = options
}, { immediate: true })

function filterCategoryOptions(val, update) {
  update(() => {
    const needle = val.trim().toLowerCase()
    if (!needle) {
      categorySelectOptions.value = allCategorySelectOptions.value
      return
    }
    categorySelectOptions.value = allCategorySelectOptions.value.filter(option => option.label.toLowerCase().includes(needle))
  })
}

watch(accessoryProductOptions, (options) => {
  filteredAccessoryProductOptions.value = options
}, { immediate: true })

watch(componentProductOptions, (options) => {
  filteredComponentProductOptions.value = options
}, { immediate: true })

function filterAccessoryProductOptions(val, update) {
  update(() => {
    const needle = val.trim().toLowerCase()
    if (!needle) {
      filteredAccessoryProductOptions.value = accessoryProductOptions.value
      return
    }
    filteredAccessoryProductOptions.value = accessoryProductOptions.value.filter(
      option => option.label.toLowerCase().includes(needle)
    )
  })
}

function filterComponentProductOptions(val, update) {
  update(() => {
    const needle = val.trim().toLowerCase()
    if (!needle) {
      filteredComponentProductOptions.value = componentProductOptions.value
      return
    }
    filteredComponentProductOptions.value = componentProductOptions.value.filter(
      option => option.label.toLowerCase().includes(needle)
    )
  })
}
function filterBrandOptions(val, update) {
  update(() => {
    const needle = val.trim().toLowerCase()
    if (!needle) {
      brandSelectOptions.value = allBrandOptions.value
      return
    }
    brandSelectOptions.value = allBrandOptions.value.filter(option => option.label.toLowerCase().includes(needle))
  })
}

function filterManufacturerOptions(val, update) {
  update(() => {
    const needle = val.trim().toLowerCase()
    if (!needle) {
      manufacturerSelectOptions.value = allManufacturerOptions.value
      return
    }
    manufacturerSelectOptions.value = allManufacturerOptions.value.filter(option => option.label.toLowerCase().includes(needle))
  })
}

const zoneById = computed(() => {
  const map = new Map()
  for (const zone of store.zones) map.set(zone.id, zone)
  return map
})

function zoneNameById(id) {
  if (!id) return null
  return zoneById.value.get(id)?.name ?? null
}

const productLinkedDevices = computed(() => {
  if (!productEditing.value?.id) return []
  return (store.devices || [])
    .filter(row => row.product_id === productEditing.value.id)
    .slice()
    .sort((a, b) => String(a.asset_tag || '').localeCompare(String(b.asset_tag || '')))
})

const productLinkedAvailability = computed(() => {
  const bucket = { available: 0, reserved: 0, in_use: 0, maintenance: 0 }
  for (const row of productLinkedDevices.value) {
    const status = String(row.status || '').toLowerCase()
    if (status === 'available') bucket.available += 1
    else if (status === 'reserved') bucket.reserved += 1
    else if (status === 'in_use') bucket.in_use += 1
    else if (status === 'maintenance') bucket.maintenance += 1
  }
  return bucket
})

function productNameById(productId) {
  const item = store.products.find(row => row.id === productId)
  if (!item) return `Product #${productId}`
  return `${item.sku} - ${item.name}`
}

function addAccessoryRow() {
  const accessoryId = Number(newAccessoryProductId.value || 0)
  if (!accessoryId) return

  const quantity = Math.max(Number(newAccessoryQty.value || 1), 1)
  const existing = (productForm.value.accessories || []).find(item => item.accessory_product_id === accessoryId)
  if (existing) {
    existing.quantity = quantity
    existing.required = !!newAccessoryRequired.value
    existing.is_scannable = !!newAccessoryScannable.value
  } else {
    productForm.value.accessories = [
      ...(productForm.value.accessories || []),
      {
        accessory_product_id: accessoryId,
        quantity,
        required: !!newAccessoryRequired.value,
        is_scannable: !!newAccessoryScannable.value,
      },
    ]
  }

  newAccessoryProductId.value = null
  newAccessoryQty.value = 1
  newAccessoryRequired.value = false
  newAccessoryScannable.value = true
}

function removeAccessoryRow(accessoryProductId) {
  productForm.value.accessories = (productForm.value.accessories || []).filter(
    item => item.accessory_product_id !== accessoryProductId
  )
}

function addComponentRow() {
  const componentId = Number(newComponentProductId.value || 0)
  if (!componentId) return

  const quantity = Math.max(Number(newComponentQty.value || 1), 1)
  const existing = (productForm.value.components || []).find(item => item.component_product_id === componentId)
  if (existing) {
    existing.quantity = quantity
    existing.is_scannable = !!newComponentScannable.value
  } else {
    productForm.value.components = [
      ...(productForm.value.components || []),
      {
        component_product_id: componentId,
        quantity,
        is_scannable: !!newComponentScannable.value,
      },
    ]
  }

  newComponentProductId.value = null
  newComponentQty.value = 1
  newComponentScannable.value = false
}

function removeComponentRow(componentProductId) {
  productForm.value.components = (productForm.value.components || []).filter(
    item => item.component_product_id !== componentProductId
  )
}

// ── Association mode: create accessory/component without losing parent edits ──

function enterAssociationMode(purpose) {
  if (!productEditing.value?.id) return
  associationMode.value = {
    purpose,
    savedForm: JSON.parse(JSON.stringify(productForm.value)),
    savedEditing: { ...productEditing.value },
    savedImageFile: productImageFile.value,
  }
  productEditing.value = null
  productForm.value = emptyProductForm()
  productForm.value.product_type = purpose === 'accessory' ? 'accessory' : 'equipment'
  applySkuPrefixForType(productForm.value.product_type)
  productDialogError.value = ''
  newAccessoryProductId.value = null
  newAccessoryQty.value = 1
  newAccessoryRequired.value = false
  newAccessoryScannable.value = true
  newComponentProductId.value = null
  newComponentQty.value = 1
  newComponentScannable.value = false
  createEmptyProductFieldRows()
  generateProductSku()
}

function supplierNameById(id) {
  const supplier = companiesStore.productSuppliers.find(s => s.id === id)
  return supplier?.name || `Supplier #${id}`
}

function addSupplierRow() {
  const supplierId = Number(newSupplierId.value || 0)
  if (!supplierId) return

  const existing = (productForm.value.suppliers || []).find(item => item.supplier_id === supplierId)
  if (existing) {
    existing.is_primary = newSupplierIsPrimary.value
    existing.lead_time_days = newSupplierLeadTime.value
    existing.unit_cost = newSupplierUnitCost.value
  } else {
    productForm.value.suppliers = [
      ...(productForm.value.suppliers || []),
      {
        supplier_id: supplierId,
        is_primary: newSupplierIsPrimary.value,
        lead_time_days: newSupplierLeadTime.value,
        unit_cost: newSupplierUnitCost.value,
        vendor_product_id: null,
        vendor_product: null,
      },
    ]
  }

  if (newSupplierIsPrimary.value) {
    productForm.value.suppliers.forEach(s => {
      if (s.supplier_id !== supplierId) s.is_primary = false
    })
  }

  newSupplierId.value = null
  newSupplierLeadTime.value = null
  newSupplierUnitCost.value = null
  newSupplierIsPrimary.value = false
  editingSupplierId.value = null
}

function removeSupplierRow(supplierId) {
  productForm.value.suppliers = (productForm.value.suppliers || []).filter(
    item => item.supplier_id !== supplierId
  )
  if (editingSupplierId.value === supplierId) {
    editingSupplierId.value = null
  }
}

function togglePrimarySupplier(supplierId) {
  const suppliers = productForm.value.suppliers || []
  const target = suppliers.find(s => s.supplier_id === supplierId)
  if (!target) return
  const makingPrimary = !target.is_primary
  suppliers.forEach(s => {
    s.is_primary = s.supplier_id === supplierId ? makingPrimary : false
  })
}

function startEditSupplier(row) {
  editingSupplierId.value = row.supplier_id
  editLeadTime.value = row.lead_time_days ?? null
  editUnitCost.value = row.unit_cost ?? null
}

function saveEditSupplier() {
  const row = (productForm.value.suppliers || []).find(s => s.supplier_id === editingSupplierId.value)
  if (row) {
    row.lead_time_days = editLeadTime.value
    row.unit_cost = editUnitCost.value
  }
  editingSupplierId.value = null
}

function cancelEditSupplier() {
  editingSupplierId.value = null
}

function openVendorPicker(supplierId) {
  linkingSupplierId.value = supplierId
  vendorPickerOpen.value = true
}

function onVendorPicked(vp) {
  const row = (productForm.value.suppliers || []).find(s => s.supplier_id === linkingSupplierId.value)
  if (row && vp) {
    row.vendor_product_id = vp.id
    row.vendor_product = {
      id: vp.id,
      sku: vp.sku ?? null,
      name: vp.name,
      brand: vp.brand ?? null,
      unit_cost: vp.unit_cost ?? null,
      currency: vp.currency ?? null,
      stock_quantity: vp.stock_quantity ?? null,
      availability: vp.availability ?? null,
      product_url: vp.product_url ?? null,
      image_url: vp.image_url ?? null,
    }
  }
  linkingSupplierId.value = null
}

function unlinkVendorItem(supplierId) {
  const row = (productForm.value.suppliers || []).find(s => s.supplier_id === supplierId)
  if (row) {
    row.vendor_product_id = null
    row.vendor_product = null
  }
}

async function reorderSupplier(row) {
  if (!productEditing.value?.id || !row.id) return
  reorderRow.value = row
  reorderDest.value = 'new'
  reorderExistingPo.value = null
  reorderPoOptions.value = []
  try {
    await purchasingStore.fetchPurchaseOrders()
    const pos = purchasingStore.purchaseOrders
    const companyId = row.supplier_company_id
    reorderPoOptions.value = pos
      .filter(
        (p) =>
          ['draft', 'partial'].includes(p.status) &&
          (companyId == null || p.supplier_company_id === companyId)
      )
      .map((p) => ({
        label: `${p.po_number} — ${p.supplier_name || ''} (${p.status})`,
        value: p.id,
      }))
  } catch {
    reorderPoOptions.value = []
  }
  reorderDialogOpen.value = true
}

const reorderDestOptions = computed(() => [
  { label: t('inventory.reorderDestNew'), value: 'new' },
  { label: t('inventory.reorderDestExisting'), value: 'existing' },
])

async function confirmReorder() {
  if (!reorderRow.value) return
  if (reorderDest.value === 'existing' && !reorderExistingPo.value) return
  reordering.value = true
  try {
    const poId = reorderDest.value === 'new' ? null : reorderExistingPo.value
    const data = await store.reorderProductSupplier(productEditing.value.id, reorderRow.value.id, {
      po_id: poId,
      qty: null,
    })
    reorderDialogOpen.value = false
    $q.notify({ type: 'positive', message: t('inventory.reorderCreatedPo', { po: data.po_number }) })
  } catch (e) {
    const detail = e?.response?.data?.detail
    $q.notify({ type: 'negative', message: detail || t('inventory.reorderFailed') })
  } finally {
    reordering.value = false
  }
}

function loadPrefixMemory() {
  if (typeof window === 'undefined') return
  try {
    const raw = window.localStorage.getItem(PREFIX_MEMORY_STORAGE_KEY)
    if (!raw) return
    const parsed = JSON.parse(raw)
    if (parsed && typeof parsed === 'object') {
      skuPrefixByProductType.value = parsed.skuByType && typeof parsed.skuByType === 'object' ? { ...parsed.skuByType } : {}
    }
  } catch {
    // Ignore invalid local storage data.
  }
}

function persistPrefixMemory() {
  if (typeof window === 'undefined') return
  try {
    window.localStorage.setItem(PREFIX_MEMORY_STORAGE_KEY, JSON.stringify({
      skuByType: skuPrefixByProductType.value,
    }))
  } catch {
    // Ignore storage quota/privacy mode failures.
  }
}

function normalizePrefix(value, fallback = '') {
  const cleaned = String(value || '').trim()
  return cleaned || fallback
}

function rememberSkuPrefixForType(type, prefix) {
  const key = String(type || '').trim()
  if (!key) return
  const normalized = normalizePrefix(prefix)
  if (!normalized) return
  skuPrefixByProductType.value = {
    ...skuPrefixByProductType.value,
    [key]: normalized,
  }
  persistPrefixMemory()
}

function applySkuPrefixForType(type) {
  const key = String(type || '').trim()
  const remembered = key ? skuPrefixByProductType.value[key] : null
  productSkuPrefix.value = normalizePrefix(remembered, 'PRD-')
}

loadPrefixMemory()

function openCreateProduct(presetType) {
  productEditing.value = null
  productForm.value = emptyProductForm()
  if (presetType) {
    productForm.value.product_type = presetType
  }
  applySkuPrefixForType(productForm.value.product_type)
  productDialogError.value = ''
  accessoriesExpanded.value = !isPhone.value
  customFieldsExpanded.value = !isPhone.value
  newAccessoryProductId.value = null
  newAccessoryQty.value = 1
  if (!crewStore.members.length) crewStore.fetchMembers().catch(() => {})
  newAccessoryRequired.value = false
  newAccessoryScannable.value = true
  componentsExpanded.value = !isPhone.value
  newComponentProductId.value = null
  newComponentQty.value = 1
  newComponentScannable.value = false
  createEmptyProductFieldRows()
  autoBaseline.value = cloneForm(productForm.value)
  generateProductSku()
}

async function generateProductSku(force = false) {
  if (!force && productForm.value.sku) {
    return
  }
  generatingProductSku.value = true
  try {
    rememberSkuPrefixForType(
      productForm.value.product_type,
      productSkuPrefix.value
    )
    const sku = await store.generateProductSku(productSkuPrefix.value)
    if (sku) {
      productForm.value.sku = sku
    }
  } finally {
    generatingProductSku.value = false
  }
}

function openEditProduct(product) {
  const brand = product.brand ?? ''
  const manufacturer = product.manufacturer ?? ''
  productEditing.value = product
  productForm.value = {
    sku: product.sku ?? '',
    name: product.name ?? '',
    category_id: product.category_id ?? null,
    supplier_name: product.supplier_name ?? '',
    brand,
    manufacturer,
    brand_url: brand ? (brandLinks.value[brand] || '') : '',
    manufacturer_url: manufacturer ? (manufacturerLinks.value[manufacturer] || '') : '',
    product_type: product.product_type ?? 'equipment',
    tracking_mode: product.tracking_mode ?? 'serialized',
    accessories: Array.isArray(product.accessories)
      ? product.accessories.map(item => ({
          accessory_product_id: item.accessory_product_id,
          quantity: Number(item.quantity || 1),
          required: !!item.required,
          is_scannable: item.is_scannable !== false,
        }))
      : [],
    components: Array.isArray(product.components)
      ? product.components.map(item => ({
          component_product_id: item.component_product_id,
          quantity: Number(item.quantity || 1),
          is_scannable: !!item.is_scannable,
        }))
      : [],
    suppliers: Array.isArray(product.suppliers)
      ? product.suppliers.map(item => ({
          id: item.id,
          supplier_id: item.supplier_id,
          is_primary: !!item.is_primary,
          lead_time_days: item.lead_time_days ?? null,
          unit_cost: item.unit_cost ?? null,
          vendor_product_id: item.vendor_product_id ?? null,
          vendor_product: item.vendor_product ?? null,
        }))
      : [],
    weight_kg: product.weight_kg ?? null,
    height_cm: product.height_cm ?? null,
    width_cm: product.width_cm ?? null,
    depth_cm: product.depth_cm ?? null,
    maintenance_interval_days: product.maintenance_interval_days ?? null,
    power_consumption_watts: product.power_consumption_watts ?? null,
    daily_rate: product.daily_rate ?? 0,
    replace_cost: product.replace_cost ?? 0,
    min_stock_level: product.min_stock_level ?? null,
    min_order_qty: product.min_order_qty ?? null,
    is_public: product.is_public ?? false,
    inspect_on_return: product.inspect_on_return ?? false,
    owner_crew_id: product.owner_crew_id ?? null,
    specs: product.specs && typeof product.specs === 'object' ? { ...product.specs } : {},
  }
  autoBaseline.value = cloneForm(productForm.value)
  manualSpecGroups.value = []
  applySkuPrefixForType(productForm.value.product_type)
  productDialogError.value = ''
  accessoriesExpanded.value = !isPhone.value
  suppliersExpanded.value = !isPhone.value
  customFieldsExpanded.value = !isPhone.value
  newAccessoryProductId.value = null
  newAccessoryQty.value = 1
  newAccessoryRequired.value = false
  componentsExpanded.value = !isPhone.value
  if (!crewStore.members.length) crewStore.fetchMembers().catch(() => {})
  newComponentProductId.value = null
  newComponentQty.value = 1
  loadProductFieldRows(product.id)
}

function normalizeOptionalUrl(value) {
  const url = String(value || '').trim()
  return url || null
}

async function persistInlineProductDefaults() {
  const nextBrandOptions = [...settingsStore.brandOptions]
  const nextManufacturerOptions = [...settingsStore.manufacturerOptions]
  const nextBrandMap = { ...(settingsStore.brandManufacturerMap || {}) }
  const nextBrandLinks = { ...(settingsStore.brandLinks || {}) }
  const nextManufacturerLinks = { ...(settingsStore.manufacturerLinks || {}) }

  const brand = String(productForm.value.brand || '').trim()
  const manufacturer = String(productForm.value.manufacturer || '').trim()
  const brandUrl = normalizeOptionalUrl(productForm.value.brand_url)
  const manufacturerUrl = normalizeOptionalUrl(productForm.value.manufacturer_url)

  if (brand && !nextBrandOptions.includes(brand)) nextBrandOptions.push(brand)
  if (manufacturer && !nextManufacturerOptions.includes(manufacturer)) nextManufacturerOptions.push(manufacturer)

  if (brand && manufacturer) {
    nextBrandMap[brand] = manufacturer
  }

  if (brand && brandUrl) nextBrandLinks[brand] = brandUrl
  if (brand && !brandUrl && nextBrandLinks[brand]) delete nextBrandLinks[brand]

  if (manufacturer && manufacturerUrl) nextManufacturerLinks[manufacturer] = manufacturerUrl
  if (manufacturer && !manufacturerUrl && nextManufacturerLinks[manufacturer]) delete nextManufacturerLinks[manufacturer]

  await settingsStore.updateProductDefaults({
    brand_options: nextBrandOptions,
    manufacturer_options: nextManufacturerOptions,
    default_brand: settingsStore.defaultBrand,
    default_manufacturer: settingsStore.defaultManufacturer,
    brand_manufacturer_map: nextBrandMap,
    brand_links: nextBrandLinks,
    manufacturer_links: nextManufacturerLinks,
  })
}

function onBrandChanged(value) {
  const brand = String(value || '').trim()
  productForm.value.brand = brand
  productForm.value.brand_url = brand ? (brandLinks.value[brand] || '') : ''
  if (brand && brandManufacturerMap.value[brand]) {
    productForm.value.manufacturer = brandManufacturerMap.value[brand]
    onManufacturerChanged(brandManufacturerMap.value[brand])
  }
}

function onManufacturerChanged(value) {
  const manufacturer = String(value || '').trim()
  productForm.value.manufacturer = manufacturer
  productForm.value.manufacturer_url = manufacturer ? (manufacturerLinks.value[manufacturer] || '') : ''
}

function addBrandToStore(value) {
  if (!value || settingsStore.brandOptions.includes(value)) return
  settingsStore.brandOptions.push(value)
  settingsStore.brandOptions.sort((a, b) => a.localeCompare(b))
}

function addManufacturerToStore(value) {
  if (!value || settingsStore.manufacturerOptions.includes(value)) return
  settingsStore.manufacturerOptions.push(value)
  settingsStore.manufacturerOptions.sort((a, b) => a.localeCompare(b))
}

function onNewBrandValue(value, done) {
  const normalized = String(value || '').trim()
  addBrandToStore(normalized)
  done(normalized, 'add-unique')
  onBrandChanged(normalized)
}

function onNewManufacturerValue(value, done) {
  const normalized = String(value || '').trim()
  addManufacturerToStore(normalized)
  done(normalized, 'add-unique')
  onManufacturerChanged(normalized)
}

function getBrandLink(brand) {
  if (!brand) return ''
  return brandLinks.value[brand] || ''
}

function getManufacturerLink(manufacturer) {
  if (!manufacturer) return ''
  return manufacturerLinks.value[manufacturer] || ''
}

async function saveProduct() {
  const valid = await productFormRef.value?.validate()
  if (!valid) return

  // A supplier link to a vendor catalog item must carry a unit cost, either from
  // the catalog item or entered manually, otherwise the resulting PO line would
  // have no price.
  const badLink = (productForm.value.suppliers || []).find(
    (s) => s.vendor_product_id && s.unit_cost == null && (s.vendor_product?.unit_cost == null)
  )
  if (badLink) {
    $q.notify({ type: 'negative', message: t('inventory.linkNeedsPrice') })
    return
  }

  saving.value = true
  productDialogError.value = ''
  try {
    await persistInlineProductDefaults()
    const wasNew = !productEditing.value?.id
    const flushResult = await autoForm.flush('manual-save')
    if (!flushResult.ok) throw new Error(flushResult.error)
    const savedProduct = flushResult.result || productEditing.value
    if (!savedProduct?.id) throw new Error(t('inventory.failedSaveProduct') || 'Failed to save product')

    await store.updateProductAccessories(savedProduct.id, productForm.value.accessories || [])
    await store.updateProductComponents(savedProduct.id, productForm.value.components || [])
    await store.updateProductSuppliers(savedProduct.id, productForm.value.suppliers || [])
    $q.notify({ type: 'positive', message: wasNew ? 'Product created' : 'Product updated' })

    if (savedProduct?.id) {
      await customFieldsStore.saveEntityValues('product', savedProduct.id, productFieldRows.value.map(row => ({
        field_definition_id: row.field_definition_id,
        value: row.value,
      })))
      if (imageCleared.value && existingImageFileId.value) {
        await api.delete(`/api/v1/storage/files/${existingImageFileId.value}`).catch(() => {})
      } else if (productImageFile.value) {
        if (existingImageFileId.value) {
          await api.delete(`/api/v1/storage/files/${existingImageFileId.value}`).catch(() => {})
        }
        await uploadProductImage(savedProduct.id)
      }
    }

    if (associationMode.value && savedProduct?.id) {
      const { purpose, savedEditing } = associationMode.value
      associationMode.value = null

      // Ensure the newly created product is in the store (fetchAll may have replaced it)
      if (!store.products.find(p => p.id === savedProduct.id)) {
        store.products = [...store.products, savedProduct]
      }

      const updatedParent = store.products.find(p => p.id === savedEditing.id)
      if (updatedParent) {
        const existingItems = purpose === 'accessory'
          ? (updatedParent.accessories || [])
          : (updatedParent.components || [])
        if (purpose === 'accessory') {
          await store.updateProductAccessories(savedEditing.id, [...existingItems, { accessory_product_id: savedProduct.id, quantity: 1, required: false }])
        } else {
          await store.updateProductComponents(savedEditing.id, [...existingItems, { component_product_id: savedProduct.id, quantity: 1 }])
        }
      }

      // Re-ensure the new product is in the store (fetchAll inside updateProduct* may have replaced it again)
      if (!store.products.find(p => p.id === savedProduct.id)) {
        store.products = [...store.products, savedProduct]
      }

      const refreshed = store.products.find(p => p.id === savedEditing.id)
      if (refreshed) {
        await openEditProduct(refreshed)
      }
      return
    }

    emit('update:modelValue', false)
    emit('saved')
  } catch (error) {
    productDialogError.value = error?.response?.data?.detail || 'Failed to save product'
  } finally {
    saving.value = false
  }
}

function closeProductDialog() {
  cleanupProductImage()
  productImageFile.value = null
  existingImageFileId.value = null
  imageCleared.value = false
  emit('update:modelValue', false)
}

// Delete the product currently being edited. If it still has linked devices the
// server rejects the request unless we also delete those devices, so when that is
// the case we ask for confirmation that includes removing them.
function confirmDeleteProduct() {
  const id = props.product?.id
  if (!id) return
  const deviceCount = props.product?.total_devices || 0
  const message = deviceCount > 0
    ? t('inventory.deleteProductWithDevicesConfirm', { name: props.product?.name || '', count: deviceCount })
    : t('inventory.deleteProductConfirm', { name: props.product?.name || '' })
  $q.dialog({
    title: t('inventory.deleteProduct'),
    message,
    cancel: t('app.actions.cancel'),
    ok: { label: t('app.actions.delete'), color: 'negative' },
    persistent: true,
  }).onOk(async () => {
    try {
      await store.deleteProduct(id, { deleteLinkedDevices: deviceCount > 0 })
      $q.notify({ type: 'positive', message: t('inventory.productDeleted') })
      emit('update:modelValue', false)
      emit('deleted', id)
    } catch (err) {
      $q.notify({ type: 'negative', message: err?.response?.data?.detail || t('app.actions.deleteFailed') })
    }
  })
}

function onProductImageSelected() {
  cleanupProductImage()
  if (productImageFile.value) {
    productImageUrl.value = URL.createObjectURL(productImageFile.value)
    imageCleared.value = false
  } else {
    productImageUrl.value = ''
  }
}

function clearProductImage() {
  cleanupProductImage()
  productImageFile.value = null
  imageCleared.value = true
}

async function uploadProductImage(productId) {
  if (!productImageFile.value || !productId) return
  const formData = new FormData()
  formData.append('file', productImageFile.value)
  formData.append('entity_type', 'product')
  formData.append('entity_id', String(productId))
  formData.append('category', 'product-image')
  await api.post('/api/v1/storage/files', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

async function loadExistingProductImage(productId) {
  existingImageFileId.value = null
  if (!productId) {
    cleanupProductImage()
    return
  }
  try {
    const { data } = await api.get('/api/v1/storage/files', {
      params: { entity_type: 'product', entity_id: productId, category: 'product-image' },
    })
    const files = Array.isArray(data) ? data : []
    if (files.length) {
      existingImageFileId.value = files[0].id
    }
  } catch {
    existingImageFileId.value = null
  }
  await fetchExistingProductImage(productId)
}

watch(() => props.modelValue, async (open) => {
  if (open) {
    imageCleared.value = false
    existingImageFileId.value = null
    if (!customFieldsStore.definitions.length) {
      await customFieldsStore.fetchDefinitions()
    }
    if (!companiesStore.companies.length) {
      companiesStore.fetchAll().catch(() => {})
    }
    if (props.product) {
      await openEditProduct(props.product)
      await loadExistingProductImage(props.product.id)
    } else {
      openCreateProduct()
    }
  } else {
    cleanupProductImage()
    productImageFile.value = null
    existingImageFileId.value = null
    imageCleared.value = false
  }
})
</script>

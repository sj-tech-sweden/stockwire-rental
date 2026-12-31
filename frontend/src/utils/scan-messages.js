// Scan responses (POST /inventory/scan/process and packing scans) carry a
// stable `message_code` + `message_params` next to the English `message`.
// Map each code to an i18n key so the result shows in the user's language.
export const SCAN_MESSAGE_KEYS = {
  rental_product_not_found: 'scan.rentalProductNotFound',
  rental_received: 'scan.rentalReceived',
  rental_scanned_out: 'scan.rentalScannedOut',
  rental_scanned_in: 'scan.rentalScannedIn',
  rental_returned: 'scan.rentalReturned',
  device_not_found: 'scan.deviceNotFound',
  ambiguous_code: 'scan.ambiguousCodeMessage',
  device_found: 'scan.deviceFound',
  moved_into_case: 'scan.movedIntoCase',
  moved_to_zone: 'scan.deviceMovedToZone',
  assigned_component: 'scan.assignedAsComponent',
  maintenance_scheduled: 'scan.maintenanceScheduled',
  defect_reported: 'settings.notifications.eventDefectReported',
  scanned_out: 'scan.scannedOutToJob',
  case_scanned_out: 'scan.caseScannedOutToJob',
  packed_in_case: 'scan.alreadyOutNowInCase',
  case_opened: 'scan.caseOpened',
  moved_from_job: 'jobMoves.moved',
  case_moved_from_job: 'jobMoves.caseMoved',
  bulk_moved_from_job: 'jobMoves.unitsMoved',
  device_broken_on_job: 'jobMoves.errorBroken',
  scanned_in: 'scan.scannedInFromJob',
  case_scanned_in: 'scan.caseScannedInFromJob',
  scanned_in_global: 'scan.scannedInGlobal',
  scan_failed: 'scan.scanFailed',
  // Errors (409/404/400 bodies carry the same message_code/message_params)
  rental_none_on_hand: 'scan.rentalNoneOnHand',
  case_not_found: 'scan.caseNotFound',
  move_into_itself: 'scan.moveIntoItself',
  target_not_a_case: 'scan.targetNotACase',
  case_not_on_job: 'warehouse.packing.errorCaseNotOnJob',
  case_units_too_many: 'warehouse.packing.errorUnitsTooMany',
  device_not_on_job: 'warehouse.packing.errorDeviceNotOnJob',
  location_not_found: 'scan.locationNotFound',
  parent_device_not_found: 'scan.parentDeviceNotFound',
  component_of_itself: 'scan.componentOfItself',
  already_scanned_out: 'scan.alreadyScannedOutToJob',
  device_out_on_job: 'scan.deviceOutOnOtherJob',
  device_in_maintenance: 'scan.deviceInMaintenance',
  device_in_quarantine: 'scan.deviceInQuarantine',
  device_in_transit: 'scan.deviceInTransit',
  device_missing: 'scan.deviceMissing',
  device_retired: 'scan.deviceRetired',
  device_sold: 'scan.deviceSold',
  device_in_use: 'scan.deviceAlreadyInUse',
  device_not_scanned_out: 'scan.deviceNotScannedOut',
  job_code_required: 'scan.jobCodeRequired',
  job_not_found: 'jobs.jobNotFound',
  job_completed: 'scan.jobCompletedNoScanOut',
  job_cancelled: 'scan.jobCancelledNoScanOut',
  scan_targets_missing: 'scan.scanTargetsMissing',
  packing_session_not_found: 'scan.packingSessionNotFound',
  packing_session_closed: 'scan.packingSessionClosed',
  scan_in_progress: 'scan.scanInProgress',
  // Bulk (counted) products
  bulk_product_found: 'bulkStock.scanProductFound',
  bulk_quantity_required: 'bulkStock.scanQuantityRequired',
  bulk_scanned_out: 'bulkStock.scannedOut',
  bulk_scanned_in: 'bulkStock.scannedIn',
  bulk_moved: 'bulkStock.moved',
  bulk_quantity_invalid: 'bulkStock.errorQuantityInvalid',
  bulk_zone_required: 'bulkStock.errorZoneRequired',
  bulk_not_enough_in_zone: 'bulkStock.errorNotEnoughInZone',
  bulk_not_enough_on_hand: 'bulkStock.errorNotEnoughOnHand',
  bulk_more_than_out: 'bulkStock.errorMoreThanOut',
  bulk_not_out: 'bulkStock.errorNotOut',
  bulk_job_required: 'bulkStock.errorJobRequired',
  bulk_from_zone_required: 'bulkStock.errorFromZoneRequired',
  bulk_action_unsupported: 'bulkStock.errorActionUnsupported',
  bulk_product_no_devices: 'bulkStock.errorNoDevices',
  bulk_owner_required: 'bulkStock.errorOwnerRequired',
  bulk_owner_not_found: 'bulkStock.errorOwnerNotFound',
  bulk_zone_other_owner: 'bulkStock.errorZoneOtherOwner',
  bulk_owner_same: 'bulkStock.errorOwnerSame',
  bulk_move_same_zone: 'bulkStock.errorMoveSameZone',
  product_not_consumable: 'bulkStock.errorNotConsumable',
  // Return check-in
  missing_found: 'returns.missingFound',
  return_device_required: 'returns.errorDeviceRequired',
  return_product_required: 'returns.errorProductRequired',
  return_device_not_on_job: 'returns.errorDeviceNotOnJob',
  return_device_not_out: 'returns.errorDeviceNotOut',
  return_already_missing: 'returns.errorAlreadyMissing',
  product_not_subrental: 'returns.errorNotSubrental',
  defect_title_required: 'returns.errorDefectTitleRequired',
  job_items_outstanding: 'returns.errorItemsOutstanding',
  return_follow_up_closed: 'returns.errorFollowUpClosed',
  device_not_quarantined: 'returns.errorNotQuarantined',
  return_found_needs_scan: 'returns.errorFoundNeedsScan',
  return_found_quantity_invalid: 'returns.errorFoundQuantity',
  charge_back_not_chargeable: 'returns.errorChargeNotChargeable',
  charge_back_exists: 'returns.errorChargeExists',
  charge_back_amount_required: 'returns.errorChargeAmountRequired',
  // Stocktake
  stocktake_wrong_status: 'stocktake.errorWrongStatus',
  stocktake_zone_out_of_scope: 'stocktake.errorZoneOutOfScope',
  stocktake_product_out_of_scope: 'stocktake.errorProductOutOfScope',
  stocktake_scope_required: 'stocktake.errorScopeRequired',
  stocktake_scope_lost: 'stocktake.errorScopeLost',
  stocktake_nothing_to_count: 'stocktake.errorNothingToCount',
  stocktake_product_not_found: 'stocktake.errorProductNotFound',
  stocktake_line_not_found: 'stocktake.errorLineNotFound',
  stocktake_line_not_actionable: 'stocktake.errorLineNotActionable',
  product_not_bulk: 'stocktake.errorNotBulk',
  stocktake_missing: 'stocktake.auditMissing',
  stocktake_found: 'stocktake.auditFound',
  stocktake_moved: 'stocktake.auditMoved',
  stocktake_quantity: 'stocktake.auditQuantity',
  // Transfers between sites
  transfer_same_site: 'transfers.errors.transferSameSite',
  transfer_not_editable: 'transfers.errors.transferNotEditable',
  transfer_quantity_invalid: 'transfers.errors.transferQuantityInvalid',
  transfer_line_packed: 'transfers.errors.transferLinePacked',
  transfer_line_full: 'transfers.errors.transferLineFull',
  transfer_device_unavailable: 'transfers.errors.transferDeviceUnavailable',
  transfer_device_wrong_site: 'transfers.errors.transferDeviceWrongSite',
  transfer_zone_wrong_site: 'transfers.errors.transferZoneWrongSite',
  transfer_nothing_packed: 'transfers.errors.transferNothingPacked',
  transfer_not_packing: 'transfers.errors.transferNotPacking',
  transfer_not_in_transit: 'transfers.errors.transferNotInTransit',
  transfer_device_not_on_order: 'transfers.errors.transferDeviceNotOnOrder',
  transfer_product_not_on_order: 'transfers.errors.transferProductNotOnOrder',
  transfer_receive_too_many: 'transfers.errors.transferReceiveTooMany',
  transfer_not_cancellable: 'transfers.errors.transferNotCancellable',
  transfer_partly_received: 'transfers.errors.transferPartlyReceived',
  transfer_product_not_owned: 'transfers.errors.transferProductNotOwned',
  transfer_required: 'transfers.errors.transferRequired',
  scan_code_ambiguous: 'transfers.errors.scanCodeAmbiguous',
  site_not_found: 'transfers.errors.siteNotFound',
}

// Unknown codes, or a response without one (older backend, queued replay),
// fall back to the backend's text.
export function translateScanMessage(t, response) {
  const key = SCAN_MESSAGE_KEYS[response?.message_code]
  if (!key) return response?.message || ''
  const params = response.message_params || {}
  let text = t(key, params)
  if (params.skipped) text += ` (${t('scan.caseContentsSkipped', { count: params.skipped })})`
  if (params.into_case) text += ` (${t('scan.inOpenCase', { case: params.into_case })})`
  if (params.case_not_used) text += ` (${t('scan.openCaseNotUsed', { case: params.case_not_used })})`
  if (params.left_broken) text += `. ${t('jobMoves.leftBroken', { devices: params.left_broken, job: params.from_job })}`
  if (params.hired) text += `. ${t('jobMoves.hired', { job: params.from_job })}`
  if (params.jobs_overlap && params.from_job) text += `. ${t('jobMoves.overlap', { job: params.from_job })}`
  return text
}

// The text for a failed scan request: the translated message when the error
// body has a message_code, else its `detail` string, else `fallback`.
export function translateScanError(t, error, fallback = '') {
  const data = error?.response?.data
  const detail = typeof data?.detail === 'string' ? data.detail : ''
  return translateScanMessage(t, { message: detail, message_code: data?.message_code, message_params: data?.message_params }) || fallback
}

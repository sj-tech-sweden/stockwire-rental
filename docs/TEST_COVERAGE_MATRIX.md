# Test Coverage Matrix

Last reviewed: 2026-12-21

This matrix maps Stockwire Rental functionality to automated tests and CI. The
warehouse-management rows follow the issues tracked in
[#1013](https://github.com/sj-tech-sweden/stockwire-rental/issues/1013); see
[ROADMAP_FROM_ISSUES.md](ROADMAP_FROM_ISSUES.md).

## Legend

- Backend tests: `backend/tests/*.py`
- Frontend unit/smoke: `frontend/tests/unit/*.test.js` (and `tests/*.test.js`)
- Frontend E2E: `frontend/tests/e2e/*.spec.ts`
- CI workflows: `.github/workflows/ci.yml` (frontend tests, build, E2E), `.github/workflows/backend-ci.yml` (backend tests, migrations)

## Warehouse management (#1013)

| Issue / feature | Backend tests | Frontend tests | E2E tests |
| --- | --- | --- | --- |
| #1012 Device status state machine | `test_device_status.py`, `test_job_device_guards.py` | `job-device-guards.test.js` | `scan-device-lifecycle.spec.ts` |
| #1004 Stock movements ledger, current allocation | `test_stock_movements.py` | n/a (server-side) | n/a |
| #1005 Bulk stock and consumables | `test_bulk_stock.py`, `test_inventory_bulk_owner.py` | `bulk-stock.test.js`, `job-bulk-stock-card.test.js`, `inventory.bulk-owner.test.js` | n/a |
| #1007 Return check-in | `test_return_check_in.py` | `return-check-in.test.js` | n/a |
| #1006 Stocktake and cycle counting | `test_stocktake.py` | `stocktake.test.js` | n/a |
| #1008 Pick lists in walk order | `test_warehouse_pick_list.py`, `test_warehouse_packing.py` | `packing-pick-list.test.js`, `packing-and-realtime.test.js`, `warehouse-walk.test.js` | n/a |
| #1009 Sites and transfers | `test_sites.py`, `test_site_availability.py`, `test_transfer_orders.py`, `test_led_warehouse_id.py` | `sites-store.test.js`, `sites-settings.test.js`, `site-components.test.js`, `transfers-store.test.js`, `transfer-detail-page.test.js`, `transfer-picking.test.js` | n/a |
| #1010 Utilisation, payback and shrinkage reports | `test_warehouse_reports.py`, `test_warehouse_dashboard.py` | `warehouse-reports.test.js`, `warehouse-dashboard.test.js` | n/a |
| #1011 Job syncs (job runner, sync log, external links, connectors) | `test_job_runner.py`, `test_integration_sync_log.py`, `test_integration_outbox.py`, `test_external_links_sync.py`, `test_external_links_migration.py`, `test_twenty_*.py`, `test_eventory_*.py`, `test_productionplanner_*.py`, `test_partner_*.py` | `integration-sync-log.test.js`, `twenty-links.test.js` | n/a |
| #1228 Gear straight from one job to the next | `test_job_moves.py`, `test_warehouse_reports.py` | `job-moves.test.js`, `job-bulk-stock-card.test.js` | n/a |
| Scan processing, one test per action (`inventory/scan_service.py`) | `test_scan_service.py` (each device, rental and bulk action), `test_scan_rules.py` (double scans, cases, events) | `scan-workflow.test.js`, `scan-jobs.test.js`, `scan-reliability.test.js`, `scan-packing-followup.test.js`, `scan-camera.test.js`, `offline-scan-replay.test.js` | `scan-device-lifecycle.spec.ts` |
| Realtime event on every write route | `test_realtime_coverage.py` (all route modules, including the split inventory and settings routes) | `realtime-sync-subscribers.test.js` | n/a |

## Other areas

| Domain / feature | Backend tests | Frontend tests | E2E tests |
| --- | --- | --- | --- |
| Health, bootstrap, auth | `test_health.py`, `test_modules.py`, `test_api_crud.py::test_auth_crud`, `test_auth_*.py`, `test_oidc_jwt_migration.py` | `router.smoke.test.js`, `stores.smoke.test.js`, `users.spec.js`, `users.store.spec.js` | `setup-login-create-user.spec.ts` |
| Inventory products, devices, zones, categories | `test_api_crud.py::test_inventory_crud`, `test_product_links.py`, `test_product_supplier_links.py` | `inventory-overview.test.js`, `selection-bar.test.js`, `inventory.bulk.*.test.js`, `inventory-snapshot-safety.test.js` | `inventory-settings-custom-fields.spec.ts` |
| Defects and maintenance | `test_scan_service.py` (scan actions), `test_api_crud.py` | `inventory-defects-offline.test.js`, `orbit-sync-defects.test.js`, `maintenance-links.test.js` | n/a |
| Jobs and requirements | `test_jobs_single.py`, `test_jobs_bulk.py`, `test_job_linked_records.py`, `test_job_external_links.py` | `jobs-store-requirements.test.js`, `job-requirements-*.test.js`, `job-pricing.test.js` | route smoke |
| Case suggestions | `test_case_suggestions.py` | `case-suggestions.test.js`, `case-settings-page.test.js` | n/a |
| Finance, currencies, FX | `test_api_crud.py::test_jobs_and_finance_crud`, `test_fx_schedule.py` | `currencies.test.js` | `finance-transaction-flow.spec.ts` |
| Purchasing, quotes, reports | `test_purchasing.py`, `test_quotes.py`, `test_reports.py` | n/a | n/a |
| Labels | `test_api_crud.py::test_settings_modules_crud` | n/a | `labels-template-flow.spec.ts` |
| Settings (split into `settings/routes/`) | `test_api_crud.py::test_settings_modules_crud`, `test_settings_secret_exposure.py`, `test_eventory_token.py` (safe outbound requests), `test_stagewire_deeplink.py` (job links and linked venues) | `notification-settings-source.test.js`, `case-settings-page.test.js` | `inventory-settings-custom-fields.spec.ts` |
| Warehouse LEDs, map and 3D view | `test_esphome_config.py`, `test_led_warehouse_id.py`, `test_product_models.py` | `warehouse-leds-store.test.js`, `product-models.test.js`, `product-models-store.test.js`, `product-model-field.test.js`, `bulk-product-dialog.test.js`, `warehouse-plan.test.js`, `warehouse-scene.test.js`, `warehouse-3d-tab.test.js` | n/a |
| Offline queue and realtime | `test_realtime_hub.py`, `test_realtime_rooms.py` | `realtime-client.test.js`, `store-snapshot-hydration.test.js`, `crew-store-offline.test.js` | n/a |
| Assistant and MCP | `test_assistant.py`, `test_mcp_server.py`, `test_mcp_oauth.py` | n/a | n/a |
| i18n | n/a | `i18n-locale-integrity.test.js`, `i18n.locale-resolution.test.js` | n/a |

## CI enforcement

- `ci.yml`
  - frontend unit/smoke tests (`npm run test:smoke`)
  - frontend build (`npm run build`)
  - Playwright E2E across Chromium, Firefox and WebKit
- `backend-ci.yml`
  - backend tests (`pytest`)
  - Alembic upgrade, downgrade and upgrade again

## Remaining gap notes

- No E2E scenarios yet for stocktake, return check-in, transfers or the warehouse reports; their flows are covered by backend and unit tests only.
- Many frontend page tests read the page source instead of mounting it. The scan page's are pointed at `tests/unit/helpers/scan-page-source.js`, which reads the page and its cards together.

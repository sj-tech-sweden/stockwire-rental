# Roadmap Mapped From Issues

Last reviewed: 2026-12-21

The current roadmap is the warehouse-management work tracked in
[#1013](https://github.com/sj-tech-sweden/stockwire-rental/issues/1013). It came
out of a review of the codebase in December 2026. Order matters: the first two
issues change the data model the rest builds on.

The roadmap that this file used to hold was mapped from the old WarehouseCore
issue list (`cores/issues.json`, no longer in the repository). Its issue numbers
are not this repository's; see [Earlier backlog](#earlier-backlog).

## Warehouse management (#1013)

All issues in #1013 are done.

### Foundations

| Issue | What it delivered | Pull requests |
| --- | --- | --- |
| [#1012](https://github.com/sj-tech-sweden/stockwire-rental/issues/1012) Device status as a state machine | `DeviceStatus` enum and transition table (`inventory/device_status.py`), database check | #1014 |
| [#1004](https://github.com/sj-tech-sweden/stockwire-rental/issues/1004) Stock movements ledger and current allocation | Append-only `stock_movements`, `devices.current_job_id`, history rebuilt from the scan log (`inventory/movements.py`) | #1016, #1018 |

### Core warehouse gaps

| Issue | What it delivered | Pull requests |
| --- | --- | --- |
| [#1005](https://github.com/sj-tech-sweden/stockwire-rental/issues/1005) Quantity-tracked (bulk) stock and consumables | `Product.tracking_mode`, `stock_levels` per zone, returning leftover consumables (`inventory/bulk_stock.py`) | #1019 |
| [#1007](https://github.com/sj-tech-sweden/stockwire-rental/issues/1007) Return check-in | Missing, damaged, consumed and partner returns, quarantine on return, follow-up reminders and charge-backs (`jobs/returns.py`) | #1020, #1022 |
| [#1006](https://github.com/sj-tech-sweden/stockwire-rental/issues/1006) Stocktake and cycle counting | Count sessions, variance review and applying counts (`inventory/stocktake.py`) | #1081 |
| [#1008](https://github.com/sj-tech-sweden/stockwire-rental/issues/1008) Pick lists sorted by location | Packing pick list in walk order, with LED lighting | #1023 |

### Later / as needed

| Issue | What it delivered | Pull requests |
| --- | --- | --- |
| [#1009](https://github.com/sj-tech-sweden/stockwire-rental/issues/1009) Multiple sites and transfers | Sites, per-site availability, transfer orders, in-transit status, per-site LED topics | #1062, #1064, #1066, #1067, #1068, #1069 |
| [#1010](https://github.com/sj-tech-sweden/stockwire-rental/issues/1010) Utilisation, payback and shrinkage reports | Warehouse reports, dashboard widgets and report generator source (`reports/warehouse.py`) | #1084 |

### Integrations

| Issue | What it delivered | Pull requests |
| --- | --- | --- |
| [#1011](https://github.com/sj-tech-sweden/stockwire-rental/issues/1011) Consolidate the job syncs | One job runner, one sync log, `external_links`, a connector interface; all sync functionality kept | #1025, #1026, #1028, #1029 and follow-ups |

### Also worth doing alongside

- Split the largest files touched by the issues above:
  - `backend/app/domain/inventory/router.py` is now an aggregator over `inventory/routes/`.
  - Scan processing is its own service (`inventory/scan_service.py`, one handler per action) with a test per action in `backend/tests/test_scan_service.py`.
  - `backend/app/domain/settings/router.py` is now an aggregator over `settings/routes/`, with `settings/store.py`, `settings/outbound.py` and `settings/connection_tests.py`.
  - `frontend/src/pages/SettingsPage.vue` renders one component per tab from `components/settings/`.
  - `frontend/src/pages/ScanPage.vue` renders its cards from `components/scan/`, and camera/NFC scanning is in `composables/useScanInputDevices.js`.
- This file and [TEST_COVERAGE_MATRIX.md](TEST_COVERAGE_MATRIX.md) point at these issues.

## What is left

- `components/settings/SettingsIntegrationsTab.vue` (about 2,100 lines) and
  `pages/ScanPage.vue` (about 2,100 lines) are still large. Their parts share
  one draft (the integrations config) or one scan flow, so splitting them
  further needs that state moved into a store first.

## Earlier backlog

The old WarehouseCore list is retired. Much of it has shipped since (light
mode, the route planner, maps links, bulk label printing, case scanning, defect
timelines). Anything from it that is still wanted needs its own issue in this
repository before work starts.

## Cross-cutting acceptance criteria

- Every feature includes:
  - API contract tests
  - frontend tests for its store and page wiring
  - an audit trail where it fits the domain
  - offline queueing and a realtime event for each write (see `AGENTS.md`)
  - help article updates in both `en.js` and `sv.js`

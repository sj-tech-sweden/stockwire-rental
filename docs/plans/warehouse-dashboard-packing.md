# Warehouse Dashboard, Packing Mode & Resilient Sync

Tracking issue: #873.

**Status:** Phases 1–5 implemented. Backend suite and frontend unit tests pass, and the production build succeeds. Not yet checked in a browser or against Postgres (migrations `0112` and `0113` have only been checked for a single head, not run).

## Decisions (agreed)

1. "Packed" means both a device `job_out` scan (per unit) and `JobRequirement.quantity_picked` (per line).
2. The Warehouse Dashboard replaces the homepage (`/`). It keeps every legacy widget as a widget. Big screens use a separate chrome-free route (`/display`).
3. Displays authenticate with a scoped, revocable token. Pairing uses a QR code and a 6-digit code.
4. Scan dedupe is by `scan_id` only. Scans from several devices for one job are all accepted. An over-pack is accepted with a warning and the remaining quantities update immediately.

## Phase 1 — Backend data and dashboard API

- `backend/app/domain/warehouse/`:
  - `models.py`: `UserWarehousePreference`, `PackingSession`, `PackingScan`, `Display`.
  - `schemas.py`, `service.py` (dashboard aggregation and preferences), `router.py`.
- `GET /api/v1/warehouse/dashboard?today=&search=&status=` returns the six job-based widgets. Buffers come from the cases settings.
- `GET`/`PUT /api/v1/warehouse/preferences` store the layout (visibility, order, span) and saved filters per user. `PUT` emits `warehouse.updated`.
- Migration `0112`.

## Phase 2 — Frontend Warehouse Dashboard

- `HomePage.vue` is the dashboard. It has a filter bar with saved filters and a Customize dialog.
- 13 widgets:
  - Job-based: packing today, this week, case alerts, returns due, shortages, live activity.
  - Legacy, moved over with their existing `home.*` strings: system health, inventory counts, jobs overview, low availability, LED snapshot, crew availability, offline queue.
- Preference saves queue offline. The last dashboard response is cached for offline display.

## Phase 3 — Packing sessions and scan idempotency

- `POST /api/v1/warehouse/packing/jobs/{job_id}/session` returns the job's open session, creating one if needed. Several devices can join it.
- `GET /packing/sessions/{id}` returns a snapshot: lines (needed, packed, remaining, over), suggestions and reclaimable excess (from the cases engine), presence, and recent scans. It carries a `version`.
- `POST /packing/sessions/{id}/scans` takes a client `scan_id`:
  - A duplicate `scan_id` returns the stored result with `duplicate: true`.
  - Otherwise the scan goes through the existing `job_out` logic (`process_scan`).
  - A device already out for the job returns `already_packed` (not an error).
  - An over-pack is accepted with an `over_pack` warning.
  - Every scan returns the new snapshot.
- Idempotency: `packing_scans.scan_id` is unique in the database, which is the authority. Valkey holds a 30-second processing lock per `scan_id` so concurrent workers don't double-process.
- Presence: `POST .../presence` records a heartbeat in a Valkey hash with a 60-second TTL.
- `PackingModePage.vue` (`/packing/:jobId`) and `PackingBoard.vue` (a large-type board, reused on the display). It has a keyboard scan field, camera capture via `FieldScanDialog`, a live/reconnecting badge, pending-sync count, and a last-scanned highlight.
- `ScanPage.vue`: a link card to follow an open packing session, a switch-job picker, an unlink action, and a compact-scanner toggle. Job-out scans (typed, camera, or from the pick list) go through the packing endpoint while linked. The standalone flow is unchanged when no session is linked.

## Phase 4 — WebSocket resilience and offline scan queue

- `services/realtime/client.js`:
  - Ping every 20 seconds. Reconnects if no pong arrives within 45 seconds.
  - Exponential backoff with jitter, capped at 30 seconds.
  - Room subscriptions (`job:{id}`, `warehouse`, `display:{id}`) are re-sent after every reconnect.
  - `reconnectRealtime()` for wake-up.
- Server (`realtime/router.py`, `hub.py`):
  - Handles `ping`/`pong`, `subscribe`/`unsubscribe`, and an idle timeout of 60 seconds.
  - Room-scoped events (`rooms` on the event) reach only sockets subscribed to a matching room.
- Version gap handling: a packing event with a version newer than the local snapshot triggers a snapshot reload. On reconnect the page reloads the snapshot and flushes the queue.
- Offline scans are queued as ordered, guarded POSTs (`ordered: true`). The flush stops at the first failure so later scans cannot overtake an earlier one. Duplicates come back as non-blocking warnings.

## Phase 5 — Displays

- `GET /display` is a public route with no menus.
  - Unpaired: shows a 6-digit code and QR code. Polls for the claim.
  - General mode: the six job widgets, using `GET /api/v1/displays/me/dashboard`.
  - Packing mode: the `PackingBoard` for the assigned job, or "waiting" if no session is open.
  - Options: high contrast and large type.
- Pairing (`warehouse/displays.py`):
  - `POST /api/v1/displays/pairings` creates a code (10-minute TTL) in Valkey. Returns 503 if Valkey is down.
  - The display polls with its secret. A claim issues the token once.
  - `POST /api/v1/displays/claim` takes the code and a name. Claims are exclusive.
  - Tokens start with `dsp_` and are stored only as SHA-256 hashes.
- Management: `/displays` lists screens, links a screen by code (or from the QR URL `/displays?code=…`), and edits mode, job, options, and widget layout. Revoke is immediate. An open socket closes on its next message.
- Resilience: the display reconnects, reloads its state, and resends its heartbeat on `visibilitychange` and `pageshow`. It also resyncs every 60 seconds and heartbeats every 30 seconds.

## Presets and display data (follow-up)

- **Dashboard presets** (`dashboard_presets`, migration `0114`): named widget layouts shared by all displays. A preset lists the widgets it shows, in order, with spans. Unlisted widgets stay hidden. A display references a preset with `preset_id`; editing the preset updates every display that uses it (room event to each one). Presets can't be deleted while displays use them.
- New displays get the "Standard" preset on claim. A display with no preset falls back to its own stored layout, then to the default.
- **Display data** (`warehouse/display_data.py`): `GET /displays/me/dashboard` returns the job widgets plus server-computed inventory counts, jobs overview, low availability, crew and LED summaries, so every display widget works without a user session. The LED summary carries the online count only, as the in-app widget did.
- `offline_queue` is not offered on displays (it describes the local browser).
- `/displays` polls every 15 seconds, because heartbeats don't emit events.

## Review round (current state)

Fixed:
- Display tokens may only join `warehouse`, their own `display:<id>` and their current job room.
- Pairing is rate limited to 10 per minute per address.
- Packing open/close events are broadcast after the commit.
- Packing link on the scan page is cleared when its session has closed.
- Display job-room subscription only changes when the job does.
- Migration `0112`: duplicate unique constraint removed. Migration timestamps now match the models.
- Realtime client: no token means no socket and no retries. A 1008 rejection waits for a new token. Login, refresh, logout and cross-tab changes call `reconnectRealtime()`.
- Crew names on displays: off by default, a per-display "Show crew" setting. The server does not read crew data unless it is on.
- Help articles for packing, displays and presets (en and sv).

Verified:
- Migrations `0001`–`0114` apply cleanly to Postgres, and up/down works for `0112`–`0114`.
- The new tables match their models (`alembic`-style comparison, no differences).
- An end-to-end smoke test ran against a freshly migrated Postgres database: dashboard, session, scan, duplicate and already-packed paths, pairing, claim, display state and dashboard, heartbeat, presets, preferences, close.

Open (needs a decision or later work):
- `process_scan` adds a requirement line when a device not on the job is scanned out.
- Display and WebSocket tokens travel in the query string. Moving the socket token to the first message would remove that.
- Packing snapshots recompute suggestions and reclaimable excess on every scan.
- Preset and display-setting writes are not queued offline.
- The preset API still lives under `/api/v1/displays/presets`.

## Known limits and follow-ups

- Packing scans only handle owned devices (`job_out`). Rental-product quantities are not packed through this flow.
- `process_scan` can add a requirement line for a device the job didn't list. Those extra lines appear in the snapshot.
- Crash window: if the server stops after the device change but before the scan record is finalised, the record stays `pending`. A retry then reports "already processed" with the device correctly packed.
- Offline pending scans show as a count and in the queue, not as optimistic progress. The line totals update when the server confirms.
- Display pairing needs Valkey. Presence and scan locks degrade to no-ops when Valkey is down.
- The `/display` route is not yet verified on real TV browsers (sleep/wake, watchdog reload after long stalls).
- Migrations `0112` and `0113` are not yet run against Postgres.
- `cases/engine.py` reclaimable excess now excludes the overlapping job's own demand (it was double-counted). The existing test fixture was adjusted accordingly; the change is documented in the test.

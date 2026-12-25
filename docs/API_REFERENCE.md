# API Overview

> Last reviewed: 2026-12-22

## Auto-Generated Documentation

Stockwire Rental uses FastAPI which auto-generates interactive API documentation:

- **Swagger UI**: http://localhost:9000/docs
- **OpenAPI JSON**: http://localhost:9000/openapi.json

These docs are always up-to-date and include request/response schemas, authentication requirements, and try-it-out functionality.

---

## Base URL

```
http://localhost:9000/api/v1
```

---

## What is stable

From version 1.0.0, we keep these parts working for all 1.x versions. A change that breaks them
needs a new major version, such as 2.0.0.

| Stable | Paths under `/api/v1`, with all their methods |
|--------|-----------------------------------------------|
| Signing in and API keys | `/auth/login`, `/auth/refresh`, `/auth/me`, the `X-API-Key` header |
| Products and devices | `/inventory/products`, `/inventory/products/{product_id}`, `/inventory/devices`, `/inventory/devices/{device_id}` |
| Jobs | `/jobs`, `/jobs/{job_id}` |
| What a job needs | `/jobs/requirements`, `/jobs/requirements/{requirement_id}`, `/jobs/{job_id}/requirements` |
| Companies, persons, venues and projects | `/companies`, `/companies/{company_id}`, `/persons`, `/persons/{person_id}`, `/venues`, `/venues/{venue_id}`, `/projects`, `/projects/{project_id}` |
| Public catalog, for your website | `/public/products`, `/public/products/{product_id}` |
| Calendar feeds | `/calendar/{token}/feed.ics` |
| Renting between installs | `/partner/*`, `/jobs/subrentals/*` |
| Health checks | `/health/live`, `/health/ready` |

Stable means that we don't remove or rename these paths, their fields or their parameters, and don't
make an optional field required. We may add paths, optional fields and new values, such as a new job
status, in any version. So ignore fields and values that you don't know. Not every path has every
method: `/docs` shows which ones exist.

**Everything else is experimental**, also when it appears in `/docs`. It serves the app itself and can
change in any version. This includes the `/bootstrap` paths, scanning, packing, stocktakes, reports,
settings, live updates (`/realtime`), the assistant and the MCP server. Tell us in an
[issue](https://github.com/sj-tech-sweden/stockwire-rental/issues/new/choose) if you need one of them
to be stable.

Until 1.0.0 is released, everything can change. A test, `backend/tests/test_stable_api.py`, fails when
something in the table breaks.

---

## Authentication

Almost all endpoints need a user or an API key. The exceptions include `/health/*`, `/auth/login` and
`/public/products`, which only shows products marked **Publish to public catalog**, with their rental
prices.

**For a script or another system**, create an API key under **Settings > Auth** and send it with each request:

```
X-API-Key: <key>
```

A key has the same access as an administrator, so treat it like a password.

**As a user**, sign in and send the token:

```
Authorization: Bearer <token>
```

1. `POST /auth/login` returns an `access_token` that works for 15 minutes. It also sets a
   `refresh_token` cookie that works for 7 days.
2. `POST /auth/refresh` returns a new access token. It reads the cookie, or an `X-Refresh-Token`
   header.
3. Single sign-on returns tokens after the sign-in at the identity provider.

---

## API Structure

The API is organized by domain modules:

| Prefix | Domain |
|--------|--------|
| `/auth` | Authentication, users, API keys, SSO |
| `/inventory` | Products, devices, zones, categories, scanning, maintenance, defects |
| `/sites`, `/transfers` | Warehouses and transfers between them |
| `/stocktakes` | Stocktakes |
| `/warehouse`, `/displays` | Dashboard, packing and wall displays |
| `/jobs`, `/returns`, `/cases` | Jobs, requirements, return check-in, case suggestions |
| `/quotes`, `/finance` | Quotes and financial transactions |
| `/companies`, `/persons`, `/venues`, `/projects` | Companies, contacts, venues and projects |
| `/purchasing`, `/vendor-products`, `/vendor-catalog` | Purchase orders, receiving and vendor catalogs |
| `/crew` | Crew roles, members, skills, certifications |
| `/route-planner` | Vehicles, routes, stops |
| `/storage` | File uploads and downloads |
| `/custom-fields` | Custom field definitions and values |
| `/reports` | Report templates and warehouse reports |
| `/notifications` | Push subscriptions, templates, dispatch |
| `/calendar` | ICS feed subscriptions |
| `/partner`, `/partner-links` | Renting between Stockwire Rental installs |
| `/integrations` | Twenty CRM sync and the sync log |
| `/warehouse-leds` | LED controllers, bin mappings |
| `/settings` | App settings, integrations |
| `/backups` | Backup and restore, for signed-in administrators and not for API keys |
| `/history`, `/audit` | Edit history and activity log |
| `/realtime` | WebSocket connection |
| `/metrics` | Frontend telemetry |
| `/assistant` | AI chat (SSE streaming) |
| `/public` | Public product catalog |

---

## Common Patterns

### Pagination

Most list endpoints support `skip` and `limit`:

```
GET /api/v1/inventory/products?skip=0&limit=50
```

The answer holds one page of `items`, the `total` number, and `has_more`.

### Filtering

Many endpoints support query parameter filtering:

```
GET /api/v1/inventory/products?category_id=4&search=speaker
GET /api/v1/jobs?search=festival&project_id=3
```

Prefer `category_id` to `category`: the name filter follows the category, so after a rename in the app it
needs the new name.

### Error Responses

```json
{
  "detail": "Error message"
}
```

### Auto-save and edit history

Editing views send optional context on update requests so the change is recorded
alongside the normal save:

```
X-Auto-Save-Meta: {"clientEditId":"<uuid>","coalesceKey":"job:12:notes","summary":"Changed notes","fields":["notes"]}
```

`clientEditId` makes retries idempotent; `coalesceKey` merges rapid edits to the
same field into one history entry. The history endpoints are:

```
GET  /api/v1/history/state?entity_type=job&entity_id=12
GET  /api/v1/history/entries?entity_type=job&entity_id=12&limit=50
POST /api/v1/history/entries
POST /api/v1/history/entries/{id}/undo
POST /api/v1/history/entries/{id}/redo
POST /api/v1/history/flush-pending
```

Undo/redo include `expected_revision` (from `/history/state`); a stale value
returns `409` with the conflicting fields. External/irreversible side effects
are listed in the entry's `side_effects` and are never replayed by undo.
`flush-pending` is a keepalive endpoint used when a page unloads.

---

## Development Tips

- Use Swagger UI (`/docs`) to explore and test endpoints interactively
- The OpenAPI spec can be imported into Postman or other API tools
- Authentication can be tested directly in Swagger UI using the "Authorize" button

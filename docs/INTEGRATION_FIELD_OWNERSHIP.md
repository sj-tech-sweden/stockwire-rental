# Integration field ownership

> Last reviewed: 2026-12-22

Which system is the source of truth for which field, in each integration, and what
happens when both sides changed. This describes what the code does today; where it does
something surprising, it says so under **Known gaps**.

## How a sync works

| Piece | What it does | Where |
|-------|--------------|-------|
| `external_links` | One row per (record, system, instance): the record's id in the other system (a job's, company's, person's, project's or product's), the hash of what was last sent and when. A deleted record's links are deleted with it. | `integrations/links.py`, `ExternalLink` |
| Outbox | A row per (system, record), written in the same transaction as a change. Request handlers never push: the `twenty-outbox` job (every minute while Twenty is active, whatever the sync interval) and the other connectors' jobs send only queued records. A daily sweep reads `updated_at` for changes made outside the ORM. | `integrations/outbox.py`, `auto_sync._outbox_stage` |
| Payload hash | A record is not sent again when the fields the connector maps are unchanged since the last successful push. Only mapped fields count, so editing any other field never causes a push. | `links.payload_hash` |
| `external_origin` | `stockwire` or `twenty` on companies, persons and jobs: which side created the record. | model columns |
| `integration_sync_log` | One row per sync attempt, for every system. | `integrations/sync_log.py` |

Three words are used below:

- **Stockwire owns**: the integration writes the field to the other system and never reads it back.
- **External owns**: the integration overwrites the field here on every sync; a local edit is lost at the next sync.
- **Local after import**: the field is filled when the record is created and left alone afterwards.

## Twenty CRM

Direction: outbound through the outbox, inbound by a periodic pull and by webhooks.
Triggered by the scheduler (`twenty-sync`, every *sync interval*) and by Twenty webhooks.

### Companies

| Field | Sent to Twenty | Read from Twenty | Rule |
|-------|----------------|------------------|------|
| `name` | yes | yes | Shared: merged, see below. |
| `address`, `city`, `postal_code`, `country` | yes | yes (only when non-empty) | Shared: merged. A cleared field in Twenty does not clear it here. |
| `notes` | yes (`stockwireNotes`) | yes (`stockwireNotes`, or `notes`) | Shared: merged. |
| `email`, `phone`, flags (`is_customer`, ...), freight, language, ... | no | no | Stockwire owns; Twenty never sees them. |
| `external_origin` | set on create | set on create | Which side created the record. Not synced as data. The record's Twenty id is its `external_links` row. |

### Persons

| Field | Sent | Read | Rule |
|-------|------|------|------|
| `first_name`, `last_name` | yes | yes (when non-empty) | Shared: merged. |
| `email`, `phone` | yes (phone is sanitised) | yes (when non-empty) | Shared: merged. |
| `company_id` | yes, as the company's Twenty id | yes, resolved from the Twenty company id (only if that company is linked) | Shared: merged. |

### Jobs (Twenty opportunities)

| Field | Sent | Read | Rule |
|-------|------|------|------|
| `job_code`, `company_name` | `name` = `"<job_code> - <company_name>"`, and `stockwireJobCode` | the customer part of `name` (after `"<job_code> - "`); `job_code` only when the job has none | Stockwire owns the code. A free-form opportunity name is taken as the company name. |
| `status` | `stage` (mapped) | `stage` (mapped back) | Shared: merged. A change to `completed` or `cancelled` from Twenty puts unreturned gear on the follow-up list instead of silently closing the job. |
| `sales_price` | `amount` (when set) | `amount` (when non-zero) | Shared: merged. |
| `start_date` | `stockwireStartDate` | `stockwireStartDate` | Shared: merged. |
| `end_date` | `closeDate` and `stockwireEndDate` | `closeDate` | Shared: merged. |
| `description` | no | yes | Twenty owns. |
| the job's company | `companyId`, when the company is linked | no | Stockwire owns. |
| quote PDF | posted as a note on the opportunity | no | Stockwire owns (separate quote sync, tracked by `quote_synced_at`). |

Rules that apply to all three:

- **Twenty-originated records are not pushed back.** A company, person or job with
  `external_origin = "twenty"` is skipped by the outbound push, with one exception: right
  after a company or person is created from Twenty, its `stockwire*` fields (id, url) are
  written back once.
- **Jobs are never created from Twenty.** An opportunity only updates a job that was
  pushed from Stockwire (it has a Twenty link).
- **Deleted in Twenty:** the next push finds the record missing, clears the local link and
  creates it again. A deletion in Stockwire is not sent to Twenty.

### How shared fields are merged

Each shared field (an address counts as one) is compared with the value both sides last agreed
on, kept in `external_links.last_snapshot`:

| Changed since the last sync | Result |
|-----------------------------|--------|
| only in Twenty | Twenty's value is taken. |
| only in Stockwire | Ours stays, and the next push sends it. A pull never overwrites an edit that has not been pushed yet. |
| in both, to the same value | Nothing to do. |
| in both, to different values | The side that created the record wins (`external_origin`). Logged in the sync log as "Changed on both sides ...". |

A push sends only the fields that changed here since the last sync, so a field someone edited
in Twenty is not overwritten by an unrelated change of ours. A job's status is compared as its
Twenty stage (several statuses share one), a phone number in the form Twenty accepts.
A record linked before the merge base existed takes Twenty's non-empty values once, as before,
and keeps a base from then on. Twenty's job description is never sent, so it is always taken.

## ProductionPlanner

Direction: outbound only, for projects that have *ProductionPlanner sync* switched on.
Queued by the outbox; a customer or venue rename queues the projects that show it.
Nothing is read back.

| Field | Rule |
|-------|------|
| `name`, `start_date`, `end_date` | Stockwire owns; updated on every push. |
| description (project description, dates, customer name, venue name, in one text) | Stockwire owns; rebuilt and sent on every push. A description edited in ProductionPlanner is overwritten. |
| venue (name and address line) | Local after import: added once when the project is first created. |
| tasks (one per rental line of the project's jobs) | Local after import: added once when the project is first created. Later changes to a job's lines are **not** sent. |
| ProductionPlanner project id | Stored in `external_links` and `projects.productionplanner_project_id`. |

A create that fails part way is finished by the next push (`productionplanner_create_progress`),
and nothing is added twice. Only one push of a project runs at a time.

## Eventory

### Products (inbound: Eventory to rental products)

Triggered by the instance's *Sync interval* on the scheduler (`eventory-sync`) and by
*Sync now*. One instance maps to one supplier company.

| Field | Rule |
|-------|------|
| `name`, `category`, `supplier_name` | External owns. Overwritten on every sync. |
| `rental_price` (Eventory's daily rate) | External owns. |
| `eventory_available_qty`, `eventory_packlists_json` | External owns. |
| `daily_rate` (what the customer pays) | Local after import. With a *price margin* above 0 it is set to the Eventory rate plus the margin on every sync (local edits are overwritten); with no margin it is set once and then left alone. |
| everything else on the product (barcode, photos, weight, custom fields, ...) | Stockwire owns. |

A rental whose detail request failed keeps its last price, availability and packlists
until the next sync. A new rental is matched by `external_reference` (`<instance>:<rental id>`),
then by SKU; a product that already has the SKU is adopted, not duplicated.

### Bookings (outbound: a job to an Eventory job)

Started from the job (and by the auto scan). Stockwire owns the booking: `name` is the job
code, plus the dates and the pack list's rentals. The booking id is stored per instance in
`external_links`. Nothing is read back except through the
product sync above.

## Stockwire partners

### Catalog (inbound: partner products to rental products)

Triggered by the partner's *Automatic sync* interval (`partner-catalog`) and by *Sync rental catalog*.

| Field | Rule |
|-------|------|
| `name`, `category`, `brand`, `manufacturer`, `barcode`, `supplier_name` | External owns (a field the partner omits is kept). |
| `rental_price` (partner's daily rate) | External owns. |
| `daily_rate` | Local after import. Set once from the partner's rate; a locally edited resale price is kept. |
| products already mapped to a local product | Skipped: they are served by the shortage flow. Partner products with no stock are skipped. |

### Subrentals (outbound and inbound)

The request, its items and its status are owned by the side that sent it
(`partner_subrental_requests`, idempotent on `request_key`). The partner's job for an
accepted outbound request is linked on the job in `external_links`. A request that arrives
from a partner creates a job here (`external_source = "stockwire_subrental"`); that job is
then ordinary local data.

## Vendor catalog

`vendor_products` is a copy of the vendor's catalog and **external owns every field**: a sync
overwrites name, SKU, barcode, brand, category, description, dimensions, image, cost,
currency, stock, availability, delivery data and the rest. Warehouse products are never
changed by a catalog sync. Linking a warehouse product to a catalog item copies the item's
barcode onto the product only when the product has none, and sets the supplier company.

## Exchange rates

`fx_rates` (an app setting) is owned by the provider for the currencies it returns. A
manually entered currency the provider does not return is kept, as long as the base currency
did not change.

## Known gaps

These are how the code behaves today; none of them is a decision. They are listed so a change
can be made on purpose.

1. **A field emptied on one side is never emptied on the other.** Empty values are not sent and
   not taken, so clearing a field here leaves Twenty's old value in Twenty (and it is not
   written back here).
2. **A push that Twenty only partly accepts** (it lacks a custom `stockwire*` field and the
   update is retried without them) still counts those fields as sent.
3. **Job lines are not kept in sync after a ProductionPlanner project is created.**
4. **A deletion is not propagated** in either direction, for any system.
5. **An Eventory sync overwrites a locally edited product name or category**; only
   `daily_rate` is protected, and only without a margin.

## When you change a mapping

- Adding a field to a connector's `payload()` makes every record's hash change, so the next
  run sends all of them once. That is intended.
- A field that is not in `payload()` is not synced, and editing it does not queue a push.
- Update this document and, if the behaviour is visible to users, the Help center article of
  the integration (both `en.js` and `sv.js`).

## Where the ids live

Every external id is an `external_links` row; no table has an id column of its own any more.
`external_source` and `external_reference` are still readable on jobs, companies, persons and
products (and in the API), computed from the links: the Twenty link (or a job's partner subrental
link) for jobs, companies and persons; the Eventory, partner or HireHop link for a product, where
an Eventory or partner product's reference reads as `instance:id` (the link's `instance_id` and
`external_id`). They are read-only: a product's links are made by the Eventory sync, the partner
catalog sync and the HireHop import.

## The sync log

Every integration writes to `integration_sync_log` (`integrations/sync_log.py`): Twenty,
ProductionPlanner, Eventory and the partner instances one row per record or run, the vendor
catalog and FX rates one row per run (`record_run`, in its own session). Administrators read all
of it in Settings > Sync log (`GET /integrations/sync-log` and `/integrations/sync-log/systems`).

## Connectors and importers

A **connector** (`integrations/connectors/`) exchanges edits of one record both ways. It
implements `OutboundConnector` (`model`, `payload` = map_out, `push`) and, when it reads the other
system, `InboundConnector` (`pull_changes`, `apply` = map_in plus the upsert and merge). The shared
stages in `auto_sync` (`_outbox_stage`, `_outbound_stage`, `_inbound_stage`) do the paging, hashing,
links, logging and per-record failure handling. Twenty implements both sides; ProductionPlanner and
the Eventory booking connector are outbound only. Twenty's REST read cannot filter by change time,
so its pull reads every record each run (the outbound side is incremental).

An **importer** reads a catalog and upserts products; it does not exchange edits of a record, and it
keeps its own run loop, claim and log rows: the Eventory product sync, the partner catalog sync and
the vendor catalog sync.

# AGENTS.md — How to work in this repository

Guidance for AI assistants (and humans) contributing to Stockwire Rental. Follow
these conventions so contributions stay consistent and reviewable.

## Repository at a glance

- **Stack:** Vue 3 + Quasar frontend (`frontend/`), FastAPI backend (`backend/`).
- **i18n:** Vue I18n with English (`en`) and Swedish (`sv`). Locale files live in
  `frontend/src/i18n/locales/{en,sv}.js` plus `frontend/src/i18n/prefillContent.js`.
- **Tooling:** Renovate for dependency updates, ruff for Python lint, GitHub
  code-quality bot on PRs.

## Commit messages

Use **Conventional Commits**. This matches the existing history
(`feat(...)`, `fix(...)`) and lets tooling and release notes parse changes.

```
<type>(<scope>): <subject>
```

- **type** (one of): `feat`, `fix`, `docs`, `style`, `refactor`, `perf`,
  `test`, `build`, `ci`, `chore`.
- **scope**: short module/area, e.g. `reports`, `i18n`, `auth`, `inventory`,
  `jobs`, `settings`. Omit only when the change truly spans everything.
- **subject**: lowercase, imperative ("add", "fix", "remove"), no trailing
  period, no issue number (use the PR body).
- Append `!` after the scope for breaking changes, e.g. `refactor(api)!: ...`. This raises the first
  number of the version. Never do it without a yes from a maintainer; see
  [Changing the API](#changing-the-api).

Good:
```
feat(reports): add letterhead preview to report designer
fix(i18n): reuse existing noLetterhead key instead of duplicating it
chore(deps): bump ruff to v0.16.9
```

Bad:
```
fixed stuff
Update
feat(Better report generation)   # missing colon + lowercase subject convention
```

Do **not** commit unless the user explicitly asks. When asked, write the commit
message in this format and keep the diff focused on the requested change.

## Branch naming

Name branches with the same `type/` prefix as the commit type, kebab-cased:

```
feat/report-generation-from-dialogs
fix/letterhead-duplicate-key
chore/llm-coding-guidance
```

Existing loose branch names (`Better-products`, `Fix-frontend`) predate this
convention; prefer the `type/...` form for new work.

## Changing the API

Other systems, such as websites, scripts and other Stockwire Rental installs, use a part of the API.
The table under **"What is stable"** in `docs/API_REFERENCE.md` is a promise to them: from 1.0.0 it
only breaks with a new major version. **Read it before you change a route, a schema or a status code
in the backend.**

A change to the stable part is **breaking** when a request that worked before fails or means something
else, or an answer lacks something it had. For example:

- a path, method, field or parameter is removed, renamed or moved
- a field or parameter becomes required, or accepts less than before
- a field in the answer gets another type, or can be empty when it couldn't before
- the same request gives another result: other defaults, sorting, units or status codes
- a role or an API key loses access

Adding a path, an optional field or a new value is not breaking.

What to do:

1. **Look for a way that doesn't break.** Add the new field or path, and keep the old one working.
2. **If it must break, stop and tell the maintainer** before you write the code: what breaks, for
   whom, and what the alternative is. Go on only after a clear yes.
3. **Then say so everywhere:** `!` in the commit and pull request title, a `BREAKING CHANGE:` footer
   that says what to do instead, the same text under "Release Notes" in the pull request, and the new
   behaviour in `docs/API_REFERENCE.md`.

`backend/tests/test_stable_api.py` fails when a path, field, type or parameter breaks. It can't see
a change of meaning, so think about that yourself. When you only added something, record it with
`UPDATE_STABLE_API=1 pytest tests/test_stable_api.py`. After a yes to a breaking change, use
`UPDATE_STABLE_API=breaking`. Never use that, edit `stable_api.json` by hand or change the table to
get a test to pass.

Settings, environment variables, the compose file and the database are not in the table, but people
who upgrade depend on them. Describe what they must do in `docs/UPGRADING.md`.

## Design system

**Design lives in the shared repository [sj-tech-sweden/ui](https://github.com/sj-tech-sweden/ui)**, which
Stockwire Rental, Stagewire and HyperDeck Tools all use as the npm package `@sj-tech-sweden/ui`.

- **Change design there, not here.** Colours, fonts, spacing, corners, shadows, icons, logos and shared
  component styles are updated in the `ui` repository. This app then takes the new version. Never
  copy or override a shared value in this repository.
- **Move as many design components as possible to `ui`.** Before you build or restyle a component, check
  whether `ui` has it. If it could be useful in another app, add it to `ui` and use it from there. When
  you work on a design component that still lives here, move it if you can.
- **Keep here only what belongs to this app:** screens, business logic, API calls and translations.
  A shared component gets its text and data from the app.

Use these instead of Quasar's own parts:

- **A dialog:** `EcDialog` from the package, with the buttons in the `actions` slot.
- **A panel at the side of the screen**, such as a history: `EcSidePanel` from the package. It works like `EcDialog`.
- **A question before something is done:** `confirm($q, t, { title, message, okLabel, danger })` from
  `frontend/src/utils/confirm.js`.
- **A question that is answered with a text, a number, a password or a choice:** `ask($q, t, { title, label, okLabel, type })`
  from `frontend/src/utils/ask.js`.
- **A number, a date, a time of day or a colour:** `CalcInput`, `DateField`, `TimeField` and `ColorField` in
  `frontend/src/components/`, which give the shared fields the texts of this app.
- **Two dates that belong together:** `DateRange`, also there, with `v-model:from` and `v-model:to`. The end can't be before
  the start.
- **A number with a name:** `EcMetricCard` from the package. `tone` gives the number a colour with a meaning.
- **A list to search in, or a file:** `SearchSelect` (give it every option, it does the searching) and `FileField`,
  also in `frontend/src/components/`.
- **A password, an API key or another secret, or a text to copy:** `PasswordField` and `CopyField`, also there.
- **A list in a table:** `DataTable` in `frontend/src/components/`, with a `name` that no other table has. Users choose its
  columns and their widths. `frontend/src/utils/table-columns.js` holds the widths to start with. On a phone
  each row becomes a card, made from the same cells, so write no `item` slot for that. `cardTitle: true` on a column makes
  it the title of the card, instead of the first column, and `card: false` leaves the column out of the card. The `card-end`
  slot puts more at the bottom of a card, and `:cards="1025"` gives cards on a tablet too. A small table in a form or a dialog
  can be a `q-table`, but not when it needs cards on a phone.
- **Filters above a list:** put them in `EcFilters` from the package. On a phone they are behind a button. Keep the search
  field outside it.
- **A message in the page, an empty list or a status:** `EcBanner`, `EcEmptyState` and `EcStatusChip` from the package.
  Colours have a meaning there: `tone` is `success`, `warning`, `danger`, `info` or `neutral`.

`frontend/quasar.config.js` loads the package. `frontend/src/css/app.css` holds the styles that have not
been moved yet and those that belong to this app.

## 3D models

The built-in 3D models of equipment live in [sj-tech-sweden/3d-models](https://github.com/sj-tech-sweden/3d-models),
which Stockwire Rental and Stagewire both use as the npm package `@sj-tech-sweden/3d-models`. Add and change models
there, not here. The package also holds their names in English and Swedish, so a new version of it is all this app needs:
Renovate opens the pull request.

## Internationalization (i18n)

**Reuse existing terms before creating new ones.** Full rules live in
`.opencode/skills/i18n-reuse/SKILL.md` (auto-triggers when you touch locale
files) and `docs/I18N_GUIDE.md`. The non-negotiables:

1. Before adding a key, grep `frontend/src/i18n/locales/{en,sv}.js` and
   `prefillContent.js` for a semantically equivalent existing key. Reuse it.
2. Never add a key that already exists in the same object literal — duplicate
   keys silently overwrite each other and trip the code-quality bot (this is how
   `noLetterhead` was overwritten).
3. Keep `en.js` and `sv.js` structurally identical: any new key goes in both,
   at the same path, with a real translation (never leave `sv` as English).
4. Use camelCase, descriptive, domain-grouped keys (`reports.letterheadPdfOnly`),
   not abbreviations.

### In-app help documentation

The app ships a localized **Help center** (`frontend/src/pages/HelpPage.vue`,
reached from the nav entry `app.nav.help`). Its articles live in the i18n locale
files under the `help` namespace (`help.title`, `help.intro`, `help.back`,
`help.comingSoon`, `help.groups`, `help.articles`). Because this is user-facing
help, it must be kept in sync with the UI:

- Every article uses the **same terminology as the app**: reuse the exact
  `app.nav.*` labels (e.g. `Inventory`, `Vendor catalog`, `Jobs`, `Receive`,
  `Scan`, `Defects`, `Maintenance`) rather than inventing synonyms, and keep the
  EN and SV wording consistent with the existing `en.js`/`sv.js` strings.
- When you add, rename, or meaningfully change a feature, update the relevant
  help article (or add one) in **both** `en.js` and `sv.js`. The two files must
  stay structurally identical — same `help.*` keys and same `help.articles` ids —
  or the i18n parity check and the help index break.
- Stubbed articles (empty `sections`) are intentional placeholders for areas not
  yet documented; fill them in as part of the work that completes that feature.
- Articles can be nested under a parent via the `parent` field (the parent
  article id). The Help center renders children indented beneath their parent
  (e.g. the Settings sub-articles sit under the Settings overview, and the
  integration setup guides sit under the Integrations article). Keep `parent`
  references pointing to an existing article in the **same group**, in both
  `en.js` and `sv.js`, or the nesting breaks.
- Do not hardcode help prose outside the `help` namespace; route it through i18n
  like any other user-facing string.

## General

- Match existing code style and frameworks; don't introduce new libraries
  without checking the codebase already uses them.
- Don't hardcode user-facing strings — route them through i18n.
- Run the linters (`ruff check .` in `backend/`, `npm run lint` in `frontend/`) and the tests before considering a change done.
- After changing a model, run `alembic revision --autogenerate -m "..."` on a migrated PostgreSQL
  database and read what it made. CI fails when the models and the migrations differ.
- The tests run on SQLite, which doesn't check that a row points to something that exists. CI runs them on
  PostgreSQL too. To do the same, set `TEST_DATABASE_URL` to an empty PostgreSQL database.

## Scanning (QR / NFC / OCR)

- When a feature needs to **capture a code** (product barcode, device serial,
  asset tag, etc.), reuse the unified scanner component
  `frontend/src/components/FieldScanDialog.vue` rather than a plain text input.
  It supports QR/barcode OCR and NFC and emits `captured` with the decoded
  value (`v-model` for open state, `field-label` for the heading).
- Receiving goods is **purchase-order-centric**: start from a PO (the
  `Receive` button on a PO in `PurchaseOrdersPage` navigates to
  `/receive?po=<id>`), then pick which PO rows/quantities to receive. Barcode
  scan lookup (`GET /purchasing/receiving/lookup`) remains as an alternative
  entry point, but the PO flow is the primary path.
- A product's `barcode` is sourced from the **vendor catalog item** (Thomann
  `gtin13/14/8`/`ean`), not entered by hand; it auto-fills onto the linked
  warehouse product. Receiving lookup matches `Product.barcode` OR
  `Product.sku`.

## Offline mode and realtime sync

The web app is a PWA used on phones and in venues with unreliable
connectivity, and several people can have the same screen open at once. Any new
frontend feature must keep working offline **and** stay in sync with other open
clients when a change lands on the server.

- **Offline-first mutations.** When the app is offline, writes must be queued,
  never dropped. In a store action, branch on `isOnline()` (from
  `frontend/src/services/offline/orbitSync.js`): when offline, call
  `queueMutation({ method, url, data, params, conflictPolicy })`, update the
  local Pinia state optimistically, persist the store's collections with its
  own `persistFetchAllSnapshot()` helper, and return. `persistFetchAllSnapshot`
  is **not** a shared export — each store defines one that calls the shared
  `cacheSnapshot(key, state)` / `readSnapshot(key)` from `orbitSync.js` (see
  `frontend/src/stores/inventory.js`, which snapshots its collections under
  `'inventory.fetchAll'` and restores them when a live fetch fails). The queue
  is replayed automatically when connectivity returns (see
  `frontend/src/boot/orbit-sync.js`, which calls `flushQueuedMutations` over
  `orbitSync.js`). Model new actions on the existing offline branches in
  `frontend/src/stores/inventory.js` (e.g. `createProduct`, `deleteProduct`).
  - Every queued change is sent, in order. Never drop one in favour of a later one
    to the same URL: an autosave holds only the fields that were edited, and each
    scan is its own request. `conflictPolicy` (`lww`, `guarded` or `merge`) is only a
    label in the offline queue.
  - When you queue something that creates a row, pass the optimistic row's id
    (`-Date.now()`) as `clientTempId`, or `clientTempIds` for several. Later requests
    that use it, in the URL or the data, then get the real id.
  - Every queued change is sent with its id in `X-Change-Id`, and the server saves a change with the
    same id only once (`backend/app/domain/offline/saved_changes.py`). A request that is queued after
    it got no answer must keep its id: send it with `changeHeaders(id)` and pass the same `id` to
    `queueMutation` (see `processScan` in `inventory.js`).
  - Never surface an offline save as a hard error — reflect the queued or
    optimistic state in the UI instead.
- **Emit a realtime event on every server-side change.** The backend broadcasts
  a realtime event for each create/update/delete so other online browsers update
  immediately without a manual refresh. Call
  `emit_realtime_event(topic, payload)` (from
  `backend/app/domain/realtime/events.py`) at the end of each mutation endpoint.
  Use a stable, namespaced topic — `inventory.updated`, `jobs.updated`,
  `companies.updated`, `venues.updated`, … — and include the affected
  `entity`, `action`, and `id` in the payload.
  - Events are pushed over a WebSocket (`/api/v1/realtime/ws`, see
    `frontend/src/services/realtime/client.js`) and reconnect automatically.
  - The frontend subscribes in `frontend/src/boot/realtime-sync.js`
    (`startRealtime` + `subscribeRealtime`) and, per topic, debounce-refreshes
    the relevant store's `fetchAll()`. **Add a branch there for any new topic**
    so those changes propagate live; do not add polling that an event already
    covers.
- **Wire both sides for any new entity/action.** A feature is only correct if it
  (a) queues its writes when offline and (b) emits a realtime event when it
  writes on the server. Skipping either leaves some clients stale or unable to
  act without connectivity.

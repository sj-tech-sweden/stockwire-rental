# Upgrading the compose Postgres major version

Renovate bumps the `postgres` image tag, but the named volume is still
`stockwire-rental-postgres18-data`. That is intentional: the volume holds the
cluster directories (`<major>/docker`) and renaming/removing it would orphan
the data.

PostgreSQL major versions are not file-compatible. Starting a new major against
the old cluster's volume makes the image initialise a brand-new, **empty**
cluster at `<new major>/docker`. Nothing is deleted, but the app looks empty
until the old data is migrated. Run the migration before starting the stack on
an existing deployment. Fresh installs need no migration.

## What the script does

`infra/compose/upgrade-postgres.sh` runs a one-shot `pg_upgrade` container
(`tianon/postgres-upgrade:<from>-to-<to>`, pinned by digest for 18 → 19) against
the **same** volume:

1. Stops the stack with `docker compose down` (named volumes are kept).
2. Detects the volume state using `global/pg_control`, not `PG_VERSION` (which
   survives an upgrade). It only upgrades when there is a real, unconsumed old
   cluster; a fresh or already-migrated volume is left alone.
3. Runs `pg_upgrade --link` from `<from>/docker` to `<to>/docker`. Both are on
   the same volume/filesystem, so table files are hard-linked instead of
   copied — the upgrade is fast and the old cluster's files are kept.
4. Copies the old `pg_hba.conf` into the new cluster. `pg_upgrade` does not
   carry it over, and the upgrade image's initdb-generated file has no host
   auth rule, so the backend would otherwise be denied with `no pg_hba.conf
   entry for host`.
5. Starts the stack again on the new major version.

The new cluster is initialised with `--username=$POSTGRES_USER` so its install
user matches the old cluster's (the app logs in as `stockwire_rental` by
default). Data checksums match too: clusters created by PG18 and later all
enable checksums by default, so no `--no-data-checksums` workaround is needed.

## Run it

Defaults to 18 → 19. From the repository root:

```bash
# Production compose file (default)
infra/compose/upgrade-postgres.sh

# Development compose file
COMPOSE_FILE=infra/compose/docker-compose.dev.yml infra/compose/upgrade-postgres.sh
```

For a future major bump, set `POSTGRES_UPGRADE_FROM` / `POSTGRES_UPGRADE_TO`:

```bash
POSTGRES_UPGRADE_FROM=19 POSTGRES_UPGRADE_TO=20 \
  infra/compose/upgrade-postgres.sh
```

The script sets `POSTGRES_UPGRADE_IMAGE` and `POSTGRES_IMAGE` for Compose. Both
can be overridden explicitly, e.g. to pin the upgrade image by digest:

```bash
POSTGRES_UPGRADE_IMAGE=tianon/postgres-upgrade@sha256:<digest> \
  POSTGRES_UPGRADE_FROM=19 POSTGRES_UPGRADE_TO=20 \
  infra/compose/upgrade-postgres.sh
```

The script is safe to re-run: it detects an already-migrated volume and skips
`pg_upgrade`. Take a backup before the first run, though. It stops the whole
stack, so schedule a short maintenance window. The old cluster directory is
**not** removed by the upgrade — after `--link` the two clusters share
hard-linked files and the old cluster must never be started again. Once you
have verified the new cluster, delete it with the `delete_old_cluster.sh`
script that `pg_upgrade` leaves in the volume root.

## For maintainers: the backup tools

The backend image holds `pg_dump` and `pg_restore` for the built-in backups, copied from
`postgres:19-trixie` in `backend/Dockerfile`. They must be at least as new as the server, so raise that
tag together with the one in the compose files. The CI job for PostgreSQL uses the same version.

## Verify

```bash
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec postgres \
  psql -U "${POSTGRES_USER:-stockwire_rental}" -d "${POSTGRES_DB:-stockwire_rental}" \
  -c 'select version();'
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec postgres \
  psql -U "${POSTGRES_USER:-stockwire_rental}" -d "${POSTGRES_DB:-stockwire_rental}" \
  -c '\dt'
```

`pg_upgrade` does not transfer planner statistics. On a large database, refresh
them once after the upgrade:

```bash
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec postgres \
  vacuumdb -U "${POSTGRES_USER:-stockwire_rental}" -d "${POSTGRES_DB:-stockwire_rental}" --analyze-in-stages
```

You may see `database "..." has no actual collation version, but a version
was recorded`. The one-shot upgrade image is Debian/glibc-based while the
runtime images are Alpine/musl, so the recorded collation version does not
match what musl reports. It is expected and harmless: the index files were
hard-linked from the old musl cluster, so their ordering still matches the
server.

## Why the volume is still called `...postgres18-data`

The volume name is just a label; changing it in Compose creates a **new empty
volume** and loses access to the existing data. Keep it as-is across major
upgrades. Each major gets its own `<major>/docker` directory inside it.

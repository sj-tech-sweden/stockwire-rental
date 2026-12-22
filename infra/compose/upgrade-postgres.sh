#!/usr/bin/env bash
# Migrate the compose Postgres cluster to a new major version without losing data.
#
# Defaults to 18 -> 19. For a future major bump, set the from/to versions:
#   POSTGRES_UPGRADE_FROM=19 POSTGRES_UPGRADE_TO=20 infra/compose/upgrade-postgres.sh
#
# Uses pg_upgrade --link: both clusters live in the same named volume, so table
# files are hard-linked instead of copied. See docs/POSTGRES_UPGRADE.md.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
compose_file="${COMPOSE_FILE:-$repo_root/infra/compose/docker-compose.yml}"
cd "$repo_root"

from="${POSTGRES_UPGRADE_FROM:-18}"
to="${POSTGRES_UPGRADE_TO:-19}"
pair="${from}-to-${to}"

# Pin the currently supported pair; other pairs use the matching image tag
# (pin it by digest in POSTGRES_UPGRADE_IMAGE for a production upgrade).
case "$pair" in
  18-to-19) default_image='tianon/postgres-upgrade@sha256:69b06e74d286e1e28989a6224168def364e771bed49b9ada06448fdc710bd451' ;;
  *)        default_image="tianon/postgres-upgrade:${pair}" ;;
esac
export POSTGRES_UPGRADE_IMAGE="${POSTGRES_UPGRADE_IMAGE:-$default_image}"
export POSTGRES_IMAGE="${POSTGRES_IMAGE:-postgres:${to}-alpine}"

old_dir="/var/lib/postgresql/${from}/docker"
new_dir="/var/lib/postgresql/${to}/docker"

# Same settings as the running stack; docker-compose.yml needs its secrets even to stop.
env_file="${ENV_FILE:-$repo_root/infra/env/.env}"
env_args=()
if [ -f "$env_file" ]; then
  env_args=(--env-file "$env_file")
fi

compose() {
  docker compose ${env_args[@]+"${env_args[@]}"} -f "$compose_file" "$@"
}

echo "==> Using compose file: $compose_file"
echo "==> PostgreSQL $from -> $to (upgrade image: $POSTGRES_UPGRADE_IMAGE)"

echo "==> Stopping the stack (named volumes are kept)..."
compose down

echo "==> Checking the cluster state in the volume..."
# PG_VERSION survives pg_upgrade --link, so it is not enough to detect a stale
# old cluster. pg_control is renamed to pg_control.old when a cluster is
# consumed by pg_upgrade, which is the reliable signal.
read -r -d '' check_script <<EOF || true
old=0; new=0
[ -s '$old_dir/global/pg_control' ] && old=1
[ -s '$new_dir/global/pg_control' ] && new=1
if [ "\$old" -eq 1 ] && [ "\$new" -eq 0 ]; then
  echo PGSTATE:needs-upgrade
elif [ "\$new" -eq 1 ]; then
  echo PGSTATE:already-migrated
elif [ ! -s '$old_dir/PG_VERSION' ]; then
  echo PGSTATE:fresh
else
  echo PGSTATE:unknown
fi
EOF

state="$(compose --profile upgrade run --rm --entrypoint sh postgres-upgrade \
  -c "$check_script" 2>&1 | sed -n 's/^PGSTATE://p' | tail -n 1)"

# pg_upgrade does not copy pg_hba.conf. The new cluster is initialised by the
# Debian-based upgrade image, whose config has no host auth rule, so the app
# (which connects over the network) would otherwise be denied. Restore old rules.
read -r -d '' copy_script <<EOF || true
if [ -s '$old_dir/pg_hba.conf' ]; then
  cp '$old_dir/pg_hba.conf' '$new_dir/pg_hba.conf'
  chown postgres:postgres '$new_dir/pg_hba.conf'
  chmod 600 '$new_dir/pg_hba.conf'
fi
EOF

restore_pg_hba() {
  compose --profile upgrade run --rm --entrypoint sh postgres-upgrade -c "$copy_script"
}

case "$state" in
  needs-upgrade)
    echo "==> Upgrading PostgreSQL $from -> $to in place (pg_upgrade --link)..."
    compose --profile upgrade run --rm postgres-upgrade
    echo "==> Restoring host authentication rules in the new cluster..."
    restore_pg_hba
    ;;
  already-migrated)
    echo "==> No unmigrated PG$from cluster found (already migrated). Nothing to upgrade."
    restore_pg_hba
    ;;
  fresh)
    echo "==> Fresh volume. Nothing to upgrade."
    ;;
  *)
    echo "==> Unexpected volume state; refusing to touch it. Inspect the volume manually." >&2
    exit 1
    ;;
esac

echo "==> Starting the stack on PostgreSQL $to..."
compose up -d

echo "==> Upgrade finished. Verify with:"
echo "    docker compose -f '$compose_file' exec postgres psql -U \"\${POSTGRES_USER:-stockwire_rental}\" -d \"\${POSTGRES_DB:-stockwire_rental}\" -c 'select version();'"

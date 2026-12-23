# Back up and restore

A backup is three files:

| File | Holds |
|------|-------|
| `database.dump` | Everything you have entered: products, jobs, companies, users, settings |
| `uploads.tar.gz` | Uploaded files, such as photos, documents and logos |
| `env` | `infra/env/.env`, with your settings and secrets |

Without `env`, passwords longer than 72 bytes and API keys stop working after a restore.

If you keep files in S3 (`STORAGE_BACKEND=s3`), back up the bucket instead of the uploads folder.

Run all commands from the `stockwire-rental` folder. People can keep working during a backup.

## Back up by hand

```bash
mkdir -p backup && chmod 700 backup
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > backup/database.dump
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T backend \
  tar -czf - -C /app/data uploads > backup/uploads.tar.gz
cp infra/env/.env backup/env
```

Copy the folder to another computer. The files hold passwords and customer data, so store them
encrypted or where only you can read them.

## Back up every night

Save this as `/usr/local/bin/stockwire-backup`, and change the two folders at the top:

```bash
#!/usr/bin/env bash
set -euo pipefail
umask 077

app=/opt/stockwire-rental
backups=/var/backups/stockwire
keep_days=14

cd "$app"
compose=(docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env)
target="$backups/$(date +%F-%H%M%S)"
mkdir -p "$target.part"

"${compose[@]}" exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "$target.part/database.dump"
# tar answers 1 when someone uploads a file at the same time. The archive is still good.
"${compose[@]}" exec -T backend \
  sh -c 'tar -czf - -C /app/data uploads || [ $? -eq 1 ]' > "$target.part/uploads.tar.gz"
cp infra/env/.env "$target.part/env"

# The name only loses ".part" when everything worked. Old backups are removed after that.
mv "$target.part" "$target"
find "$backups" -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime +"$keep_days" -exec rm -r {} +
```

Make it executable, run it once, and then let cron run it at 03:00:

```bash
sudo chmod +x /usr/local/bin/stockwire-backup
sudo /usr/local/bin/stockwire-backup
echo '0 3 * * * root /usr/local/bin/stockwire-backup' | sudo tee /etc/cron.d/stockwire-backup
```

The script keeps the backups on the same server. Copy them to another place too, for example with
[restic](https://restic.net/) or [rclone](https://rclone.org/), or a dead disk takes both.

## Restore

A restore replaces everything in the database. To go back on the same server, start at step 2. The
commands expect the three files in `backup/`.

1. On a new server, clone the repository and restore the settings:

   ```bash
   git clone https://github.com/sj-tech-sweden/stockwire-rental.git
   cd stockwire-rental
   # Copy your backup folder here, and then:
   cp backup/env infra/env/.env
   ```

   Use the version that the backup was made with, or a later one. An older version can't read the
   database of a newer one. For a later version, follow the
   [notes per version](UPGRADING.md#notes-per-version) now, before you go on.

2. Stop the app and put an empty database in place:

   ```bash
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env stop backend
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --wait postgres
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T postgres \
     sh -c 'dropdb -U "$POSTGRES_USER" --if-exists --force "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
   ```

3. Load the database, start the app and load the files:

   ```bash
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T postgres \
     sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --exit-on-error' < backup/database.dump
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --build --wait
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T backend \
     tar -xzf - -C /app/data < backup/uploads.tar.gz
   ```

   With the [ready-made images](INSTALL.md#without-building), write `--no-build` instead of `--build`,
   and check that `STOCKWIRE_VERSION` in `infra/env/.env` is the version from step 1.

4. Sign in, and open a job and one of its files.

## Try your backup

Restore a backup on another computer now, and again from time to time. Until you have done that,
you don't know whether it works.

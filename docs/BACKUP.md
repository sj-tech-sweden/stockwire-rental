# Back up and restore

The app makes its own backups: **Settings → Backup**, for administrators. One backup is one file with
the whole database and all uploaded files. People can keep working while it is made.

## Set it up

1. Open **Settings → Backup** and turn on **Back up automatically**. Choose when, and how many to keep.
2. Turn on **Also copy backups to S3**. Backups are otherwise only kept on the server itself, and a
   dead disk takes both. Amazon S3, Backblaze B2, Cloudflare R2, MinIO and other S3-compatible
   services work. Or download a backup now and then, and keep it on another computer.
3. Turn on **Encrypt these backups** for each place where someone else could read the files. The app
   makes a key and shows it. **Save the key in your password manager.** Without it, nobody can open
   the backup on another server.
4. Press **Back up now**, and look at the result.

If an automatic backup fails, the administrators get a message.

Good to know:

- **Only encrypted backups hold the settings and secrets** from `infra/env/.env`. If you don't encrypt,
  keep a copy of that file yourself. Without it, passwords longer than 72 bytes and API keys stop
  working on a new server.
- An unencrypted backup still holds customer data, password hashes and the passwords of your
  integrations. Keep it private.
- Backups you make by hand or upload are never removed automatically.
- If uploaded files are stored in S3 (`STORAGE_BACKEND=s3`), they are not in the backup. Turn on
  versioning in that bucket.
- The files are in the volume `stockwire-rental-backups`, which `docker compose down -v` deletes too.

## Restore on the same server

Choose **Restore** in the menu of a backup. The app checks the whole file first, and makes a backup of
what you have now. Then it closes for everyone, replaces all data and files, and opens again. Everyone
has to sign in again. If something goes wrong on the way, the app puts the old data back.

A backup from an older version is updated to the version you run. A backup from a newer version is
refused: [upgrade](UPGRADING.md) first.

Automatic syncs and reminders wait after a restore, because the other systems may have changed since the
backup was made. Check your integrations, and then turn the syncs on again in **Settings → Backup**.

Only restore backups that you trust. They can run commands in the database.

## Move to a new server

1. [Install](INSTALL.md) the same version or a later one, and open the app. Don't create an account.
2. Choose **Upload a backup** below the form, and enter the key if the backup is encrypted.
3. If the app shows lines for `infra/env/.env`, copy them now. Then choose **Restore**.
4. Put the lines in `infra/env/.env` in place of the ones with the same name, and run the start command
   again:

   ```bash
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --wait
   ```

5. Sign in with your old account, and open a job and one of its files. The backup settings of the old
   server came along, so check them in **Settings → Backup**. If the old server still runs, give the
   new one another folder in the bucket.

## Open a backup without the app

A backup is a `tar` file. An encrypted one (`.tar.age`) opens with [age](https://age-encryption.org/),
which asks for the key as the passphrase:

```bash
age -d -o backup.tar stockwire-….tar.age
mkdir backup && tar -xf backup.tar -C backup
```

`database.dump` is made by `pg_dump -Fc`, `uploads/` holds the files, and `env` the settings.

## Try your backup

Restore a backup on another computer now, and again from time to time. Until you have done that,
you don't know whether it works.

## With commands instead

You don't need this if you use the backups in the app. It can help when the app doesn't start, or when
another system already collects your backups.

A backup made with commands is three files:

| File | Holds |
|------|-------|
| `database.dump` | Everything you have entered: products, jobs, companies, users, settings |
| `uploads.tar.gz` | Uploaded files, such as photos, documents and logos |
| `env` | `infra/env/.env`, with your settings and secrets |

Without `env`, passwords longer than 72 bytes and API keys stop working after a restore.

If you keep files in S3 (`STORAGE_BACKEND=s3`), back up the bucket instead of the uploads folder.

Run all commands from the `stockwire-rental` folder. People can keep working during a backup.

### Back up by hand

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

### Back up every night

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

### Restore with commands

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
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --wait
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T backend \
     tar -xzf - -C /app/data < backup/uploads.tar.gz
   ```

   Add `--build` after `up -d` if the version from step 1 is 0.47.0 or older, or isn't a release.

4. Sign in, and open a job and one of its files.

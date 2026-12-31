# Upgrading

Run all commands from the `stockwire-rental` folder.

## Upgrade

1. Read the notes below for the version you come from, and the
   [release notes](https://github.com/sj-tech-sweden/stockwire-rental/releases) of every version in
   between.
2. [Make a backup with commands](BACKUP.md#back-up-by-hand). It is the only way back. A backup from
   **Settings → Backup** holds the same, but the old version has to run before you can restore it.
3. Write down the version you run, in case you need to go back to it:

   ```bash
   git describe --tags --always
   ```

4. Get the new version. Replace `X.Y.Z` with the number of the release:

   ```bash
   git fetch --tags
   git checkout X.Y.Z
   ```

   Never choose a version that is older than the one you run. If step 3 showed something like
   `0.47.0-20-g31fc903`, you run changes made after 0.47.0. Then wait for a release with a higher
   number, or use `git pull` instead.

5. If the PostgreSQL version in `infra/compose/docker-compose.yml` has a new first number, follow the
   [PostgreSQL upgrade guide](POSTGRES_UPGRADE.md) before the next step. Otherwise the app starts
   with an empty database.
6. Download and start it:

   ```bash
   docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --pull always --wait
   ```

   If you use `git pull` instead of a release, write `--build` instead of `--pull always`. Without it,
   you get the last release, which can be older than the version you run.

The backend updates the database when it starts. The app can't be used during that time, usually for a few
minutes. You can skip versions: all updates in between run in order.

A new clone follows the `main` branch, which can hold changes that aren't released yet. `git pull`
keeps it on `main`. For daily use, choose a release as in step 4.

A version such as `1.0.0-rc.1` is a release candidate: the coming version, for you to try. GitHub marks it
as a pre-release, and **Check for updates** in the app doesn't mention it. Upgrade to it as above, and to
the finished version later. Until that is out, a new clone also starts the candidate.

## If the upgrade fails

See what went wrong first:

```bash
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env logs --tail 100 backend
```

To go back, check out the version from step 3 with `git checkout`, and copy `backup/env` to
`infra/env/.env`. Then [restore the backup](BACKUP.md#restore-with-commands) from its step 2. An older version can't use a database that a
newer version has updated. After an upgrade of PostgreSQL itself, keep the new PostgreSQL version:
put `POSTGRES_IMAGE=postgres:19-alpine`, with the right number, in `infra/env/.env`.

## Notes per version

### From 0.50.0 or earlier

**The MCP server** (`/mcp`) didn't answer apps that had signed in. It does now. An app that you connected
earlier may have to be connected again. The address, also for the Claude app, is under
**Settings → AI Assistant**. If your own ingress or proxy only passes on `/api`, add `/mcp`, `/oauth/` and
`/.well-known/`.

**The AI assistant** no longer uses the saved API key when you change to another provider. Enter the key of
the new one. If the assistant uses `LLM_API_KEY` with an address from the settings page that isn't
`LLM_BASE_URL`, enter that key on the settings page too.

**The chat is now for every role**, not only admins, and it uses your AI provider. To hide it from a role or
a user, turn off the assistant under **Settings → Modules**. Managers can now also make changes through the
chat and MCP, and the Warehouse role can report damage, as they can in the app. The chat asks before it
saves anything.

### From 0.49.0 or earlier

The suggested categories, such as Audio > Speakers, now have a 3D model for the warehouse view. The
upgrade gives one to the suggested categories you have. A category keeps the model you chose for it or
for a category above it. If you chose a model for a product type other than cases, nothing is added.
To go back for a category, choose **Plain box** or **Not chosen here** in **Settings → Inventory**.

### From 0.48.0 or earlier

If the API has its own address (`API_BASE_URL`), update the backend before the frontend. The new
frontend sends a header, `X-Change-Id`, that an older backend refuses. Until both are updated, scans
wait in the offline queue instead of being saved, and looking up a code by scanning fails.

If your ingress or reverse proxy has its own list of allowed CORS headers, add `X-Change-Id` to it.

### From 0.47.0 or earlier

Docker Compose 2.24 or later is required.

`docker-compose.yml` now runs as production and refuses to start without `JWT_SECRET_KEY`,
`API_KEY_PEPPER` and `PASSWORD_PEPPER`. Earlier versions never passed them to the backend, so the
install used values that are public in the source code. Do this before you start the new version:

1. In `infra/env/.env`, remove `APP_ENV=development`, and remove
   `VITE_API_BASE_URL=http://localhost:8000` if it is there.
2. If you use API keys or linked partner instances, choose one:
   - Create the keys and partner links again after the upgrade (recommended).
   - Or keep the existing keys working by adding `API_KEY_PEPPER=stockwire-default-api-key-pepper`
     before step 3. That value is public.
3. Run `./infra/env/generate-secrets.sh`. It fills in the secrets that are missing.
4. Look through the rest of `infra/env/.env` for old test values. Settings for single sign-on,
   e-mail, storage, public addresses and more used to be ignored, and now take effect.

What else changes:

- **Everyone has to sign in again.** A password longer than 72 bytes has to be reset.
- **Single sign-on needs HTTPS**, because sign-in cookies are now marked as secure. `localhost` is an
  exception in most browsers. See [HTTPS](HTTPS.md).
- **Single sign-on roles.** Without a group mapping, people now keep the role an admin gave them.
  Earlier, every sign-in set it back to the default role.
- **AI apps connected through MCP** now ask for permission when you connect them. Apps that are
  already connected keep working, but their access can no longer be used for the rest of the API.
- **Viewers** can no longer control the LED lights or add new skills and certifications to the shared
  lists. They still set their own under Profile.
- **Technical specs** (`/stockwire/products/{id}/device-specs` and `video-specs`) of products that
  aren't public now need an API key or a signed-in user. If Stagewire stops showing them, check that
  it has an API key.
- **One address.** The frontend container forwards `/api` to the backend, so the app only needs port
  9000. An install with its own API address keeps working as it is.
- **PostgreSQL, Valkey, Prometheus and Grafana** can only be reached from the server itself. Set
  `INTERNAL_BIND_ADDRESS=0.0.0.0` if another computer needs them, and change their passwords first.
- **Containers start again after a reboot.** Use `docker compose ... down` to stop them for good.
- **Backups are built in.** Turn them on in **Settings → Backup**. They are kept in a new volume,
  `stockwire-rental-backups`. Keep your own backup script until you have tried them.
- **Uploads.** If uploading a file fails, run the `chown` command in the
  [installation guide](INSTALL.md#if-something-doesnt-work) once.

If you run the images without this compose file, for example in Kubernetes:

- Set `APP_ENV=production` and the three secrets on the backend.
- Mount a lasting folder on `/app/data/backups` (`BACKUP_LOCAL_PATH`), which user 1000 can write to.
  Several backend containers must share it, because it also tells them that a restore is running.
- Set `BACKEND_ORIGIN` on the frontend container, such as `http://backend:8000`, and
  `STORAGE_MAX_UPLOAD_MB` if you changed it on the backend. The web app itself needs neither while your
  own ingress sends `/api` to the backend, or while `API_BASE_URL` points to it.
- To connect the Claude app or another app through [MCP](MCP_SERVER.md), set `BACKEND_ORIGIN` even then,
  or let your ingress send `/mcp`, `/oauth/` and `/.well-known/` to the backend. Otherwise the app gets
  HTTP 502.
- `BACKEND_ORIGIN` and `METRICS_BACKEND_ORIGIN` must be the address inside the cluster, without a path.
  Use the name of the backend's Service, not the public address of an ingress. With a path, or a name
  that doesn't exist, the frontend container doesn't start.
- If the backend has its own hostname, set `API_BASE_URL=https://api.example.com` on the frontend and
  `CORS_ORIGINS=https://rental.example.com` on the backend, with your own addresses.
- Check the backend with `httpGet` probes on `/api/v1/health/live`, port 8000. The backend image no
  longer has `curl`, so a probe that runs it fails.
- Add a `startupProbe` that allows several minutes. The database is updated before the backend answers,
  and a liveness probe would otherwise stop it halfway:

  ```yaml
  startupProbe:
    httpGet:
      path: /api/v1/health/live
      port: 8000
    periodSeconds: 10
    failureThreshold: 60
  livenessProbe:
    httpGet:
      path: /api/v1/health/live
      port: 8000
  ```

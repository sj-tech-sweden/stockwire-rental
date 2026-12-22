# Install Stockwire Rental

This guide takes you from an empty computer to a running system with Docker. For work on the
code itself, see the [Development Guide](DEVELOPMENT_GUIDE.md).

## What you need

- A computer or server with [Docker](https://docs.docker.com/get-docker/) and Docker Compose 2.24
  or later (`docker compose version`).
- Git.
- On Windows, run the commands in WSL or Git Bash.
- Free ports: 9000 (the app), 8000 (the API) and 1883 and 9001 (LED controllers). On the computer
  itself also 3000, 5432, 6380 and 9090.

## 1. Install

```bash
git clone https://github.com/sj-tech-sweden/stockwire-rental.git
cd stockwire-rental
./infra/env/generate-secrets.sh
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --build --wait
```

The first start builds the app and prepares the database, which takes several minutes. `generate-secrets.sh` creates
`infra/env/.env`, which holds your settings and secrets. Keep a copy of that file somewhere safe.

## 2. Create the first account

Open <http://localhost:9000>. The app asks you to create the administrator account. Do this right
away: until then, anyone who can reach the address can create it.

If the page doesn't work, `docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env logs backend`
shows what is wrong.

Next steps in the app:

- **Settings > Company**: your name, logo and currency.
- **Settings > Modules**: turn off the parts you don't use.
- **Settings > Auth**: create accounts for your colleagues. The Warehouse role can scan and pack, but
  does not see prices.

## 3. Use it from phones and other computers

Open `http://<address of the server>:9000`, for example `http://192.168.1.20:9000`. Only port 9000
is needed.

Browsers allow the following only over HTTPS (or on `localhost`):

- scanning with the camera and NFC
- installing the app and opening it without a network
- single sign-on

So set up HTTPS before the warehouse starts to use the app. You need a domain name that points to
the server, and a reverse proxy. With [Caddy](https://caddyserver.com/) on the same server, this is
the whole `Caddyfile`. Caddy gets the certificate itself:

```text
rental.example.com {
    reverse_proxy localhost:9000
}
```

Any other reverse proxy works too. It must forward WebSockets and send the `X-Forwarded-For` and
`X-Forwarded-Proto` headers.

Then add these lines to `infra/env/.env` and run the start command again:

```dotenv
FRONTEND_BASE_URL=https://rental.example.com
FORWARDED_ALLOW_IPS=172.16.0.0/12
```

The first is used in password reset e-mails, single sign-on, webhooks and links in other systems.
The second lets the app believe the proxy when it says which user a request comes from. Without it,
everyone shares one limit for failed sign-ins. If the proxy runs on another computer, use the address
of that computer instead. If your Docker networks don't start with `172.`, use the subnet that
`docker network inspect compose_default` shows.

## Change settings

Edit `infra/env/.env` and run the start command again:

```bash
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d
```

All settings are listed in [Environment Variables](ENVIRONMENT_VARIABLES.md).

## Update

Make a backup first (see below), then:

```bash
git pull
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --build --wait
```

The database is updated when the backend starts. Read
[Upgrading](RELEASE_AND_SECRETS.md#upgrading-from-0480-or-earlier) before you update from an older
version, and the [PostgreSQL upgrade guide](POSTGRES_UPGRADE.md) when the PostgreSQL version in the
compose file has changed.

## Back up

A backup is three files: the database, the uploaded files and `infra/env/.env`.

```bash
mkdir -p backup
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > backup/database.dump
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T backend \
  tar -czf - -C /app/data uploads > backup/uploads.tar.gz
cp infra/env/.env backup/env
```

Store the files on another computer. They hold passwords and customer data.

If you use S3 for files (`STORAGE_BACKEND=s3`), back up the bucket instead of the uploads folder.

### Restore

On a new server: clone the repository, copy `backup/env` to `infra/env/.env`, and run:

```bash
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --wait postgres
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T postgres \
  sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < backup/database.dump
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --build --wait
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -T backend \
  tar -xzf - -C /app/data < backup/uploads.tar.gz
```

Restoring over an existing install replaces its data.

## Before you open it to the internet

- Put only the reverse proxy on the internet (ports 80 and 443). Block 8000, 9000, 1883 and 9001 in
  the firewall of your router or hosting provider. Docker opens its ports past `ufw`.
- The database, Valkey, Prometheus and Grafana can only be reached from the server itself. Leave
  `INTERNAL_BIND_ADDRESS` alone unless you have changed their passwords.
- The MQTT broker for LED controllers accepts anyone who can reach port 1883.
- Prometheus and Grafana are optional. See the [Metrics Guide](METRICS_GUIDE.md).

## If something doesn't work

| What you see | What to do |
|--------------|------------|
| `port is already allocated` | Another program uses the port. Stop it, or change the port in `infra/compose/docker-compose.yml`. |
| `run infra/env/generate-secrets.sh` | Run that script, and use `--env-file infra/env/.env` in every command. |
| Other devices show the sign-in page but can't sign in | Remove `VITE_API_BASE_URL` from `infra/env/.env` and run the start command again. |
| Uploading a file fails after an update | Run `docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -u root backend chown -R appuser:appuser /app/data/uploads` once. |
| The camera doesn't start | The browser needs HTTPS. See step 3. |

Stop the app with `docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env down`.
Your data stays. Adding `-v` deletes all data.

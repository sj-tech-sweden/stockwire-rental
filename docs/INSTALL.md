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
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --wait
```

The first start downloads the app and prepares the database, which takes a few minutes. `generate-secrets.sh` creates
`infra/env/.env`, which holds your settings and secrets. Keep a copy of that file somewhere safe.

Docker downloads the last release, for ordinary computers (x86-64) and for ARM, such as a Raspberry Pi
with a 64-bit system or a newer Mac. To run the newest source code instead, add `--build` to the
command. If a download fails, Docker builds the app as well, which needs several gigabytes of
memory. On a small computer, add `--no-build` to stop instead.

## 2. Create the first account

Open <http://localhost:9000>. The app asks you to create the administrator account. Do this right
away: until then, anyone who can reach the address can create it.

Do you move from another server? Choose **Upload a backup** below the form instead. See
[Move to a new server](BACKUP.md#move-to-a-new-server).

If the page doesn't work, `docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env logs backend`
shows what is wrong.

The first start guide then takes you through the company details, modules, categories, e-mail and
colleagues. You can skip any step, and open the guide again from **Settings**.

Invitation links use the address in `FRONTEND_BASE_URL`, or else the address where you have the app
open. A link made on `localhost` only works on that computer, so open the app at the address of the
server (step 3) before you invite others.

## 3. Use it from phones and other computers

Open `http://<address of the server>:9000`, for example `http://192.168.1.20:9000`. Only port 9000
is needed.

Browsers allow the following only over HTTPS (or on `localhost`):

- scanning with the camera and NFC
- installing the app and opening it without a network
- single sign-on

So set up HTTPS before the warehouse starts to use the app. You need a domain name that points to
the server, and a reverse proxy. With [Caddy](https://caddyserver.com/) on the same server, this is
the whole `Caddyfile`:

```text
rental.example.com {
    respond /metrics 404
    reverse_proxy localhost:9000
}
```

Then add these lines to `infra/env/.env` and run the start command again:

```dotenv
FRONTEND_BASE_URL=https://rental.example.com
FORWARDED_ALLOW_IPS=172.16.0.0/12
```

The [HTTPS guide](HTTPS.md) explains these settings. It also covers nginx, a proxy on another
computer, and a server that isn't on the internet.

## Change settings

Edit `infra/env/.env` and run the start command again:

```bash
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d
```

All settings are listed in [Environment Variables](ENVIRONMENT_VARIABLES.md).

## Update and back up

- [Upgrading](UPGRADING.md) explains how to move to a new version, and back if something goes wrong.
- Turn on automatic backups in **Settings → Backup** before you put real data in the app. Send them to
  another place too, such as an S3 bucket. [Back up and restore](BACKUP.md) explains it.

## Before you open it to the internet

- Put only the reverse proxy on the internet (ports 80 and 443). Block 8000, 9000, 1883 and 9001 in
  the firewall of your router or hosting provider. Docker opens its ports past `ufw`.
- The database, Valkey, Prometheus and Grafana can only be reached from the server itself. Leave
  `INTERNAL_BIND_ADDRESS` alone unless you have changed their passwords.
- `/metrics` has a known default password. Block it in the reverse proxy, as in the
  [HTTPS guide](HTTPS.md), or set your own `PROMETHEUS_METRICS_PASSWORD` in `infra/env/.env` and in
  `infra/compose/prometheus.yml`.
- The MQTT broker for LED controllers accepts anyone who can reach port 1883.
- Prometheus and Grafana are optional. See the [Metrics Guide](METRICS_GUIDE.md).

## If something doesn't work

| What you see | What to do |
|--------------|------------|
| `port is already allocated` | Another program uses the port. Stop it, or change the port in `infra/compose/docker-compose.yml`. |
| `run infra/env/generate-secrets.sh` | Run that script, and use `--env-file infra/env/.env` in every command. |
| Other devices show the sign-in page but can't sign in | Remove `VITE_API_BASE_URL` from `infra/env/.env` and run the start command again. |
| Uploading a file fails after an update | Run `docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env exec -u root backend chown -R appuser:appuser /app/data/uploads` once. |
| A backup says that the folder can't be written to | Run the same command with `/app/data/backups` at the end. |
| The camera doesn't start | The browser needs HTTPS. See step 3. |

Stop the app with `docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env down`.
Your data stays. Adding `-v` deletes all data.

# HTTPS with a reverse proxy

Browsers only allow camera and NFC scanning, installing the app and opening it without a network
on an HTTPS address. Single sign-on needs HTTPS too. A reverse proxy adds it: people visit
`https://rental.example.com`, and the proxy passes the requests on to port 9000.

This guide assumes that Stockwire Rental already runs. See the [installation guide](INSTALL.md).

## What the proxy must do

- Forward everything to port 9000. The app, the API and the live updates share that address.
- Forward WebSockets, which carry the live updates.
- Keep the `Host` header, and send `X-Forwarded-For` and `X-Forwarded-Proto`.
- Accept uploads of 25 MB, or more if you raise `STORAGE_MAX_UPLOAD_MB`.
- Pass long answers on as they arrive, without collecting them first.

Caddy does all of this by itself. With other proxies, check each point. Also block `/metrics`, as in
the examples.

## Before you start

1. Create a DNS record for the name, such as `rental.example.com`, that points to the server.
2. Let ports 80 and 443 through to the server. The certificate is issued through them.

If the app must not be reachable from the internet, see [Only on your own network](#only-on-your-own-network).

## Caddy

[Install Caddy](https://caddyserver.com/docs/install) on the server and use this `Caddyfile`:

```text
rental.example.com {
    respond /metrics 404
    reverse_proxy localhost:9000
}
```

Caddy gets the certificate and renews it. The second line keeps the measurements for Prometheus, which
have a known default password, away from the internet.

## nginx

Get a certificate first, for example with [Certbot](https://certbot.eff.org/). Then add this site:

```nginx
map $http_upgrade $connection_upgrade {
    default upgrade;
    ""      "";
}

server {
    listen 80;
    server_name rental.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name rental.example.com;

    ssl_certificate     /etc/letsencrypt/live/rental.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/rental.example.com/privkey.pem;

    # A little above STORAGE_MAX_UPLOAD_MB (25). The default of nginx is 1 MB.
    client_max_body_size 30m;

    # Measurements for Prometheus. They have a known default password.
    location = /metrics {
        return 404;
    }

    location / {
        proxy_pass http://127.0.0.1:9000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_buffering off;
        proxy_read_timeout 1h;
    }
}
```

## Tell the app about the proxy

Add these lines to `infra/env/.env`:

```dotenv
FRONTEND_BASE_URL=https://rental.example.com
FORWARDED_ALLOW_IPS=172.16.0.0/12
```

Then run the start command again:

```bash
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --wait
```

- `FRONTEND_BASE_URL` is used in password reset e-mails, single sign-on, webhooks and links in
  other systems.
- `FORWARDED_ALLOW_IPS` lets the app believe the proxy when it says which user a request comes
  from. Without it, everyone shares one limit for failed sign-ins. The value depends on where the
  proxy runs:

| The proxy runs | Value |
|----------------|-------|
| On the same server | `172.16.0.0/12`. If your Docker networks don't start with `172.`, use the subnet that `docker network inspect compose_default` shows. |
| On another computer | The address of that computer, such as `192.168.1.5`. |

If the proxy runs on another computer, point it to `<address of the server>:9000` instead of
`localhost:9000`. The traffic between them isn't encrypted, so keep it on a network you trust.

## Check that it works

1. Open `https://rental.example.com` on a phone and sign in.
2. Open **Scan** and start the camera.
3. Open the same job on two devices and change it on one. The other one follows within seconds. If
   it doesn't, the proxy doesn't forward WebSockets.
4. Upload a photo of a few megabytes. An error 413 means that the proxy has a lower limit.

Then block port 9000 and the others from the internet. See
[Before you open it to the internet](INSTALL.md#before-you-open-it-to-the-internet).

## Only on your own network

The browsers still need a certificate they trust. There are two ways:

- **A real certificate for an internal address (recommended).** Let the DNS record point to the
  internal address of the server, such as `192.168.1.20`, and get the certificate with a DNS
  challenge. Nothing has to be open to the internet. Both
  [Caddy](https://caddyserver.com/docs/automatic-https#dns-challenge) and
  [Certbot](https://eff-certbot.readthedocs.io/en/stable/using.html#dns-plugins) support it for
  many DNS providers.
- **Caddy's own certificates.** Add `tls internal` to the site in the `Caddyfile`. You must then
  install Caddy's root certificate on every phone and computer, or their browsers show a warning
  and the app can't be installed.

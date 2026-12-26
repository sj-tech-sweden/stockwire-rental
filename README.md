# Stockwire Rental

Run your rental company's warehouse, jobs and crew from one app, on your own server.

Stockwire Rental is for companies that rent out equipment, such as sound, light, video and stage
gear. It is free and open source, works on phones and computers, and is in English and Swedish.

![A rack in the 3D warehouse, with the devices on its shelves](docs/screenshots/readme/warehouse-3d-rack.png)

## What you can do with it

- **Know what you have and where it is.** Track single devices and counted stock, in one or several
  warehouses, down to the shelf. See the warehouse in 3D.
- **Bring your inventory with you.** Import it from a CSV or JSON file. Exports from HireHop are
  recognised.
- **See what is free.** Plan jobs with customers, venues and dates. The app shows shortages, and helps
  you rent or buy what is missing.
- **Pack and take back by scanning.** Use the camera of a phone, a barcode scanner or NFC. Pick lists
  follow the order of the shelves. At return, the app shows what is missing or damaged.
- **Keep scanning without a network.** Scans and changes are saved on the device and sent when the
  network is back.
- **Count your stock.** Do a stocktake with a phone, and check the differences before they are
  applied.
- **Look after your gear.** Report defects, plan maintenance and print labels.
- **Plan people and transport.** Book crew by skill and certificate, and plan routes for your vehicles.
- **Show your gear on your website.** Choose which products are public, and let your website read them
  from the API.
- **Follow the money.** Create quotes as PDF, and track costs and payments per job. In the app,
  only managers and administrators see prices.

You can turn off the modules you don't need, for everyone or for one role or user.

| Pick list | Return check-in |
|---|---|
| ![A pick list in walking order](docs/screenshots/readme/pick-list.png) | ![Return check-in with missing and damaged items](docs/screenshots/readme/return-check-in.png) |

![Counting a shelf during a stocktake](docs/screenshots/readme/stocktake.png)

### What it doesn't do

**It doesn't issue invoices.** It creates quotes, with one VAT rate for the whole company, and lets
you mark a job as paid. Write the invoices in your accounting system, which also handles bookkeeping
and VAT reports. There is no built-in connection to an accounting system.

## Install

You need [Docker](https://docs.docker.com/get-docker/) with Compose 2.24 or later, and Git.

```bash
git clone https://github.com/sj-tech-sweden/stockwire-rental.git
cd stockwire-rental
./infra/env/generate-secrets.sh
docker compose -f infra/compose/docker-compose.yml --env-file infra/env/.env up -d --wait
```

Open http://localhost:9000 and create the administrator account. The first start takes a few minutes.

Before you use it for real work:

1. [Set up HTTPS](docs/HTTPS.md). Phones need it for the camera and for working without a network.
2. [Set up backups](docs/BACKUP.md).

The [installation guide](docs/INSTALL.md) has the details. Do you already run an older version? Read
[Upgrading](docs/UPGRADING.md).

## Get help

- The app has a help centre, under **Help** in the menu.
- Found a bug, or missing something? [Open an issue](https://github.com/sj-tech-sweden/stockwire-rental/issues/new/choose).
- Found a security problem? [Report it privately](SECURITY.md), not in an issue.

## Works with

Single sign-on (Microsoft Entra ID, Keycloak and others), Twenty CRM, ProductionPlanner, Eventory,
calendar apps, S3 storage, ESPHome lights on the shelves, and other Stockwire
Rental installs that you rent from. There is also an [API](docs/API_REFERENCE.md).

## Documentation

### Operations

| Document | Description |
|----------|-------------|
| [Installation Guide](docs/INSTALL.md) | From an empty computer to a running system |
| [HTTPS](docs/HTTPS.md) | Caddy, nginx and other reverse proxies |
| [Back up and restore](docs/BACKUP.md) | Automatic backups, and moving to a new server |
| [Upgrading](docs/UPGRADING.md) | Move to a new version, or back |
| [PostgreSQL Major Version Upgrade](docs/POSTGRES_UPGRADE.md) | Data-preserving database migration |
| [Release & Secrets](docs/RELEASE_AND_SECRETS.md) | Release workflow, required secrets |
| [Playwright Artifacts](docs/PLAYWRIGHT_ARTIFACTS.md) | E2E test artifact management |
| [Testing Guide](docs/TESTING_GUIDE.md) | Testing strategy and best practices |

### Core Documentation

| Document | Description |
|----------|-------------|
| [Bootstrap & Repo Structure](docs/BOOTSTRAP.md) | Repository orientation for new contributors |
| [Development Guide](docs/DEVELOPMENT_GUIDE.md) | Local dev, testing, debugging workflows |
| [API Overview](docs/API_REFERENCE.md) | API structure, patterns and which parts are stable |
| [Frontend Architecture](docs/FRONTEND_ARCHITECTURE.md) | Frontend structure, stores, components |
| [Database Schema](docs/DATABASE_SCHEMA.md) | ERD overview, model relationships, migrations |
| [Environment Variables](docs/ENVIRONMENT_VARIABLES.md) | Complete env var reference |

### Architecture & Planning

| Document | Description |
|----------|-------------|
| [12-Factor Architecture](docs/ARCHITECTURE_12FACTOR.md) | Architecture decisions and runtime model |
| [Implementation Plan](docs/IMPLEMENTATION_PLAN.md) | Phased implementation approach |
| [Issue-Driven Roadmap](docs/ROADMAP_FROM_ISSUES.md) | Backlog priorities and delivery status |
| [Test Coverage Matrix](docs/TEST_COVERAGE_MATRIX.md) | Automated test coverage mapping |

### UI & Brand

| Document | Description |
|----------|-------------|
| [Brand & UI System](docs/BRAND_UI_SYSTEM.md) | Design tokens, colors, typography |
| [i18n Guide](docs/I18N_GUIDE.md) | Internationalization for developers |

### Feature Guides

| Document | Description |
|----------|-------------|
| [Route Planner](docs/ROUTE_PLANNER.md) | Route planning and vehicle management |
| [Crew Management](docs/CREW_MANAGEMENT.md) | Crew roles, skills, certifications |
| [Warehouse LEDs](docs/WAREHOUSE_LEDS.md) | LED controller integration |
| [Calendar Feeds](docs/CALENDAR_FEEDS.md) | ICS calendar subscriptions |
| [Custom Fields](docs/CUSTOM_FIELDS.md) | Dynamic field system |
| [Reports](docs/REPORT_GENERATOR.md) | PDF and HTML documents from templates |
| [Notifications](docs/NOTIFICATIONS.md) | Push and email notifications |

### Integration Guides

| Document | Description |
|----------|-------------|
| [Storage & Files](docs/STORAGE_FILES_GUIDE.md) | Local vs S3 storage, file uploads |
| [Entra ID SSO](docs/SSO_ENTRA_ID_GUIDE.md) | Microsoft Entra ID integration |
| [Keycloak SSO](docs/SSO_KEYCLOAK_GUIDE.md) | Keycloak integration |
| [Metrics Guide](docs/METRICS_GUIDE.md) | Prometheus + Grafana monitoring |
| [Integration field ownership](docs/INTEGRATION_FIELD_OWNERSHIP.md) | Which system owns which field in each sync |
| [MCP Server](docs/MCP_SERVER.md) | Let AI agents use the assistant's tools |

## Stack

- **Backend**: Python, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2
- **Frontend**: Quasar (Vue 3 + Vite + Pinia), Orbit.js (offline-first)
- **Data**: PostgreSQL, Valkey (Redis-compatible)
- **Messaging**: MQTT bridge + internal event bus abstraction
- **Observability**: Prometheus metrics, structured JSON logging

## Development

```bash
./infra/env/generate-secrets.sh
docker compose -f infra/compose/docker-compose.dev.yml --env-file infra/env/.env up -d --build --wait
docker compose -f infra/compose/docker-compose.dev.yml --env-file infra/env/.env run --rm backend python scripts/seed_demo.py
```

This starts the app on http://localhost:9000 and the API on http://localhost:8000 (documentation at `/docs`), with demo data. Sign in with `admin@stockwire.app` and `stockwire-demo`. Never load the demo data on a server that others can reach.

The backend reloads when you change its code. For the frontend, see the [Development Guide](docs/DEVELOPMENT_GUIDE.md#frontend).

## Tests

```bash
docker compose -f infra/compose/docker-compose.dev.yml --env-file infra/env/.env run --rm backend pytest
cd frontend && npm ci && npm run test:smoke
```

## Contributing

Bug reports, ideas and pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)

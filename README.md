# AtendeFlow

**AtendeFlow is a Brazilian Portuguese receptionist for appointment-based businesses.** Customers can ask questions and manage bookings through web chat or WhatsApp. Staff use a private dashboard to manage the agenda, handle conversations and update the business profile.

[Run locally](#run-locally) · [Configure a business](#configure-a-business) · [Run checks](#run-checks) · [Repository map](#repository-map) · [Current state](CURRENT_STATE.md)

AtendeFlow started with barbershops. The same engine already runs a [martial arts gym demo](docs/LOCAL_DEVELOPMENT.md#try-a-fictional-martial-arts-gym) that answers questions about memberships and group class times and books private lessons. A salon can use the same configuration model for treatments, stylists, and appointment lengths.

## What works today

- **Customer chat** answers questions about the business, checks availability, and lets customers book, reschedule, cancel, review their appointments, or ask for a person. The backend rechecks availability and requires explicit confirmation before changing an appointment.
- **Business dashboard** shows the weekly agenda, confirmed and canceled appointments, and the value of confirmed bookings. Staff can review and close handoff requests. The private dashboard also shows WhatsApp replies held after a permanent delivery failure.
- **Local WhatsApp rehearsal** exercises signed incoming messages and outgoing text replies with a simulated Meta API. It verifies that an appointment appears in the dashboard, a repeated event creates only one booking, and temporary send failures retry.

The browser MVP is usable locally. The Windows staging rehearsal verified delivery to the Meta test phone and the salon booking lifecycle. See the project checkpoint for current verification and blockers. [Current state](CURRENT_STATE.md) · [Pilot approval](docs/PILOT_ONBOARDING.md#intended-shop-sign-off)

## Configure a business

### Existing shop on Supabase

For a single shop with a saved profile, point FastAPI and WhatsApp at the same PostgreSQL database and shop schema using `BARBER_POSTGRES_DSN` and `BARBER_POSTGRES_SCHEMA` in the root `.env`. Follow the [saved profile guide](docs/CONFIGURATION.md#single-shop-saved-profile-2026-12-21) to verify the shop before connecting WhatsApp. Keep credentials out of the frontend.

The saved profile takes precedence over the example files. After editing it in the dashboard, restart both Python services and verify the active revision. Keep any configured catalog and schedule files available because startup still validates them.

### Local demo or first setup

1. Copy a [business example](docs/LOCAL_DEVELOPMENT.md#business-examples) and edit `catalog.json` to set services, prices, durations, staff, FAQs and the assistant’s wording.
2. Edit `schedule.json` to set opening days, hours and the booking interval.
3. Set `BUSINESS_CATALOG_PATH` and `BUSINESS_SCHEDULE_PATH` in the root `.env`, then restart the app. Use a disposable database for fictional bookings.

Start from the [Studio John Moraes salon catalog](examples/barbershop_profile/catalog.json) or the [Academia Horizonte gym catalog](examples/martial_arts_gym/catalog.json). The [configuration guide](docs/CONFIGURATION.md) explains schedules, database options, and administrative access.

## Keep track of bookings and sales

Today the database saves the service, professional, appointment date and time, quoted price, and booking status. The weekly summary totals the quoted prices of confirmed appointments as **scheduled value**. The product direction includes reporting on completed sales and collected payments, importing a business’s existing information, and exporting records for use in other tools. The current [SQLite-to-PostgreSQL importer](docs/CONFIGURATION.md#import-a-sqlite-backup-into-postgresql) moves AtendeFlow’s own application data between databases.

## Run locally

Use Python 3.11 or newer, Node.js 24 and npm 11. The demo requires SQLite 3.35 or newer. Run this setup once from the repository root in Windows PowerShell.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm ci
npm --prefix frontend ci
```

The setup preserves an existing `.env`. If yours points to a real shop, use the [isolated dashboard preview](frontend/README.md#preview-with-fictional-data) for experiments. Otherwise, start FastAPI and the [Next.js frontend](frontend/README.md) together from the repository root.

```powershell
npm run dev
```

For separate terminals, run `npm run backend` in one and `npm run frontend` in the other, both from the repository root. Press Ctrl+C to stop. Inside `frontend/`, `npm run dev` still starts only Next.js.

Open [the local chat and agenda](http://127.0.0.1:3000/) and ask `Quais são os preços?`. Use [PostgreSQL for the shared deployment](docs/CONFIGURATION.md#private-web-deployment). The default demo uses SQLite and runs without API credentials after setup. Use [Ollama mode](docs/LOCAL_DEVELOPMENT.md#modes) to test local AI interpretation. FastAPI uses the same booking engine and database for the browser and WhatsApp channels.

## Run checks

Run these commands from the repository root. Stop the Next.js development server before building. The browser suite requires installed Chrome and free ports 3100 and 8765. It starts the production build and a local FastAPI fixture with disposable SQLite data.

```powershell
# Offline Python tests
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider

# Dashboard checks, in order
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
npm --prefix frontend test
```

See the [test guide](docs/knowledge-base/testing.md) for PostgreSQL coverage and [local development](docs/LOCAL_DEVELOPMENT.md) for example conversations and WhatsApp simulations.

## Repository map

- **Backend** — [FastAPI](app/main.py) and the separate [WhatsApp runtime](app/whatsapp_runtime.py) share [conversation logic](app/dialogue/), [booking rules](app/booking/) and [persistence](app/persistence/).
- **Dashboard** — [Next.js features](frontend/src/features/) include the [agenda and calendar](frontend/src/features/agenda/) and [business profile settings](frontend/src/features/settings/).
- **Tests** — [Python tests](tests/) are grouped by domain. [Playwright tests](frontend/tests/) cover access, calendar behavior, dashboard views, staff operations and booking transactions.
- **Examples and tools** — [Business profiles](examples/) supply sample catalogs and schedules. [Scripts](scripts/) include benchmarks and the development workspace launcher.

The [engineering knowledge base](docs/knowledge-base/index.md) links architecture, decisions, evaluation evidence and runbooks. The [roadmap](ROADMAP.md) tracks development and release checks.

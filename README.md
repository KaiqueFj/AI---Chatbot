# AtendeFlow

**A WhatsApp receptionist platform for service businesses.** The goal is to let barbershops, salons, gyms, and other appointment-based businesses set up an assistant using their own services, hours, prices, and policies. Customers can ask questions in Brazilian Portuguese and book through chat. The business keeps the appointment records and can see what was booked, when, and for how much.

AtendeFlow started with barbershops. The same engine already runs a [martial arts gym demo](docs/LOCAL_DEVELOPMENT.md#try-a-fictional-martial-arts-gym) that answers questions about memberships and group class times and books private lessons. A salon can use the same configuration model for treatments, stylists, and appointment lengths.

## What works today

- **Customer chat** answers questions about the business, checks availability, and lets customers book, reschedule, cancel, review their appointments, or ask for a person. The backend rechecks availability and requires explicit confirmation before changing an appointment.
- **Business dashboard** shows the weekly agenda, confirmed and canceled appointments, and the value of confirmed bookings. Staff can review and close handoff requests. The private dashboard also shows WhatsApp replies held after a permanent delivery failure.
- **Local WhatsApp rehearsal** exercises signed incoming messages and outgoing text replies with a simulated Meta API. It verifies that an appointment appears in the dashboard, a repeated event creates only one booking, and temporary send failures retry.

The browser MVP is usable locally. The Windows staging rehearsal verified delivery to the Meta test phone and the salon booking lifecycle. See the project checkpoint for current verification and blockers. [Current state](CURRENT_STATE.md) · [Pilot approval](docs/PILOT_ONBOARDING.md#intended-shop-sign-off)

## Configure a business

1. Edit `catalog.json` to set the business name, services, prices, durations, staff, frequently asked questions, and the assistant’s wording.
2. Edit `schedule.json` to set opening days, hours, and the booking interval.
3. Set `BUSINESS_CATALOG_PATH` and `BUSINESS_SCHEDULE_PATH` in `.env`, then restart the app. Test with fictional bookings in the browser before connecting a WhatsApp number.

Start from the [Studio John Moraes salon catalog](examples/barbershop_profile/catalog.json) or the [Academia Horizonte gym catalog](examples/martial_arts_gym/catalog.json). The [configuration guide](docs/CONFIGURATION.md) explains schedules, database options, and administrative access.

## Keep track of bookings and sales

Today the database saves the service, professional, appointment date and time, quoted price, and booking status. The weekly summary totals the quoted prices of confirmed appointments as **scheduled value**. The product direction includes reporting on completed sales and collected payments, importing a business’s existing information, and exporting records for use in other tools. The current [SQLite-to-PostgreSQL importer](docs/CONFIGURATION.md#import-a-sqlite-backup-into-postgresql) moves AtendeFlow’s own application data between databases.

## Run locally

From the project root in Windows PowerShell, run **`npm run dev`** for FastAPI and the [Next.js dashboard](http://127.0.0.1:3000). Stop both with Ctrl+C. Use **`npm run dev -- --offline`** for a fresh fictional Studio agenda. **`npm run dev:whatsapp`** requires the Supabase development profile, shares its agenda, login and root `.env` setting `AI_MODE`, and can send real [test channel](docs/LOCAL_DEVELOPMENT.md#whatsapp-test-channel) replies after confirmation. Choose one command per session.

First setup only, with Python 3.11+, SQLite 3.35+, Node.js 24 and npm 11:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm ci --prefix frontend
npm run dev
```

Open [the local chat and agenda](http://127.0.0.1:8000) and ask `Quais são os preços?`. The default demo uses SQLite and runs without API credentials after setup. Use [Ollama mode](docs/LOCAL_DEVELOPMENT.md#modes) to test local AI interpretation. FastAPI uses the same booking engine and database for the browser and WhatsApp channels.

Run the offline tests with `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`. The [local development guide](docs/LOCAL_DEVELOPMENT.md) has example conversations. The [roadmap](ROADMAP.md) tracks development and release checks.

The [engineering knowledge base](docs/knowledge-base/index.md) links architecture, decisions, evaluation evidence, runbooks, and session handoffs.

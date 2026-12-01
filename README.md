# Barber AI

Barber AI is a **Brazilian Portuguese virtual receptionist for barbershops**. It answers questions about services, prices, and opening hours, then helps customers find a time and manage their appointments in chat.

The goal is to let shops serve customers while staff are busy or the shop is closed. Barbershops are the first use case for a product that can also serve other appointment-based small businesses.

## What it does today

| For customers | For barbershops |
| --- | --- |
| Ask about prices, services, hours, and available appointments in everyday Portuguese. | Configure services, prices, durations, professionals, and opening hours. |
| Book, reschedule, or cancel after reviewing the details and confirming. | View appointments, cancellations, and the value of scheduled bookings in a weekly dashboard. |
| Review their own appointments or request a human attendant. | Track and close handoff requests in the local queue. |

The app checks availability and prevents overlapping bookings. It can also use Supabase Auth to give customers access to their own bookings across browser sessions and to protect the admin dashboard.

## Project status

**Local MVP.** The browser chat lets us test the customer experience, booking logic, and AI behavior with fictional data. The demo runs offline after setup, and Ollama can add local language understanding. Invite-only access for the hosted pilot and WhatsApp Business integration are planned.

## How it works

A browser chat and dashboard connect to a FastAPI backend. The conversation engine uses rules or a configurable AI provider to interpret messages. The backend owns prices, availability, and booking writes. SQLite is the default database, with PostgreSQL available for local tenant and Supabase development rehearsals.

## Explore the project

- [Run the local demo and tests](docs/LOCAL_DEVELOPMENT.md)
- [Configure the catalog, database, and access](docs/CONFIGURATION.md)
- [Read the hosted pilot onboarding plan](docs/PILOT_ONBOARDING.md)
- [See logs, metrics, and performance measurements](docs/OBSERVABILITY.md)
- [Follow the roadmap](ROADMAP.md)

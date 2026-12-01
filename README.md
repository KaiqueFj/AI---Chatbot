# Barber AI

Barber AI is a **Brazilian Portuguese virtual receptionist for barbershops**. It answers questions about services, prices, and opening hours, then helps customers find a time and manage their appointments in chat.

The goal is to let customers message their barbershop on WhatsApp and get answers or book appointments while staff are busy or the shop is closed. Barbershops are the first use case. The same assistant should later serve other small businesses. The [fictional martial arts gym example](docs/LOCAL_DEVELOPMENT.md#try-a-fictional-martial-arts-gym) uses the same engine to answer questions about its own hours, membership prices, disciplines, and class times.

## What it does today

| For customers | For barbershops |
| --- | --- |
| Ask about prices, services, hours, and available appointments in everyday Portuguese. | Configure services, prices, durations, professionals, and opening hours. |
| Book, reschedule, or cancel after reviewing the details and confirming. | View appointments, cancellations, and the value of scheduled bookings in a weekly dashboard. |
| Review their own appointments or request a human attendant. | Track and close handoff requests in the local queue. |

The app checks availability and prevents overlapping bookings. It can also use Supabase Auth to protect the admin dashboard, give customers access to their own bookings across browser sessions, and restrict access to invited customers at each shop.

## Project status

**Local MVP.** The browser chat lets us test the customer experience, booking logic, and AI behavior with fictional data. The demo runs offline after setup, and Ollama adds local language understanding without a paid AI API. WhatsApp Business is the planned customer channel for the hosted pilot.

## How it works

A browser chat and dashboard connect to a FastAPI backend. The conversation engine uses rules or a configurable AI provider to interpret messages. The backend owns prices, availability, and booking writes. SQLite is the default database, with PostgreSQL available for local tenant and Supabase development rehearsals.

## Explore the project

- [Run the local demo and tests](docs/LOCAL_DEVELOPMENT.md)
- [Simulate WhatsApp messages locally](docs/LOCAL_DEVELOPMENT.md#simulate-whatsapp-messages-locally)
- [Configure the catalog, database, and access](docs/CONFIGURATION.md)
- [Read the hosted pilot onboarding plan](docs/PILOT_ONBOARDING.md)
- [See logs, metrics, and performance measurements](docs/OBSERVABILITY.md)
- [Follow the roadmap](ROADMAP.md)

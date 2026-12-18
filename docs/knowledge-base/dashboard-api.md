---
status: current
category: architecture
last_updated: 2026-12-09
---

# Private dashboard API

Next.js requests browser-relative paths under `/api/dashboard/`. Its route handler forwards a fixed path and HTTP method to FastAPI under `/api/` at the configured loopback address. The following paths omit those prefixes.

| Method and path | Identity or prerequisite | Data and behavior |
| --- | --- | --- |
| GET `business` | Same origin | Active business catalog, availability display, assistant greeting, and capabilities. |
| GET `admin/access` | Same origin, optional admin bearer | Reports the enabled sign-in method and current administrative access. |
| POST `admin/sign-in` | Configured email sign-in | Exchanges email and password for the existing admin access token. Token installations authenticate by calling `admin/access` with the bearer. |
| POST `customer/sign-in` | Configured customer sign-in | Returns the customer access token after backend authentication. |
| GET `appointments` | Admin bearer | Stored appointments, including service and professional, local timestamps, status, duration and stored price. Agenda and Overview share this fetch. |
| POST `chat` | Customer bearer or permitted demo session | Sends a message and stable request ID. FastAPI handles the turn, explicit confirmation, and appointment writes. |
| POST `customer/appointments` | Customer bearer or permitted demo session | Paginated appointments for the authorized customer or demo identity. Accepts the prior page cursor. |
| POST `customer/conversation` | Customer bearer or permitted demo session | Turns for the authorized customer or demo identity, when enabled. |
| GET `handoffs` | Admin bearer | Open handoff requests and currently paused senders. |
| POST `handoffs/resolve`, `handoffs/takeover`, `handoffs/resume` | Admin bearer | Operates on the selected request ID. The backend controls permitted transitions and WhatsApp pause scope. |
| GET, PUT `admin/business-profile` | Admin bearer and profile editing capability | Reads or saves the single-shop profile. The update submits the loaded revision. A conflict requires reloading. The saved revision applies to each runtime after restart. |
| GET `admin/whatsapp`, `admin/whatsapp-held` | Admin bearer and WhatsApp capability | Runtime queue counts and ages, failure counters, and held-reply metadata scoped by the backend. |
| POST `admin/whatsapp/requeue` | Admin bearer and WhatsApp capability | Requests recovery for the selected held row using its version. Current queue state is reloaded after recovery. |

The server's [OpenAPI document](http://127.0.0.1:8000/openapi.json) describes its published endpoints. Profile management is conditional. The implementation and its validation live in [FastAPI](../../app/main.py) and the [business profile module](../../app/business_profile.py). The frontend centralizes these shapes in [contracts.ts](../../frontend/src/lib/contracts.ts) and request handling in [api.ts](../../frontend/src/lib/api.ts).

## Trust boundary

FastAPI validates every credential and authorization decision. The dashboard keeps customer and admin bearer credentials separately in memory and drops admin data when the administrative session locks or expires. Demo mode reuses only a browser session ID. The dashboard forwards authorization and JSON, validates the incoming authority, origin and fetch site, and keeps proxy responses uncached. The upstream receives the validated FastAPI loopback origin so its existing same-origin rules still run. The route has no generic forwarding, cookies, or public webhook access.

The dashboard computes display labels and current-week indicators from stored appointment fields using São Paulo civil dates. The backend still controls business validation, persistence, availability, conflict detection, configuration activation, and WhatsApp delivery. The stored price of confirmed appointments represents scheduled value.
